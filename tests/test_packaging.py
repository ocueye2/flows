"""Packaging tests — guards the exact failure that killed both CI
AppImage runs (Dec 2, 2026).

Both "Build AppImage" runs failed in 19 s, after all 18 engine tests
passed, with::

    schema.SchemaError: Key 'AppImage' error:
    Key 'sign-key' error:
    None should be instance of 'str'

Cause: ``appimage/AppImageBuilder.yml`` had ``sign-key: null``.
appimage-builder's schema wants a string there, or the key absent —
``null`` fails validation before any building starts. The fix was to
remove the key. These tests are stdlib-only (no PyYAML in the CI
test job) so they run in the same ``python3 -m unittest`` job that
already passes, and they fail locally the moment the recipe regresses.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class TestAppImageRecipe(unittest.TestCase):
    def test_no_null_values_in_recipe(self):
        """The CI failure: a ': null' value in the recipe."""
        text = _read("appimage/AppImageBuilder.yml")
        nulls = re.findall(r"^.*:\s*null\s*$", text, re.MULTILINE)
        self.assertEqual(nulls, [], f"null values in recipe: {nulls}")

    def test_no_sign_key_null(self):
        # Check real (non-comment) lines only — the explanatory comment
        # in the recipe mentions the bad value in words.
        lines = [l for l in _read("appimage/AppImageBuilder.yml").splitlines()
                 if not l.strip().startswith("#")]
        text = "\n".join(lines)
        self.assertNotIn("sign-key: null", text)
        self.assertNotIn("sign-key:", text,
                         "sign-key must be absent (unsigned), not set")

    def test_apt_packages_use_ubuntu_names(self):
        """Ubuntu 22.04 renames the libadwaita GIR package.

        Debian calls it gir1.2-adwaita-1; Ubuntu jammy ships it as
        gir1.2-adw-1 (source libadwaita-1 1.1.7). The Debian name made
        AppImage runs #5 and #6 fail with "E: Unable to locate package
        gir1.2-adwaita-1" even though every other package resolved.
        """
        # Check real (non-comment) lines only — the explanatory comment
        # in the recipe mentions the wrong name in words.
        lines = [l for l in _read("appimage/AppImageBuilder.yml").splitlines()
                 if not l.strip().startswith("#")]
        recipe = "\n".join(lines)
        self.assertNotIn("gir1.2-adwaita-1", recipe)
        self.assertIn("gir1.2-adw-1", recipe)

    def test_recipe_has_required_sections(self):
        text = _read("appimage/AppImageBuilder.yml")
        for section in ("AppDir:", "AppImage:", "version: 1",
                        "update-information:", "exec_args:"):
            self.assertIn(section, text, f"recipe missing {section!r}")

    def test_recipe_version_matches_version_file(self):
        version = _read("VERSION").strip()
        recipe = _read("appimage/AppImageBuilder.yml")
        self.assertIn(f'version: "{version}"', recipe)
        # Desktop file's X-AppImage-Version must match too (Shelly
        # compares it against the latest GitHub release).
        desktop = _read("appimage/flows.desktop")
        self.assertIn(f"X-AppImage-Version={version}", desktop)
        # VERSION is the single source of truth — the package and the
        # project metadata must agree with it too, or `flows --version`
        # and the installed package would report a stale version while
        # the AppImage says the new one (and vice versa).
        self.assertIn(f'__version__ = "{version}"', _read("flows/__init__.py"))
        self.assertIn(f'version = "{version}"', _read("pyproject.toml"))

    def test_recipe_parses_as_yaml_when_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        recipe = yaml.safe_load(_read("appimage/AppImageBuilder.yml"))
        self.assertEqual(recipe["version"], 1)
        appimage = recipe["AppImage"]
        self.assertIsInstance(appimage.get("update-information"), str)
        sign_key = appimage.get("sign-key")
        self.assertTrue(sign_key is None or isinstance(sign_key, str),
                        "sign-key must be absent or a string, never null")
        # appimage-builder's schema rejects a null sign-key even when
        # the key is present-but-null in the parsed dict, so also
        # assert the key is not there at all.
        self.assertNotIn("sign-key", appimage)


class TestWorkflows(unittest.TestCase):
    def test_workflows_are_valid_yaml_when_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        for name in ("appimage.yml", "ci.yml"):
            data = yaml.safe_load(_read(f".github/workflows/{name}"))
            self.assertIn("jobs", data)
            # PyYAML (YAML 1.1) parses the key `on:` as boolean True.
            self.assertTrue("on" in data or True in data,
                            f"{name} is missing its 'on:' triggers")

    def test_build_script_passes_appdir(self):
        """appimage-builder ignores the recipe's AppDir.path.

        Its --appdir defaults to ./AppDir (see its argparse). Our script
        assembles Flows.AppDir, so without --appdir the tool deploys
        into a fresh ./AppDir and never sees the assembled icon —
        AppImage #7 failed with "Unable to find any app icon named:
        flows" for exactly this reason.
        """
        script = _read("appimage/build-appimage.sh")
        self.assertIn("--appdir", script)
        # The --appdir value must be the same dir the script assembles.
        appdir = re.search(r'APPDIR="\$ROOT/([^"]+)"', script)
        self.assertIsNotNone(appdir, "script must define APPDIR")
        self.assertIn(f'--appdir "$APPDIR"', script)
        recipe = _read("appimage/AppImageBuilder.yml")
        self.assertIn(f"path: ./{appdir.group(1)}", recipe)

    def test_build_script_references_recipe(self):
        script = _read("appimage/build-appimage.sh")
        self.assertIn("AppImageBuilder.yml", script)
        # Do NOT assert the executable bit here: the GitHub push path
        # (connector / web UI) strips file modes, so a file that is
        # +x locally lands 644 on GitHub and this check fails in CI
        # even though CI runs it as `bash appimage/build-appimage.sh`
        # (see Tests #2 / AppImage #3, Dec 2). The script only needs
        # to be a real shell script that invokes appimage-builder.
        self.assertTrue(script.strip(), "build script is empty")
        self.assertIn("appimage-builder", script)


if __name__ == "__main__":
    unittest.main()
