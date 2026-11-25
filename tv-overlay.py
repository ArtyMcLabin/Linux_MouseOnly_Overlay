#!/usr/bin/env python3
"""
TV Overlay
A minimal floating button panel for mouse-only control of Linux desktop.
Uses pynput for mouse detection, xdotool for keystrokes.

License: MIT
"""

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib
from pynput import mouse
import subprocess
import json
import os
import re

# --- Configuration ---
CONFIG_DIR = os.path.expanduser("~/.config/tv-overlay")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

DEFAULT_CONFIG = {
    "hide_delay_ms": 2000,        # 2 seconds after mouse stops
    "hide_delay_click_ms": 5000,  # 5 seconds after button click
    "opacity": 0.92,
    "position": {"x": 100, "y": 100},
    "buttons": [
        {"label": "⏯", "keys": "space"},       # Play/Pause (left)
        {"label": "✕", "keys": "alt+F4"},      # Kill/Close (center)
        {"label": "⛶", "keys": "F11"},         # Fullscreen (right)
    ]
}

# --- CSS ---
CSS = """
window {
    background-color: rgba(30, 30, 30, 0.92);
    border-radius: 12px;
    border: 2px solid rgba(255, 150, 0, 0.5);
}
.button-grid {
    padding: 6px;
}
button {
    background: linear-gradient(180deg, #4a4a4a 0%, #3a3a3a 100%);
    color: #ffffff;
    border: 1px solid #555;
    border-radius: 8px;
    padding: 16px 24px;
    margin: 4px;
    font-size: 24px;
    min-width: 60px;
    min-height: 60px;
}
button:hover {
    background: linear-gradient(180deg, #5a5a5a 0%, #4a4a4a 100%);
    border-color: #ff9500;
    box-shadow: 0 0 10px rgba(255, 149, 0, 0.4);
}
button:active {
    background: linear-gradient(180deg, #ff9500 0%, #cc7700 100%);
    color: #000;
}
.grip {
    background: linear-gradient(180deg, #2a2a2a 0%, #1a1a1a 100%);
    color: #666;
    min-width: 24px;
    padding: 8px 4px;
    border-radius: 8px 0 0 8px;
    border-right: 1px solid #444;
    font-size: 14px;
}
.grip:hover {
    background: linear-gradient(180deg, #3a3a3a 0%, #2a2a2a 100%);
    color: #ff9500;
    border-right: 1px solid #ff9500;
}
"""


class Config:
    """Configuration manager"""

    @staticmethod
    def load():
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Config load error: {e}")
        return DEFAULT_CONFIG.copy()

    @staticmethod
    def save(config):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=2)


def x11_output(*command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=1)
    return result.stdout if result.returncode == 0 else ""


def stremio_windows():
    """Return Stremio window IDs, with eligible windows in stacking order."""
    windows = {}
    for line in x11_output("wmctrl", "-lx").splitlines():
        fields = line.split(maxsplit=4)
        if len(fields) >= 3 and fields[2].lower() == "stremio.stremio":
            windows[int(fields[0], 16)] = fields[1]
    if not windows:
        return windows, []

    root = x11_output("xprop", "-root", "_NET_CURRENT_DESKTOP", "_NET_CLIENT_LIST_STACKING")
    desktop = re.search(r"^_NET_CURRENT_DESKTOP\(CARDINAL\) = (\d+)$", root, re.MULTILINE)
    stacking = next((line for line in root.splitlines()
                     if line.startswith("_NET_CLIENT_LIST_STACKING(")), "")
    if not desktop:
        return windows, []
    eligible = []
    for value in re.findall(r"0x[0-9a-fA-F]+", stacking):
        window = int(value, 16)
        if windows.get(window) not in (desktop[1], "-1"):
            continue
        state = x11_output("xprop", "-id", value, "WM_STATE", "_NET_WM_STATE")
        if "window state: Normal" in state and "_NET_WM_STATE_HIDDEN" not in state:
            eligible.append(window)
    return windows, eligible


def send_shortcut(keys, *, stremio_only=False):
    active = x11_output("xdotool", "getactivewindow").strip()
    target = int(active) if active else None
    stremio, eligible = stremio_windows()
    if eligible:
        target = target if target in eligible else eligible[-1]
        if keys.lower() in {"space", "xf86audioplay", "xf86audiopause"}:
            keys = "space"
    elif stremio_only or target is None or target in stremio:
        return False

    command = ["xdotool"]
    if str(target) != active:
        command.extend(["windowactivate", "--sync", str(target)])
    command.extend(["key", "--clearmodifiers", keys])
    subprocess.run(command, capture_output=True, check=True, timeout=2)
    return True


class MouseMonitor:
    """Efficient mouse movement detection using pynput"""

    def __init__(self, on_move_callback):
        self.callback = on_move_callback
        self.listener = None
        self.last_x = 0
        self.last_y = 0

    def start(self):
        self.listener = mouse.Listener(on_move=self._on_move)
        self.listener.start()

    def stop(self):
        if self.listener:
            self.listener.stop()

    def _on_move(self, x, y):
        # Only trigger if actually moved (not just tiny jitter)
        if abs(x - self.last_x) > 2 or abs(y - self.last_y) > 2:
            self.last_x = x
            self.last_y = y
            # Schedule callback on GTK main thread
            GLib.idle_add(self.callback)


class TVOverlay(Gtk.Window):
    """Main overlay window"""

    def __init__(self):
        super().__init__(title="TV Overlay")
        self.config = Config.load()

        # Window setup
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_resizable(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)

        # Enable RGBA
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)

        # Apply CSS
        css_provider = Gtk.CssProvider()
        css_provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(
            screen, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # State
        self.hide_timer = None

        # Build UI
        self._build_ui()

        # Position
        pos = self.config.get("position", {"x": 100, "y": 100})
        self.move(pos["x"], pos["y"])

        # Mouse monitor
        self.mouse_monitor = MouseMonitor(self._on_mouse_move)
        self.mouse_monitor.start()

        # Mouse events
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_press)
        self.connect("destroy", self._on_destroy)

        # Create right-click context menu
        self.context_menu = Gtk.Menu()
        close_item = Gtk.MenuItem(label="Close Overlay")
        close_item.connect("activate", lambda w: Gtk.main_quit())
        self.context_menu.append(close_item)
        self.context_menu.show_all()

    def _build_ui(self):
        """Create button grid"""
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        # Drag grip
        grip = Gtk.Label(label=":::")
        grip.get_style_context().add_class("grip")
        grip.set_tooltip_text("Drag to move")
        hbox.pack_start(grip, False, False, 0)

        # Button area
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        vbox.get_style_context().add_class("button-grid")

        # Group buttons by row
        rows = {}
        for btn in self.config.get("buttons", []):
            row = btn.get("row", 1)
            rows.setdefault(row, []).append(btn)

        # Create rows
        for row_num in sorted(rows.keys()):
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            for btn_data in rows[row_num]:
                btn = Gtk.Button(label=btn_data["label"])
                btn.connect("clicked", self._on_button_click, btn_data["keys"])
                row_box.pack_start(btn, False, False, 0)
            vbox.pack_start(row_box, False, False, 0)

        hbox.pack_start(vbox, True, True, 0)
        self.add(hbox)

    def _on_button_click(self, widget, keys):
        """Send keystroke to target window via xdotool"""
        # Reset hide timer on click (5 seconds)
        click_delay = self.config.get("hide_delay_click_ms", 5000)
        self._reset_hide_timer(click_delay)

        try:
            send_shortcut(keys)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Could not send overlay shortcut: {error}")

    def _on_mouse_move(self):
        """Show overlay and reset hide timer"""
        if not self.get_visible():
            self.show_all()

        move_delay = self.config.get("hide_delay_ms", 2000)
        self._reset_hide_timer(move_delay)

    def _reset_hide_timer(self, delay_ms):
        """Reset the auto-hide timer with specified delay"""
        if self.hide_timer:
            GLib.source_remove(self.hide_timer)

        self.hide_timer = GLib.timeout_add(delay_ms, self._hide)

    def _hide(self):
        """Hide overlay"""
        self.hide()
        self.hide_timer = None
        return False

    def _on_press(self, w, event):
        """Handle mouse button press"""
        if event.button == 1:  # Left click - drag
            self.begin_move_drag(
                event.button,
                int(event.x_root),
                int(event.y_root),
                event.time
            )
        elif event.button == 3:  # Right click - context menu
            self.context_menu.popup_at_pointer(event)

    def _on_destroy(self, w):
        self.mouse_monitor.stop()


def main():
    # Save default config if none exists
    if not os.path.exists(CONFIG_FILE):
        Config.save(DEFAULT_CONFIG)
        print(f"Created config: {CONFIG_FILE}")

    overlay = TVOverlay()
    overlay.show_all()

    print("TV Overlay running")
    print(f"Config: {CONFIG_FILE}")
    print("Move mouse = show, stop moving = hide")

    Gtk.main()


if __name__ == "__main__":
    main()
