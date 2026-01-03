# TV Overlay

A minimal floating button panel for mouse-only control of Linux desktop. Shows when you move the mouse, hides after idle. Sends keystrokes to the previously active window - perfect for TV/media center setups controlled via smartphone.

**Buttons:** ✕ (Alt+F4) | ⏯ (Space) | ⛶ (F11) — customize in `~/.config/tv-overlay/config.json`

## Install & Run

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 xdotool python3-pynput
python3 tv-overlay.py
```
