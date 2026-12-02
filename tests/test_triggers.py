import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flows.triggers import Reading, TriggerWatcher


class TestTriggerWatcher(unittest.TestCase):
    def test_charging_edge_fires_once_after_debounce(self):
        events = []
        # Fake readings: not charging, then charging and staying there.
        readings = [Reading(False, 50), Reading(True, 51), Reading(True, 52)]
        watcher = TriggerWatcher(
            lambda t, r: events.append(t) if t.startswith("battery.charging") else None,
            debounce_s=0, read_power=lambda: readings.pop(0),
            read_wifi=lambda: None, interval_s=0)
        watcher.poll_once()  # not charging
        watcher.poll_once()  # edge -> fires (debounce 0)
        watcher.poll_once()  # still charging, no new edge
        self.assertEqual(events, ["battery.charging_started"])

    def test_flaky_cable_dropped_before_debounce(self):
        events = []
        watcher = TriggerWatcher(
            lambda t, r: events.append(t) if t.startswith("battery.charging") else None,
            debounce_s=100,
            read_power=lambda: Reading(True, 50),
            read_wifi=lambda: None)
        watcher.poll_once()
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main()
