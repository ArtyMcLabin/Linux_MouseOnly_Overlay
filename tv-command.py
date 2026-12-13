#!/usr/bin/env python3
"""Fixed MintTV actions for the PC's restricted SSH key."""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import time
import unicodedata
from urllib.parse import quote, quote_plus, unquote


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
    # Browser tabs (personal-CRM thread 0f756720, Arty 2026-12-06): close tab, next tab, previous tab.
    "key-close-tab": "ctrl+w", "key-next-tab": "ctrl+Page_Down", "key-prev-tab": "ctrl+Page_Up",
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
# Skip intro presets shift the default y coordinate by 44 px up or down at 1080p.
SCREEN_CENTER = (0.5, 0.5)
SKIP_INTRO_SPOT = (1848 / 1920, 992 / 1080)
SKIP_INTRO_LOW_SPOT = (SKIP_INTRO_SPOT[0], 1 - (1 - SKIP_INTRO_SPOT[1]) / 2)
SKIP_INTRO_HIGH_SPOT = (SKIP_INTRO_SPOT[0], 2 * SKIP_INTRO_SPOT[1] - SKIP_INTRO_LOW_SPOT[1])
DOUBLE = ("click", "--repeat", "2", "--delay", "80", "1")
AIMED_CLICKS = {
    "skip-intro": (SKIP_INTRO_SPOT, (("click", "1"),)),
    "skip-intro-low": (SKIP_INTRO_LOW_SPOT, (("click", "1"),)),
    "skip-intro-high": (SKIP_INTRO_HIGH_SPOT, (("click", "1"),)),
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


_OVERLAY = None


def playback(action):
    global _OVERLAY
    if _OVERLAY is None:  # loaded once per process: a `serve` session keeps it (Gtk + pynput imports ~0.4 s)
        _OVERLAY = runpy.run_path(str(Path(__file__).with_name("tv-overlay.py")), run_name="minttv_overlay")
    overlay = _OVERLAY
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


# AGENTIC SEARCH (personal-CRM thread 6446f671, Arty 2026-12-05): the ONLY free text that reaches the
# TV. It arrives as ONE percent-encoded token after the action name ("chrome-search weather%20Tbilisi"),
# is decoded here and used only as DATA: inside a URL this file builds (fixed scheme + host), or as one
# argv element of the YouTube helper. Never a shell, never an option, never a URL of the caller's.
SEARCH_ACTIONS = {"youtube-search-play", "stremio-search", "chrome-search"}
QUERY_TOKEN = re.compile(r"(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2}){1,1800}")
MAX_QUERY = 200
AGENT_PY = Path.home() / ".local/share/minttv-agent/venv/bin/python"
AGENT = Path.home() / ".local/share/minttv-agent/tv-agent.py"
SCREEN_UNREACHABLE = 5


def parse_query(token):
    """The search words from the percent-encoded token, or RuntimeError. Pure."""
    if len(token or "") > 1800 or not QUERY_TOKEN.fullmatch(token or ""):
        raise RuntimeError("Bad search text")
    try:
        words = unquote(token, errors="strict")
    except UnicodeDecodeError:
        raise RuntimeError("Bad search text") from None
    words = " ".join(words.split())
    if not words or len(words) > MAX_QUERY or any(unicodedata.category(c)[0] == "C" for c in words):
        raise RuntimeError("Bad search text")
    return words


def chrome_search_url(words):
    return "https://www.google.com/search?q=" + quote_plus(words)


def youtube_results_url(words):
    return "https://www.youtube.com/results?search_query=" + quote_plus(words)


def stremio_search_url(words):
    return "stremio:///search?search=" + quote(words, safe="")


def active_title():
    try:
        return run("xdotool", "getactivewindow", "getwindowname")
    except (OSError, subprocess.SubprocessError):
        return ""


def open_in_chrome(url, expect):
    """Open url as a tab in the running Chrome, then read back the title Chrome shows."""
    with open(Path.home() / ".cache/minttv-app.log", "ab") as log:
        subprocess.Popen(["google-chrome", url], stdin=subprocess.DEVNULL, stdout=log,
                         stderr=log, start_new_session=True)
    title = ""
    for _ in range(40):
        time.sleep(0.25)
        title = active_title()
        if expect(title):
            break
    else:
        windows = app_windows("chrome")
        if windows:
            run("wmctrl", "-ia", windows[0])
            title = active_title()
    return title.removesuffix(" - Google Chrome")


def youtube_app_active():
    try:
        active = int(run("xdotool", "getactivewindow"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return any(int(w, 16) == active for w in app_windows("youtube"))


def youtube_control(verb):
    """play / pause / next / previous on the YouTube TV app (it publishes no media-player state),
    through the same Lounge route as the search; prints its 'result:' line."""
    try:
        done = subprocess.run([str(AGENT_PY), str(AGENT), "youtube-control", verb],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"YouTube helper failed: {error}") from None
    print(next((l for l in done.stdout.splitlines() if l.startswith("result: ")), "result: The YouTube helper gave no answer."))
    return 0 if done.returncode == 0 else 2


def search(action, words):
    """Run one search action; prints the 'result:' line the PC reports to the voice agent."""
    if action == "chrome-search":
        shown = open_in_chrome(chrome_search_url(words), lambda t: words.casefold() in t.casefold())
        print(f'result: Chrome shows "{shown}".')
        return 0 if words.casefold() in shown.casefold() else 2

    if action == "stremio-search":
        with open(Path.home() / ".cache/minttv-app.log", "ab") as log:
            subprocess.Popen(["flatpak", "run", "com.stremio.Stremio", stremio_search_url(words)],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        for _ in range(60):
            time.sleep(0.25)
            if app_windows("stremio"):
                break
        app_action("open", "stremio")  # raises when no window came up
        print(f'result: Stremio is open on its search for "{words}".')
        return 0

    # youtube-search-play: the YouTube TV app plays the top hit (Lounge, the phone-casting route).
    app_action("open", "youtube")
    try:
        done = subprocess.run([str(AGENT_PY), str(AGENT), "youtube-play", words],
                              capture_output=True, text=True, timeout=45)
        line = next((l for l in done.stdout.splitlines() if l.startswith("result: ")), "")
        code = done.returncode
    except (OSError, subprocess.SubprocessError) as error:
        line, code = f"result: YouTube helper failed: {error}", SCREEN_UNREACHABLE
    if code == SCREEN_UNREACHABLE:
        # Fallback: the YouTube app did not answer, so show the same search on YouTube in Chrome.
        shown = open_in_chrome(youtube_results_url(words), lambda t: "YouTube" in t)
        print(f'result: The YouTube app did not answer, so Chrome shows the YouTube search: "{shown}".')
        return 0 if "YouTube" in shown else 2
    print(line or "result: The YouTube helper gave no answer.")
    return 0 if code == 0 else 2


# CLICK BY TEXT (personal-CRM threads 9395a72d + e2bf8a93, Arty 2026-12-12): "a custom option in the TV
# remote to be able to type the word that I want clicked, and the system will trigger an OCR scan once and
# see that word and click on it ... compatible with any language, but most importantly English and Russian"
# + preset buttons whose ALIASES cover how different players name the same button ("skip intro" alias too).
# ONE frame: grab the screen, OCR it (tesseract eng+rus), find the words, click the middle of them, put the
# cursor back. The typed text is only ever COMPARED with what the screen shows - never typed, run or opened.
# It crosses the hops like the search words: one percent-encoded token, decoded by parse_query.
CLICK_TEXT_ACTION = "click-text"
# Preset -> aliases, most specific first; the first alias found on screen wins. New aliases he spots are
# one line here (he files them as feedback).
TEXT_PRESETS = {
    "click-skip-intro": (
        "skip intro", "skip recap", "skip opening", "skip credits",
        "пропустить заставку", "пропустить вступление", "пропустить интро", "пропустить опенинг",
        "пропустить титры", "пропустить",
    ),
    "click-next-episode": (
        "следующая серия", "следующий эпизод", "next episode", "следующая", "next",
    ),
    "click-continue-watching": (
        "продолжить просмотр", "continue watching", "продолжить", "resume", "continue",
    ),
}
OCR_LANGS = "eng+rus"
OCR_MIN_CONF = 40
OCR_MATCH = 0.8


def norm_text(text):
    """Case, ё/е, punctuation and spacing folded away, so screen words and typed words compare. Pure."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def ocr_words(tsv):
    """tesseract TSV -> lines of (normalized word, (left, top, width, height)). Pure."""
    lines = {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        word = norm_text(cols[11])
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if not word or conf < OCR_MIN_CONF:
            continue
        box = tuple(int(v) for v in cols[6:10])
        lines.setdefault(tuple(cols[1:5]), []).append((word, box))
    return list(lines.values())


def find_text(lines, wanted):
    """The box around the best on-screen run of words matching `wanted`, or None. Pure.
    A run of as many words as `wanted` has, same line, compared after norm_text; exact beats close."""
    from difflib import SequenceMatcher

    target = norm_text(wanted)
    if not target:
        return None
    size = len(target.split())
    best = None
    for words in lines:
        for i in range(len(words)):
            for n in {size, size - 1, size + 1}:
                if n < 1 or i + n > len(words):
                    continue
                run_ = words[i:i + n]
                said = " ".join(w for w, _ in run_)
                score = 1.0 if said == target else SequenceMatcher(None, said, target).ratio()
                if score >= OCR_MATCH and (best is None or score > best[0]):
                    left = min(b[0] for _, b in run_)
                    top = min(b[1] for _, b in run_)
                    right = max(b[0] + b[2] for _, b in run_)
                    bottom = max(b[1] + b[3] for _, b in run_)
                    best = (score, (left, top, right - left, bottom - top))
    return best[1] if best else None


def screen_lines():
    """One frame of the TV, read up to three ways until a caller finds its words: one text block (psm 6
    caught a dark-on-light button that sparse mode missed), sparse text (psm 11), and inverted sparse
    (light text on dark players). About 0.2 s a read on the TV."""
    from PIL import ImageGrab, ImageOps

    shot = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY", ":0")).convert("L")
    path = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "minttv-ocr.png"
    for frame, psm in ((shot, "6"), (shot, "11"), (ImageOps.invert(shot), "11")):
        frame.save(path)
        try:
            out = subprocess.run(["tesseract", str(path), "-", "-l", OCR_LANGS, "--psm", psm, "tsv"],
                                 check=True, capture_output=True, text=True, timeout=10).stdout
        finally:
            path.unlink(missing_ok=True)
        yield ocr_words(out)


def click_text(candidates):
    """Click the first of `candidates` the screen shows; prints the 'result:' line. RuntimeError when none."""
    for lines in screen_lines():
        for wanted in candidates:
            box = find_text(lines, wanted)
            if box:
                left, top, width, height = box
                before = dict(kv.split("=", 1) for kv in run("xdotool", "getmouselocation", "--shell").split() if "=" in kv)
                run("xdotool", "mousemove", str(left + width // 2), str(top + height // 2))
                try:
                    run("xdotool", "click", "1")
                finally:
                    if "X" in before and "Y" in before:
                        run("xdotool", "mousemove", before["X"], before["Y"])
                print(f'result: clicked "{wanted}".')
                return 0
    shown = " / ".join(candidates[:3])
    # The PC relays only a 'result:' line to the phone; without it he would read "did not confirm".
    print(f'result: not on the screen: "{shown}" - nothing clicked.')
    raise RuntimeError(f'Not on the screen: "{shown}"')


def main(action):
    os.environ["DISPLAY"] = ":0"
    os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={os.environ['XDG_RUNTIME_DIR']}/bus"
    name, _, token = action.partition(" ")
    if name in SEARCH_ACTIONS:
        return search(name, parse_query(token))
    if name == CLICK_TEXT_ACTION:
        return click_text((parse_query(token),))
    if action in TEXT_PRESETS:
        return click_text(TEXT_PRESETS[action])
    if action in {"play", "pause", "toggle-playback"}:
        if action != "toggle-playback" and youtube_app_active():
            return youtube_control(action)
        return playback(action)
    if action in {"next", "previous"}:
        if not youtube_app_active():
            raise RuntimeError("Next / previous works on the YouTube app only")
        return youtube_control(action)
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


# ONE LONG-LIVED SESSION (personal-CRM feedback 0c50807b, remote latency): the PC's tray opens
# `serve` once over the same restricted key and keeps it open; each press is then one stdin line
# "<id> <action>" instead of a new SSH connection + a new Python process (saves ~0.5-1 s a press, more
# when the PC is busy). Every line goes through main() - the SAME allow-list and log as a single call -
# and is answered by one JSON line {"id", "exit", "out"}. `serve` itself is not an action main() runs.
REQUEST_ID = re.compile(r"[0-9a-f-]{1,64}")


def handle(request):
    """Run one action exactly like a single SSH call; returns (exit code, what it printed)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            result = main(request)
    except PlaybackStateUnavailable as error:
        log_call(request, f"exit 3: {error}")
        return 3, buf.getvalue() + str(error)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as error:
        log_call(request, f"exit 1: {error}")
        return 1, buf.getvalue() + str(error)
    log_call(request, f"ok (exit {result or 0}) [serve]")
    return result or 0, buf.getvalue() + "ok"


def serve():
    # The protocol owns the real stdin / stdout; every child process gets /dev/null and stderr instead,
    # so nothing an action starts can read a request line or write into the answers.
    requests = os.fdopen(os.dup(0), "r", encoding="utf-8", errors="replace")
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.dup2(2, 1)
    log_call("serve", "session opened")
    for line in requests:
        rid, _, request = line.strip().partition(" ")
        if not REQUEST_ID.fullmatch(rid) or request.partition(" ")[0] == "serve":
            code, out = 1, "Bad request line"
        else:
            code, out = handle(request)
        answers.write(json.dumps({"id": rid, "exit": code, "out": out}) + "\n")
        answers.flush()
    log_call("serve", "session closed")


if __name__ == "__main__" and os.environ.get("SSH_ORIGINAL_COMMAND", "") == "serve":
    serve()
    sys.exit(0)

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
