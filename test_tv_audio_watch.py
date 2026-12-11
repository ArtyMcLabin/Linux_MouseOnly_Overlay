#!/usr/bin/env python3
"""Tests for tv-audio-watch.py's 10 s on / 10 s off rule (personal-CRM feedback 1ef8f44e).

Run: python test_tv_audio_watch.py   (stdlib only, runs anywhere - no audio server touched)
"""
import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("tv_audio_watch", Path(__file__).with_name("tv-audio-watch.py"))
aw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aw)


def names(events):
    return [e["event"] for e in events]


class GateRule(unittest.TestCase):
    def test_ten_seconds_of_sound_fires_once(self):
        g = aw.Gate(0, False)
        self.assertEqual(names(g.update(1, True)), ["audio"])
        self.assertEqual(g.deadline(), 11)
        self.assertEqual(names(g.update(10.9, True)), [])
        self.assertEqual(names(g.update(11, True)), ["screens-off"])
        self.assertEqual(names(g.update(500, True)), [])  # a whole film: no repeat
        self.assertIsNone(g.deadline())

    def test_short_sound_never_fires(self):
        g = aw.Gate(0, False)
        g.update(1, True)
        self.assertEqual(names(g.update(9, False)), ["audio"])
        self.assertEqual(names(g.update(100, False)), [])

    def test_gap_restarts_the_ten_seconds(self):
        g = aw.Gate(0, False)
        g.update(0, True)
        g.update(8, False)
        g.update(9, True)
        self.assertEqual(names(g.update(18, True)), [])
        self.assertEqual(names(g.update(19, True)), ["screens-off"])

    def test_rearms_only_after_ten_seconds_of_silence(self):
        g = aw.Gate(0, True)
        g.armed = True
        g.update(10, True)  # fires
        g.update(20, False)  # pause
        self.assertEqual(names(g.update(25, True)), ["audio"])  # 5 s pause: still disarmed
        self.assertEqual(names(g.update(40, True)), [])
        g.update(50, False)
        self.assertEqual(g.deadline(), 60)
        self.assertEqual(names(g.update(60, False)), ["rearmed"])
        g.update(61, True)
        self.assertEqual(names(g.update(71, True)), ["screens-off"])

    def test_starting_mid_sound_waits_for_a_pause(self):
        g = aw.Gate(0, True)
        self.assertFalse(g.armed)
        self.assertEqual(names(g.update(100, True)), [])
        g.update(101, False)
        self.assertEqual(names(g.update(111, False)), ["rearmed"])

    def test_starting_silent_is_armed(self):
        self.assertTrue(aw.Gate(0, False).armed)


class Parsing(unittest.TestCase):
    SINKS = ("52\talsa_output.pci-0000_05_00.6.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
             "60\talsa_output.pci-0000_01_00.1.hdmi-stereo\tPipeWire\ts32le 2ch 48000Hz\t{}\n")

    def test_running_sink_is_sound(self):
        self.assertTrue(aw.sound_playing(self.SINKS.format("RUNNING")))

    def test_idle_and_suspended_are_silence(self):
        self.assertFalse(aw.sound_playing(self.SINKS.format("IDLE")))
        self.assertFalse(aw.sound_playing(self.SINKS.format("SUSPENDED")))
        self.assertFalse(aw.sound_playing(""))

    def test_only_sink_events_wake_it(self):
        self.assertTrue(aw.relevant("Event 'change' on sink #60"))
        self.assertTrue(aw.relevant("Event 'new' on sink-input #1967"))
        self.assertFalse(aw.relevant("Event 'new' on client #1972"))  # our own pactl queries
        self.assertFalse(aw.relevant("Event 'change' on source #60"))


if __name__ == "__main__":
    unittest.main()
