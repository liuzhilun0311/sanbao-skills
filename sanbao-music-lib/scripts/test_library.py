"""Behavior checks using two isolated catalogs; never touches the user's audio."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("music_library", Path(__file__).with_name("library.py"))
library = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(library)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = {"default_library": "all", "libraries": {}}
        self.tracks = {}
        for name, category in [("bgm", "scoring"), ("music", "pop")]:
            folder = self.root / name
            folder.mkdir()
            (folder / "001-sample.mp3").write_bytes((name + " fixture audio").encode())
            track = {
                "musicId": "A001", "legacyIds": ["0001"], "title": "warm sample",
                "category": category, "categoryChinese": category, "categorySlug": category,
                "relativePath": "001-sample.mp3", "duration": 60,
                "description": "warm cinematic narration" if name == "bgm" else "warm song",
            }
            self.tracks[name] = track
            self.config["libraries"][name] = {"root": str(folder)}
            self.save_catalog(name)

    def save_catalog(self, name):
        (self.root / name / "music_index.json").write_text(
            json.dumps([self.tracks[name]]), encoding="utf-8")

    def cli(self, *args):
        output = io.StringIO()
        with patch.object(library, "library_config", return_value=self.config):
            with redirect_stdout(output), redirect_stderr(io.StringIO()):
                library.main(list(args))
        return json.loads(output.getvalue())

    def test_default_search_keeps_both_namespaces(self):
        result = self.cli("search", "--query", "warm")
        self.assertEqual(result["totalMatches"], 2)
        self.assertEqual({x["qualifiedId"] for x in result["tracks"]}, {"bgm:A001", "music:A001"})
        self.assertTrue(all(x["matchEvidence"] and x["exists"] for x in result["tracks"]))

    def test_limit_applies_across_both_libraries(self):
        result = self.cli("search", "--query", "warm", "--limit", "1")
        self.assertEqual(result["totalMatches"], 2)
        self.assertEqual(len(result["tracks"]), 1)

    def test_each_library_preserves_its_tie_breaking_order(self):
        for name in ["bgm", "music"]:
            tracks = [{**self.tracks[name], "musicId": code, "legacyIds": []}
                      for code in ["A002", "B001"]]
            (self.root / name / "music_index.json").write_text(json.dumps(tracks), encoding="utf-8")
        bgm = self.cli("--library", "bgm", "search", "--query", "warm")
        music = self.cli("--library", "music", "search", "--query", "warm")
        self.assertEqual([x["musicId"] for x in bgm["tracks"]], ["A002", "B001"])
        self.assertEqual([x["musicId"] for x in music["tracks"]], ["B001", "A002"])

    def test_ambiguous_id_requires_library(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous music ID"):
            self.cli("get", "A001")
        result = self.cli("--library", "music", "get", "A001")
        self.assertEqual(result["tracks"][0]["qualifiedId"], "music:A001")

    def test_legacy_aliases_and_repeated_ids(self):
        result = self.cli("get", "bgm:0001", "music:0001", "bgm:A001")
        self.assertEqual([x["qualifiedId"] for x in result["tracks"]], ["bgm:A001", "music:A001"])
        with self.assertRaisesRegex(ValueError, "Ambiguous music ID"):
            self.cli("get", "0001")

    def test_selected_library_does_not_require_other_root(self):
        self.config["libraries"]["music"]["root"] = str(self.root / "not-installed")
        self.assertEqual(self.cli("--library", "bgm", "get", "A001")["tracks"][0]["library"], "bgm")
        with self.assertRaises(FileNotFoundError):
            self.cli("get", "bgm:A001")

    def test_category_and_use_mappings_remain_library_specific(self):
        result = self.cli("search", "--category", "scoring")
        self.assertEqual([x["library"] for x in result["tracks"]], ["bgm"])
        result = self.cli("search", "--use", "cinematic")
        self.assertEqual([x["library"] for x in result["tracks"]], ["bgm"])
        with self.assertRaisesRegex(ValueError, "Unknown video use"):
            self.cli("--library", "music", "search", "--use", "cinematic")
        uses = self.cli("uses")["libraries"]
        self.assertNotEqual(uses[0]["uses"], uses[1]["uses"])

    def test_copy_namespaces_same_ids_and_reuses_identical_files(self):
        dest = self.root / "project"
        first = self.cli("copy", "bgm:A001", "music:A001", "--dest", str(dest))
        self.assertEqual({Path(x["outputPath"]).name for x in first["tracks"]},
                         {"bgm-A001-sample.mp3", "music-A001-sample.mp3"})
        self.assertEqual((dest / "bgm-A001-sample.mp3").read_bytes(), b"bgm fixture audio")
        self.assertEqual((dest / "music-A001-sample.mp3").read_bytes(), b"music fixture audio")
        self.assertTrue(all(x["reused"] for x in
                            self.cli("copy", "bgm:A001", "music:A001", "--dest", str(dest))["tracks"]))

    def test_copy_conflict_is_detected_before_any_copy(self):
        dest = self.root / "project"
        dest.mkdir()
        (dest / "music-A001-sample.mp3").write_bytes(b"different")
        with self.assertRaises(FileExistsError):
            self.cli("copy", "bgm:A001", "music:A001", "--dest", str(dest))
        self.assertFalse((dest / "bgm-A001-sample.mp3").exists())
        self.assertEqual((dest / "music-A001-sample.mp3").read_bytes(), b"different")

    def test_outputs_cannot_be_written_to_unselected_library(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.cli("--library", "bgm", "copy", "A001", "--dest", str(self.root / "music" / "output"))
        with self.assertRaisesRegex(ValueError, "outside"):
            self.cli("--library", "bgm", "inventory", "--dest", str(self.root / "music" / "output.json"))

    def test_root_override_requires_one_library(self):
        with self.assertRaises(SystemExit) as caught:
            self.cli("--root", str(self.root / "bgm"), "get", "A001")
        self.assertEqual(caught.exception.code, 2)
        result = self.cli("--library", "bgm", "--root", str(self.root / "bgm"), "get", "A001")
        self.assertEqual(result["tracks"][0]["qualifiedId"], "bgm:A001")

    def test_invalid_index_is_not_hidden_by_html_fallback(self):
        folder = self.root / "bgm"
        (folder / "music_index.json").write_text("not json", encoding="utf-8")
        (folder / "index.html").write_text("const TRACKS = " + json.dumps([self.tracks["bgm"]]), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.cli("--library", "bgm", "get", "A001")
        (folder / "music_index.json").unlink()
        self.assertEqual(self.cli("--library", "bgm", "get", "A001")["tracks"][0]["qualifiedId"], "bgm:A001")

    def test_catalog_cannot_escape_library(self):
        self.tracks["bgm"]["relativePath"] = "../outside.mp3"
        self.save_catalog("bgm")
        with self.assertRaisesRegex(ValueError, "outside"):
            self.cli("--library", "bgm", "get", "A001")

    def test_inventory_exports_both_qualified_ids(self):
        dest = self.root / "project" / "inventory.json"
        result = self.cli("inventory", "--dest", str(dest))
        self.assertEqual(result["totalTracks"], 2)
        self.assertFalse(result["audioAnalysis"])
        payload = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual({x["qualifiedId"] for x in payload["tracks"]}, {"bgm:A001", "music:A001"})

    def test_missing_audio_is_skipped_by_search_and_rejected_by_copy(self):
        (self.root / "music" / "001-sample.mp3").unlink()
        self.assertEqual(self.cli("search", "--query", "warm")["totalMatches"], 1)
        with self.assertRaises(FileNotFoundError):
            self.cli("copy", "bgm:A001", "music:A001", "--dest", str(self.root / "project"))
        self.assertFalse((self.root / "project").exists())

    def test_invalid_duration_range_is_rejected(self):
        with self.assertRaises(SystemExit) as caught:
            self.cli("search", "--min-duration", "10", "--max-duration", "5")
        self.assertEqual(caught.exception.code, 2)
        with self.assertRaises(SystemExit):
            self.cli("search", "--min-duration", "nan")


if __name__ == "__main__":
    unittest.main()
