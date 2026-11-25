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
        if stremio:
            if service.split(".")[3].lower() != "stremio":
                continue
            status = shlex.split(run("busctl", "--user", "get-property", service, path,
                                     interface, "PlaybackStatus"))[-1]
            if (action == "play") != (status == "Playing"):
                if not overlay["send_shortcut"]("space", stremio_only=True):
                    raise RuntimeError("Stremio is no longer eligible")
        else:
            window_pid = run("xdotool", "getwindowpid", str(active))
            if pid != window_pid:
                continue
            run("busctl", "--user", "call", service, path, interface, action.capitalize())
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
    elif action == "status":
        run("xdotool", "getactivewindow")
    else:
        verb, _, app = action.partition("-")
        if verb not in {"open", "close"} or app not in APPS:
            raise RuntimeError("Unknown TV action")
        app_action(verb, app)


if __name__ == "__main__":
    try:
        result = main(os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    except PlaybackStateUnavailable as error:
        print(error, file=sys.stderr)
        sys.exit(3)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
    print("ok")
    sys.exit(result or 0)
