# TV Overlay

A minimal floating button panel for mouse-only control of Linux desktop. Shows when you move the mouse, hides after idle. Sends keystrokes to the previously active window - perfect for TV/media center setups controlled via smartphone.

**Buttons:** ✕ (Alt+F4) | ⏯ (Space) | ⛶ (F11) — customize in `~/.config/tv-overlay/config.json`

## Install & Run

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 xdotool python3-pynput
python3 tv-overlay.py
```

## MintTV command entry point (`tv-command.py`)

The PC's restricted SSH key (`restrict,command="/usr/bin/python3 ~/tv-overlay-scratch/tv-command.py"`) runs this script with ONE fixed action name in `SSH_ORIGINAL_COMMAND` - never an argument or text. The CRM's voice tool (`crm_pc_open_app` with a `minttv-` id) and the phone remote page (`https://crm.mclabin.com/tv`, personal-CRM thread b3bb1cea) both reach it through the PC notifier tray app.

Actions: `play`, `pause`, `toggle-playback`, `fullscreen`, `exit-fullscreen`, `close-active`, `mute`, `unmute`, `volume-up`, `volume-down`, `key-up|down|left|right|enter|escape|backspace|space|tab`, `mouse-up|down|left|right[-far]`, `click`, `right-click`, `double-click`, `scroll-up`, `scroll-down`, `open-|close-youtube|stremio|chrome` (open = focus a running window, else launch), `restart-rustdesk`, `restart-unified-remote`, `status`. Every call is logged to `~/.cache/minttv-command.log`. Deployed copy: `~/tv-overlay-scratch/tv-command.py` (copy it there by hand after a change). Tests: `python test_tv_command.py`.
