#!/usr/bin/env python3
"""Fixed MintTV actions for the PC's restricted SSH key."""

import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import time


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=10).stdout.strip()


APPS = {
    "stremio": ("stremio.stremio", ("flatpak", "run", "com.stremio.Stremio")),
    "youtube": ("youtube-tv-client", (str(Path.home() / ".local/bin/youtube-tv-single"),)),
    "chrome": ("google-chrome.google-chrome", ("google-chrome",)),
}


# THE PHONE REMOTE'S ACTIONS (personal-CRM thread b3bb1cea, 2026-11-29): the CRM /tv page sends
# one of these fixed names - never an argument, never text. Every value below is a constant.
VOLUME = {"volume-up": "+5%", "volume-down": "-5%"}
KEYS = {
    "key-up": "Up", "key-down": "Down", "key-left": "Left", "key-right": "Right",
    "key-enter": "Return", "key-escape": "Escape", "key-backspace": "BackSpace",
    "key-space": "space", "key-tab": "Tab",
}
MOUSE_STEP, MOUSE_FAR = 60, 300
MOUSE_MOVES = {
    "mouse-up": (0, -MOUSE_STEP), "mouse-down": (0, MOUSE_STEP),
    "mouse-left": (-MOUSE_STEP, 0), "mouse-right": (MOUSE_STEP, 0),
    "mouse-up-far": (0, -MOUSE_FAR), "mouse-down-far": (0, MOUSE_FAR),
    "mouse-left-far": (-MOUSE_FAR, 0), "mouse-right-far": (MOUSE_FAR, 0),
}
MOUSE_BUTTONS = {
    "click": ("click", "1"),
    "right-click": ("click", "3"),
    "scroll-up": ("click", "--repeat", "3", "4"),
    "scroll-down": ("click", "--repeat", "3", "5"),
}
# AIMED CLICKS (personal-CRM thread d3bdbed6, Arty 2026-12-05): the click lands on a fixed spot of the
# screen, then the cursor goes back where it was, so a press never moves his pointer. Spots are
# fractions of the screen. skip-intro = where he parked the cursor on Stremio's "Skip intro" button
# (1776,962 on 1920x1080), then per his note 9f2416ec 30 px lower and half the distance to the right
# edge: 1848,992. double-double-click = two double-clicks 0.4 s apart.
SCREEN_CENTER = (0.5, 0.5)
SKIP_INTRO_SPOT = (1848 / 1920, 992 / 1080)
DOUBLE = ("click", "--repeat", "2", "1")
AIMED_CLICKS = {
    "skip-intro": (SKIP_INTRO_SPOT, (("click", "1"),)),
    "double-click": (SCREEN_CENTER, (DOUBLE,)),
    "double-double-click": (SCREEN_CENTER, (DOUBLE, DOUBLE)),
}
AIMED_GAP_S = 0.4


def aimed_click(spot, clicks):
    width, height = (int(v) for v in run("xdotool", "getdisplaygeometry").split())
    before = dict(kv.split("=", 1) for kv in run("xdotool", "getmouselocation", "--shell").split() if "=" in kv)
    run("xdotool", "mousemove", str(round(width * spot[0])), str(round(height * spot[1])))
    try:
        for i, click in enumerate(clicks):
            if i:
                time.sleep(AIMED_GAP_S)
            run("xdotool", *click)
    finally:
        if "X" in before and "Y" in before:
            run("xdotool", "mousemove", before["X"], before["Y"])


# Every call is logged on the TV - the evidence that a remote press arrived.
COMMAND_LOG = Path.home() / ".cache/minttv-command.log"


def log_call(action, outcome):
    try:
        COMMAND_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(COMMAND_LOG, "a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {action[:40]!r} {outcome}\n")
    except OSError:
        pass


class PlaybackStateUnavailable(RuntimeError):
    pass


def app_windows(app):
    match, _ = APPS[app]
    return [
        fields[0]
        for line in run("wmctrl", "-lx").splitlines()
        if len(fields := line.split(maxsplit=4)) >= 3
        and (fields[2].lower() == match
             or app == "youtube" and match in fields[2].lower().split("."))
    ]


def app_action(action, app):
    windows = app_windows(app)
    if action == "close":
        for window in windows:
            run("wmctrl", "-ic", window)
        for _ in range(24):
            if not app_windows(app):
                return
            time.sleep(0.25)
        raise RuntimeError("The app kept a window open")

    if not windows:
        with open(Path.home() / ".cache/minttv-app.log", "ab") as log:
            subprocess.Popen(APPS[app][1], stdin=subprocess.DEVNULL, stdout=log,
                             stderr=log, start_new_session=True)
        for _ in range(48):
            time.sleep(0.25)
            windows = app_windows(app)
            if windows:
                break
    if not windows:
        raise RuntimeError("The app did not open a window")
    run("wmctrl", "-ia", windows[0])


def playback(action):
    overlay = runpy.run_path(str(Path(__file__).with_name("tv-overlay.py")), run_name="minttv_overlay")
    _, stremio = overlay["stremio_windows"]()
    if action == "toggle-playback":
        if not overlay["send_shortcut"]("space" if stremio else "XF86AudioPlay"):
            raise RuntimeError("No eligible media window")
        return

    active = int(run("xdotool", "getactivewindow"))
    for line in run("busctl", "--user", "--no-legend", "list").splitlines():
        service, pid, *_ = line.split()
        if not service.startswith("org.mpris.MediaPlayer2.") or not pid.isdecimal():
            continue
        path = "/org/mpris/MediaPlayer2"
        interface = "org.mpris.MediaPlayer2.Player"
        state = lambda: shlex.split(run("busctl", "--user", "get-property", service, path,
                                        interface, "PlaybackStatus"))[-1]
        if stremio:
            if service.split(".")[3].lower() != "stremio":
                continue
            if (action == "play") != (state() == "Playing"):
                if not overlay["send_shortcut"]("space", stremio_only=True):
                    raise RuntimeError("Stremio is no longer eligible")
        else:
            window_pid = run("xdotool", "getwindowpid", str(active))
            if pid != window_pid:
                continue
            run("busctl", "--user", "call", service, path, interface, action.capitalize())
        # Report the REAL state after the press (personal-CRM feedback 16655d5b): the voice agent
        # says "now playing" / "now paused" instead of asking him which one it became.
        time.sleep(0.6)
        try:
            print(f"state: {state()}")
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
        return
    if stremio:
        # This Stremio build does not publish playback state. The requested
        # Stremio override is Space, so report the toggle without claiming a state.
        if not overlay["send_shortcut"]("space", stremio_only=True):
            raise RuntimeError("Stremio is no longer eligible")
        return 4
    raise PlaybackStateUnavailable("The active player does not report playback state. Use toggle playback.")


def main(action):
    os.environ["DISPLAY"] = ":0"
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={os.environ['XDG_RUNTIME_DIR']}/bus"
    if action in {"play", "pause", "toggle-playback"}:
        return playback(action)
    elif action == "fullscreen":
        active = run("xdotool", "getactivewindow")
        run("wmctrl", "-ir", hex(int(active)), "-b", "add,fullscreen")
    elif action == "close-active":
        active = run("xdotool", "getactivewindow")
        run("wmctrl", "-ic", hex(int(active)))
    elif action == "restart-rustdesk":
        units = ("rustdesk-hbbs.service", "rustdesk-hbbr.service", "rustdesk.service")
        run("sudo", "-n", "systemctl", "restart", *units)
        run("systemctl", "is-active", *units)
    elif action == "restart-unified-remote":
        run("systemctl", "--user", "restart", "urserver.service")
        run("systemctl", "--user", "is-active", "urserver.service")
    elif action in {"mute", "unmute"}:
        run("pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if action == "mute" else "0")
    elif action == "exit-fullscreen":
        active = run("xdotool", "getactivewindow")
        run("wmctrl", "-ir", hex(int(active)), "-b", "remove,fullscreen")
    elif action in VOLUME:
        run("pactl", "set-sink-volume", "@DEFAULT_SINK@", VOLUME[action])
    elif action in KEYS:
        run("xdotool", "key", "--clearmodifiers", KEYS[action])
    elif action in MOUSE_MOVES:
        dx, dy = MOUSE_MOVES[action]
        run("xdotool", "mousemove_relative", "--", str(dx), str(dy))
    elif action in AIMED_CLICKS:
        aimed_click(*AIMED_CLICKS[action])
    elif action in MOUSE_BUTTONS:
        run("xdotool", *MOUSE_BUTTONS[action])
    elif action == "status":
        run("xdotool", "getactivewindow")
    else:
        verb, _, app = action.partition("-")
        if verb not in {"open", "close"} or app not in APPS:
            raise RuntimeError("Unknown TV action")
        app_action(verb, app)


if __name__ == "__main__":
    requested = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    try:
        result = main(requested)
    except PlaybackStateUnavailable as error:
        log_call(requested, f"exit 3: {error}")
        print(error, file=sys.stderr)
        sys.exit(3)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as error:
        log_call(requested, f"exit 1: {error}")
        print(error, file=sys.stderr)
        sys.exit(1)
    log_call(requested, f"ok (exit {result or 0})")
    print("ok")
    sys.exit(result or 0)
