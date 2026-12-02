"""Add-on tests — install from a local folder, dispatch a provider
action through the engine, reject a bad manifest, refuse a tarball
that tries to escape its directory."""
import sys
import tarfile
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flows.addons import AddonError, install_local, list_installed, remove
from flows.engine import Context, run_automation
from flows.model import Automation
from flows.providers import load_providers
from flows.triggers import seconds_until_next_time_trigger

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "addons" / "webhook-notify"


class TestAddons(unittest.TestCase):
    def setUp(self):
        self.dir = Path("/tmp/flows-test-addons")
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True)

    def test_install_local_and_dispatch(self):
        dest = install_local(EXAMPLE, self.dir)
        self.assertTrue((dest / "flows-addon.json").is_file())
        providers = load_providers(self.dir)
        self.assertEqual([p.name for p in providers], ["webhook-notify"])
        self.assertEqual(providers[0].action_types(), ["webhook.post"])
        # Dispatch through the engine with a fake webhook handler:
        # point it at a URL that will fail fast (unreachable host) and
        # check the trace records the failure visibly, not silently.
        auto = Automation(id="x", name="X", actions=[
            {"type": "webhook.post", "url": "http://127.0.0.1:9/hook",
             "body": '{"text": "hi"}'}])
        trace = run_automation(auto, Context(providers=providers))
        self.assertEqual(trace.outcome, "failed")
        self.assertIn("webhook", trace.blocks[0].detail.lower())

    def test_list_and_remove(self):
        install_local(EXAMPLE, self.dir)
        self.assertEqual([a["name"] for a in list_installed(self.dir)], ["webhook-notify"])
        self.assertTrue(remove("webhook-notify", self.dir))
        self.assertEqual(list_installed(self.dir), [])

    def test_bad_manifest_rejected(self):
        bad = self.dir / "bad"
        bad.mkdir()
        (bad / "flows-addon.json").write_text('{"name": "bad"}')
        with self.assertRaises(AddonError):
            install_local(bad, self.dir)

    def test_tarball_path_traversal_refused(self):
        from flows.addons import _safe_extract
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("../evil.txt")
            data = b"evil"
            info.size = len(data)
            tar.addfile(info, BytesIO(data))
        buf.seek(0)
        with tarfile.open(fileobj=buf, mode="r:gz") as tar:
            with self.assertRaises(AddonError):
                _safe_extract(tar, self.dir / "out")


class TestEfficientTriggers(unittest.TestCase):
    def test_next_time_trigger_today(self):
        now = datetime(2026, 12, 2, 9, 0)  # Wednesday
        wait = seconds_until_next_time_trigger(
            {"type": "time.of_day", "time": "07:30"}, now)
        self.assertAlmostEqual(wait, 22.5 * 3600)  # tomorrow 07:30

    def test_next_time_trigger_later_today(self):
        now = datetime(2026, 12, 2, 9, 0)
        wait = seconds_until_next_time_trigger(
            {"type": "time.of_day", "time": "10:00"}, now)
        self.assertAlmostEqual(wait, 3600)

    def test_next_time_trigger_skips_wrong_day(self):
        now = datetime(2026, 12, 2, 9, 0)  # Wednesday
        wait = seconds_until_next_time_trigger(
            {"type": "time.of_day", "time": "07:30", "days": ["Mon"]}, now)
        # Next Monday 07:30 is 5 days minus 1.5h away.
        self.assertAlmostEqual(wait, (5 * 24 - 1.5) * 3600)

    def test_non_time_trigger_is_none(self):
        now = datetime(2026, 12, 2, 9, 0)
        self.assertIsNone(seconds_until_next_time_trigger(
            {"type": "battery.charging_started"}, now))


if __name__ == "__main__":
    unittest.main()
