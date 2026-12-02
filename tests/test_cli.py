"""CLI entry behaviour — launching with no arguments opens the UI.

``flows`` (and the AppImage / desktop icon, which pass no arguments)
must open the GTK UI, exactly like ``flows gui``. This was only a
docstring claim ("same as running ``flows``") with no test behind it,
so a regression here would silently turn a desktop double-click into
a no-op. The GUI itself is mocked out — this tests the routing, not
GTK.
"""
import unittest
from unittest import mock

from flows import cli


class TestNoArgsOpensUI(unittest.TestCase):
    def test_no_args_opens_gui(self):
        with mock.patch("flows.app.main", return_value=0) as gui:
            self.assertEqual(cli.main([]), 0)
            gui.assert_called_once_with()

    def test_gui_subcommand_opens_gui(self):
        with mock.patch("flows.app.main", return_value=0) as gui:
            self.assertEqual(cli.main(["gui"]), 0)
            gui.assert_called_once_with()

    def test_other_commands_do_not_open_gui(self):
        with mock.patch("flows.app.main") as gui:
            cli.main(["list"])
            gui.assert_not_called()

    def test_version_flag_still_works(self):
        # --version exits via argparse (SystemExit 0) before any GUI.
        with self.assertRaises(SystemExit) as ctx:
            cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
