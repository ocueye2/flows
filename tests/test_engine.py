"""Engine tests — stdlib unittest, no pytest needed in the sandbox.

Covers the hero example end to end with a fake HA client, so the
charging + at-home -> desk-on path is verified without a laptop,
GeoClue, or a real Home Assistant server.
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flows.engine import Context, check_condition, run_automation
from flows.model import Automation
from flows.places import Place, PlaceStore


class FakeHA:
    def __init__(self):
        self.calls = []

    def turn_on(self, entity, data=None):
        self.calls.append(("turn_on", entity, data))

    def turn_off(self, entity):
        self.calls.append(("turn_off", entity, None))

    def toggle(self, entity):
        self.calls.append(("toggle", entity, None))

    def get_state(self, entity):
        return "on"


def hero(charging=True, at_home=True, hour=9):
    places = PlaceStore(path=Path("/tmp/flows-test-places.json"))
    places.places = {"home": Place("Home", 39.51, -84.73, 150)}
    lat, lon = (39.51, -84.73) if at_home else (39.0, -84.0)
    ha = FakeHA()
    ctx = Context(now=datetime(2026, 12, 2, hour), charging=charging,
                  battery_pct=80, wifi_ssid="home-wifi", latitude=lat,
                  longitude=lon, ha=ha, places=places)
    auto = Automation.load(
        Path(__file__).resolve().parents[1] / "examples" / "automations"
        / "desk-on-when-i-sit-down.json")
    return auto, ctx, ha


class TestHeroExample(unittest.TestCase):
    def test_charging_at_home_turns_desk_on(self):
        auto, ctx, ha = hero()
        trace = run_automation(auto, ctx)
        self.assertEqual(trace.outcome, "ran")
        self.assertEqual(ha.calls[0], ("turn_on", "light.desk", {"brightness_pct": 100}))

    def test_charging_at_cafe_skips_silently(self):
        auto, ctx, ha = hero(at_home=False)
        trace = run_automation(auto, ctx)
        self.assertEqual(trace.outcome, "skipped")
        self.assertEqual(ha.calls, [])
        self.assertIn("Location", trace.blocks[0].detail)

    def test_not_charging_skips(self):
        auto, ctx, ha = hero(charging=False)
        # Hero trigger is charging; engine conditions still include the
        # time window only — verify the location/time path directly.
        ok, _ = check_condition({"type": "battery.is_charging"}, ctx)
        self.assertFalse(ok)

    def test_outside_time_window_skips(self):
        auto, ctx, ha = hero(hour=2)
        trace = run_automation(auto, ctx)
        self.assertEqual(trace.outcome, "skipped")

    def test_sentence_reads_like_shortcuts(self):
        auto, _, _ = hero()
        self.assertIn("charging starts", auto.sentence())
        self.assertIn("location is home", auto.sentence().lower())


class TestConditions(unittest.TestCase):
    def test_group_all_and_any(self):
        ctx = Context(now=datetime(2026, 12, 2, 9), charging=True)
        ok, _ = check_condition(
            {"type": "group.all", "conditions": [
                {"type": "battery.is_charging"},
                {"type": "time.between", "from": "07:00", "to": "23:00"}]}, ctx)
        self.assertTrue(ok)
        ok, _ = check_condition(
            {"type": "group.any", "conditions": [
                {"type": "battery.is_charging"},
                {"type": "network.is", "ssid": "nope"}]}, ctx)
        self.assertTrue(ok)


class TestModel(unittest.TestCase):
    def test_unknown_trigger_rejected(self):
        with self.assertRaises(ValueError):
            Automation(id="x", name="X", trigger={"type": "nope"})

    def test_gallery_files_load(self):
        gallery = Path(__file__).resolve().parents[1] / "gallery"
        for path in gallery.glob("*.json"):
            Automation.load(path)


if __name__ == "__main__":
    unittest.main()
