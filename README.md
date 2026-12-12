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

## TV audio watch (`tv-audio-watch.py`)

When the TV plays sound for 10 s straight it prints `{"event": "screens-off"}`; it says so again only after 10 s of silence (personal-CRM feedback 1ef8f44e: Marta's laptop screens go black while the TV plays). "Sound" = any PipeWire/PulseAudio sink in state RUNNING (a playing player holds a running stream; paused or stopped ones drop it), watched event-driven through `pactl subscribe`, no polling. It only prints - the PC (bebo) starts it over its existing SSH key and relays the event to the laptop (PersonalAssistant-ClaudeCode `scripts/tv-audio-screen-off.py`); it runs only while that link is up. Deployed copy: `~/tv-overlay-scratch/tv-audio-watch.py` (copy by hand after a change; the PC's next reconnect picks it up). Tests: `python test_tv_audio_watch.py`.

`serve` (personal-CRM feedback 0c50807b): the PC's tray opens ONE session with the action word `serve` and keeps it open; each press is then one stdin line `<id> <action>` answered by one JSON line `{"id", "exit", "out"}`. Every line runs through the same `main()` allow-list and log as a single call; `serve` itself is never an action. 3-100 ms a press on the open session vs 0.5-1.1 s for a new connection.

## Panel under fullscreen (`tv-panel-below.py`)

Keeps the Xfce panel below normal windows (`_NET_WM_STATE_BELOW`), so it never shows over a fullscreen player that lost focus for a moment; it still shows on the desktop and beside maximized windows (personal-CRM feedback 5eb0da0d). Re-applied on every focus / window-list change (`xprop -spy`, no polling); each fullscreen focus loss is logged with the window that took focus to `~/.cache/minttv-panel-below.log`. Autostart: `tv-panel-below.desktop` -> `~/.config/autostart/`.
