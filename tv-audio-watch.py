#!/usr/bin/env python3
"""TV audio watch: says when the TV has been playing sound for 10 s straight.

Arty 2026-12-11 (personal-CRM feedback 1ef8f44e): when the TV plays audio for 10 s or more (any
player, in or out of the browser), Marta's laptop screens go black until she touches it; it fires
again only after 10 s or more of silence (a paused / stopped player), so it never spams.

THIS FILE IS THE TV HALF. It only watches and prints; it reaches nothing. The PC (bebo) starts it
over its existing SSH key (`python3 -u ~/tv-overlay-scratch/tv-audio-watch.py`), reads its lines
and turns Marta's screens off over the PC's existing SSH to her laptop (PersonalAssistant-ClaudeCode
scripts/tv-audio-screen-off.py). No new key, no listener, no TV -> laptop path. It runs only while
the PC holds the connection; nothing stays resident on the TV.

"Audio playing" = any PipeWire / PulseAudio sink in state RUNNING: a player that is playing holds
an open, running stream (even through a quiet scene); a paused or stopped one corks or closes it and
the sink drops to IDLE, then SUSPENDED. Event-driven (`pactl subscribe`), no polling: the process
sleeps in select() until a sink changes or one of its two timers is due.

Output, one JSON object per line (each also carries "at": the TV's HH:MM:SS):
  {"event": "ready", "active": bool, "armed": bool}   on start
  {"event": "audio", "active": bool}                  every sound on / off transition
  {"event": "screens-off"}                            10 s of continuous sound while armed
  {"event": "rearmed"}                                10 s of continuous silence after a trigger
  {"event": "alive"}                                  every 5 min (lets the PC see a live link)
"""

import json
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

ACTIVE_FOR_S = 10.0   # continuous sound before the screens go off
SILENT_FOR_S = 10.0   # continuous silence before it may fire again
ALIVE_EVERY_S = 300.0
PID_FILE = Path.home() / ".cache/minttv-audio-watch.pid"


class Gate:
    """The 10 s on / 10 s off rule. Pure: feed it (now, active), it returns the events to print.

    Starting while sound already plays starts DISARMED: the watcher cannot know whether that sound
    already turned the screens off (a reconnect mid-film), and Arty's rule is no repeat until a pause.
    """

    def __init__(self, now, active):
        self.active = active
        self.since = now
        self.armed = not active

    def update(self, now, active):
        events = []
        if active != self.active:
            self.active, self.since = active, now
            events.append({"event": "audio", "active": active})
        held = now - self.since
        if self.armed and self.active and held >= ACTIVE_FOR_S:
            self.armed = False
            events.append({"event": "screens-off"})
        elif not self.armed and not self.active and held >= SILENT_FOR_S:
            self.armed = True
            events.append({"event": "rearmed"})
        return events

    def deadline(self):
        """When the next timer-driven event can happen, or None when only a sink change can cause one."""
        if self.armed and self.active:
            return self.since + ACTIVE_FOR_S
        if not self.armed and not self.active:
            return self.since + SILENT_FOR_S
        return None


def sound_playing(sinks_short):
    """True when any sink in `pactl list sinks short` output is RUNNING. Pure."""
    return any(line.split()[-1] == "RUNNING" for line in sinks_short.splitlines() if line.split())


def read_sinks():
    return subprocess.run(("pactl", "list", "sinks", "short"), check=True, capture_output=True,
                          text=True, timeout=5).stdout


def relevant(event_line):
    """A `pactl subscribe` line that can change whether sound plays. Our own pactl queries only add
    client events, so filtering them out also stops the watcher from waking itself. Pure."""
    return " on sink #" in event_line or " on sink-input #" in event_line


def emit(obj):
    sys.stdout.write(json.dumps({**obj, "at": time.strftime("%H:%M:%S")}) + "\n")
    sys.stdout.flush()


def replace_previous_instance():
    """One watcher per TV: a reconnect from the PC ends the copy a dropped link left behind."""
    try:
        old = int(PID_FILE.read_text().strip())
        cmdline = Path(f"/proc/{old}/cmdline").read_bytes()
        if old != os.getpid() and b"tv-audio-watch.py" in cmdline:
            os.kill(old, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()))


def main():
    os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # the PC went away: die quietly
    replace_previous_instance()

    # Raw fd reads (no Python-side buffer), so select() never sits on lines already read.
    sub = subprocess.Popen(("pactl", "subscribe"), stdout=subprocess.PIPE, bufsize=0)
    fd = sub.stdout.fileno()
    try:
        now = time.monotonic()
        gate = Gate(now, sound_playing(read_sinks()))
        emit({"event": "ready", "active": gate.active, "armed": gate.armed})
        next_alive = now + ALIVE_EVERY_S
        partial = b""
        while True:
            now = time.monotonic()
            wake = min(t for t in (gate.deadline(), next_alive) if t is not None)
            ready, _, _ = select.select([fd], [], [], max(0.0, wake - now))
            changed = False
            while ready:
                chunk = os.read(fd, 65536)
                if not chunk:
                    raise RuntimeError("pactl subscribe ended (audio server restarted?)")
                *lines, partial = (partial + chunk).split(b"\n")
                changed |= any(relevant(line.decode(errors="replace")) for line in lines)
                ready, _, _ = select.select([fd], [], [], 0)
            now = time.monotonic()
            active = sound_playing(read_sinks()) if changed else gate.active
            for event in gate.update(now, active):
                emit(event)
            if now >= next_alive:
                emit({"event": "alive"})
                next_alive = now + ALIVE_EVERY_S
    finally:
        sub.terminate()


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(f"tv-audio-watch: {error}", file=sys.stderr)
        sys.exit(1)
