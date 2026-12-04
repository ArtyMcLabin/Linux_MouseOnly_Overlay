#!/usr/bin/env python3
"""Tests for tv-command.py's fixed-name actions (the CRM /tv phone remote, thread b3bb1cea).

Every action is a constant name; anything else - an extra word, an argument, a shell character -
is refused. Runs anywhere (the X / PulseAudio calls are recorded, never executed).

Run: python test_tv_command.py
"""
import importlib.util
import os
import unittest
from pathlib import Path

if not hasattr(os, "getuid"):  # Windows test runs
    os.getuid = lambda: 1000

_spec = importlib.util.spec_from_file_location("tv_command", Path(__file__).with_name("tv-command.py"))
tv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tv)


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return "12345"


class RemoteActions(unittest.TestCase):
    def setUp(self):
        self.rec = Recorder()
        tv.run = self.rec

    def call(self, action):
        tv.main(action)
        return self.rec.calls

    def test_volume(self):
        self.assertEqual(self.call("volume-up"), [("pactl", "set-sink-volume", "@DEFAULT_SINK@", "+5%")])

    def test_keys(self):
        self.assertEqual(self.call("key-enter"), [("xdotool", "key", "--clearmodifiers", "Return")])
        for name in tv.KEYS:
            self.rec.calls.clear()
            self.assertEqual(self.call(name)[0][:3], ("xdotool", "key", "--clearmodifiers"))

    def test_mouse(self):
        self.assertEqual(self.call("mouse-left-far"), [("xdotool", "mousemove_relative", "--", "-300", "0")])

    def test_aimed_clicks_land_on_spot_then_restore_cursor(self):
        replies = {"getdisplaygeometry": "1920 1080", "getmouselocation": "X=100 Y=200 SCREEN=0 WINDOW=5"}

        def fake(*args):
            self.rec.calls.append(args)
            return replies.get(args[1], "")
        tv.run = fake
        real_sleep = tv.time.sleep
        tv.time.sleep = lambda s: self.rec.calls.append(("sleep", s))
        try:
            double = ("xdotool", "click", "--repeat", "2", "1")
            home = ("xdotool", "mousemove", "100", "200")
            acts = lambda: [c for c in self.rec.calls if c[0] == "sleep" or c[1] in ("mousemove", "click")]

            self.call("double-click")
            self.assertEqual(acts(), [("xdotool", "mousemove", "960", "540"), double, home])
            self.rec.calls.clear()
            self.call("double-double-click")
            self.assertEqual(acts(), [("xdotool", "mousemove", "960", "540"), double, ("sleep", 0.4), double, home])
            self.rec.calls.clear()
            self.call("skip-intro")
            self.assertEqual(acts(), [("xdotool", "mousemove", "1776", "962"), ("xdotool", "click", "1"), home])
        finally:
            tv.time.sleep = real_sleep

    def test_exit_fullscreen(self):
        calls = self.call("exit-fullscreen")
        self.assertEqual(calls[-1], ("wmctrl", "-ir", hex(12345), "-b", "remove,fullscreen"))

    def test_anything_but_a_fixed_name_is_refused(self):
        for bad in ("mouse-up 999", "key-up; rm -rf ~", "volume-up 100%", "type hello", "", "open-firefox"):
            with self.assertRaises(RuntimeError, msg=bad):
                tv.main(bad)
        self.assertEqual(self.rec.calls, [])


if __name__ == "__main__":
    unittest.main()
