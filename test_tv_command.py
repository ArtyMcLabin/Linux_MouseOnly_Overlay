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
        self.rec.calls.clear()
        self.assertEqual(self.call("double-click"), [("xdotool", "click", "--repeat", "2", "1")])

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
