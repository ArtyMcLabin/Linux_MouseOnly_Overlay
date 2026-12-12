#!/usr/bin/env python3
"""Keep the Xfce panel from popping up over a fullscreen player on the Mint TV.

Arty 2026-12-12 (personal-CRM feedback 5eb0da0d): "very often while in fullscreen of the browser
player, the navigation bar of Linux itself starts displaying ... we still need the status bar of Linux
to exist. We just don't want it to interrupt our fullscreen experience."

Cause: xfwm4 keeps a fullscreen window above the panel only while that window has focus. Anything that
takes focus for a moment (a tray icon, a notification, a remote-control tool) drops the fullscreen
window under the panel's dock layer, and the panel shows over the film until fullscreen is re-entered.
Fix: the panel window gets the standard _NET_WM_STATE_BELOW, so every normal window - fullscreen or
not, focused or not - stays above it. The panel still shows on the desktop and beside maximized
windows (they keep out of its reserved strip). Verified 2026-12-12: with BELOW set the panel moved
under both Chrome windows in _NET_CLIENT_LIST_STACKING.

The state is lost whenever the panel restarts, so this watcher re-applies it on every window-list /
focus change (event-driven `xprop -spy`, no polling), and logs each time a fullscreen window loses
focus - with the window that took it - so the trigger can be identified: ~/.cache/minttv-panel-below.log.
Started at login by ~/.config/autostart/tv-panel-below.desktop. Off: delete that file, then
`wmctrl -i -r <panel id> -b remove,below` (or log out and back in).
"""
import os
import subprocess
import sys
import time
from pathlib import Path

LOG = Path.home() / ".cache/minttv-panel-below.log"


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=5).stdout


def log(line):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {line}\n")
    except OSError:
        pass


def wm_state(win):
    return run("xprop", "-id", win, "_NET_WM_STATE")


def wm_class(win):
    out = run("xprop", "-id", win, "WM_CLASS")
    return out.split('"')[-2] if out.count('"') >= 2 else "?"


def client_list():
    out = run("xprop", "-root", "_NET_CLIENT_LIST")
    return [w.strip() for w in out.split("#", 1)[-1].split(",") if w.strip().startswith("0x")]


def panel_windows():
    ids = run("xdotool", "search", "--class", "xfce4-panel").split()
    return [hex(int(i)) for i in ids if "_NET_WM_WINDOW_TYPE_DOCK" in run("xprop", "-id", i, "_NET_WM_WINDOW_TYPE")]


def keep_panels_below():
    for win in panel_windows():
        if "_NET_WM_STATE_BELOW" not in wm_state(win):
            run("wmctrl", "-i", "-r", win, "-b", "add,below")
            log(f"panel {win} set below")


def active_window(spy_line):
    """The window id from an `xprop -root -spy _NET_ACTIVE_WINDOW` line, or None. Pure."""
    if not spy_line.startswith("_NET_ACTIVE_WINDOW"):
        return None
    word = spy_line.rsplit(" ", 1)[-1].strip().rstrip(",")
    return word if word.startswith("0x") and word != "0x0" else None


def main():
    os.environ.setdefault("DISPLAY", ":0")
    log(f"started pid={os.getpid()}")
    keep_panels_below()
    spy = subprocess.Popen(("xprop", "-root", "-spy", "_NET_ACTIVE_WINDOW", "_NET_CLIENT_LIST"),
                           stdout=subprocess.PIPE, text=True, bufsize=1)
    for line in spy.stdout:
        try:
            keep_panels_below()
            active = active_window(line)
            if active:
                fullscreen = [w for w in client_list() if "_NET_WM_STATE_FULLSCREEN" in wm_state(w)]
                if fullscreen and int(active, 16) not in {int(w, 16) for w in fullscreen}:
                    log(f"fullscreen {','.join(wm_class(w) for w in fullscreen)} lost focus to {wm_class(active)} ({active})")
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            log(f"error: {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
