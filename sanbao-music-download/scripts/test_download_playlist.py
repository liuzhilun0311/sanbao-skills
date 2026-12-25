"""Verify cookie opt-out without reading cookies or contacting a platform."""

import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


SPEC = importlib.util.spec_from_file_location(
    "download_playlist", Path(__file__).with_name("download_playlist.py"))
MODULE = importlib.util.module_from_spec(SPEC)
STUB = types.ModuleType("musicdl")
STUB.musicdl = types.SimpleNamespace()
with mock.patch.dict(sys.modules, {"musicdl": STUB}):
    SPEC.loader.exec_module(MODULE)


class CookieChoiceTests(unittest.TestCase):
    def run_empty_playlist(self, folder, extra):
        client = mock.Mock()
        client.parseplaylist.return_value = []
        arguments = ["download_playlist.py", "https://y.qq.com/playlist/example", "--out", folder, *extra]
        with mock.patch.object(sys, "argv", arguments), \
                mock.patch.object(MODULE, "build_client", return_value=client) as build, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MODULE.main(), 1)
        client.download.assert_not_called()
        return build

    def test_opt_out_never_discovers_or_reads_cookie_files(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(MODULE, "find_cookie_file") as find, \
                mock.patch.object(MODULE, "load_cookies") as load:
            build = self.run_empty_playlist(folder, ["--no-cookies"])
            find.assert_not_called()
            load.assert_not_called()
            self.assertIsNone(build.call_args.args[2])

    def test_default_preserves_existing_cookie_lookup(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(MODULE, "find_cookie_file", return_value=Path("fixture.txt")) as find, \
                mock.patch.object(MODULE, "load_cookies", return_value="synthetic-cookie") as load:
            build = self.run_empty_playlist(folder, [])
            find.assert_called_once()
            load.assert_called_once_with(Path("fixture.txt"))
            self.assertEqual(build.call_args.args[2], "synthetic-cookie")


if __name__ == "__main__":
    unittest.main()
