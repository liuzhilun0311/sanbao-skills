"""Offline behavioral checks for audition controls, cache and playback library."""

import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import voice_bridge as bridge
import voice_library as library
from refresh_doubao_catalog import build_catalog
from refresh_bailian_catalog import ModelTables, build_voices, MODEL


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="voice-library-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.environment = patch.dict(os.environ, {
            "VOICE_BRIDGE_CONFIG": str(self.root / "config.json"),
            "DOUBAO_TTS_API_KEY": "offline-key-do-not-export",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.network = patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def args(self, *values):
        return bridge.parser().parse_args(["preview", "--library", str(self.root / "samples"), *values])

    def test_bailian_catalog_parser_respects_model_section_and_header_columns(self):
        parser = ModelTables()
        parser.feed(
            f"<h3>{MODEL}</h3><table><tr><th>音色信息</th><th>语种</th><th>性别</th>"
            "<th>特性支持</th></tr><tr><td>名称: Examplevoice 参数: exact-id_v3.1</td>"
            "<td>英语</td><td>女</td><td>指令控制: 不支持</td></tr></table>"
            "<h2>Other model</h2><table><tr><td>名称: Wrongvoice 参数: wrong</td></tr></table>"
        )
        voices = build_voices(parser.rows)
        self.assertEqual(len(voices), 1)
        self.assertEqual(voices[0]["id"], "exact-id_v3.1")
        self.assertEqual(voices[0]["language"], "英语")
        self.assertEqual(voices[0]["gender"], "女")
        self.assertFalse(voices[0]["instructionSupported"])

    def test_catalogue_uses_unique_ids_and_all_official_tags(self):
        data = library.catalog(bridge)
        ids = [v["id"] for v in data["voices"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreater(len(ids), 60)
        controls = data["controls"]
        self.assertEqual(sum(len(entries) for entries in controls.values()), 82)
        self.assertEqual(len(controls["vocal"]), 28)
        self.assertEqual(library.resolve_voice("\u56e2\u5b50", data, bridge)["id"],
                         bridge.DEFAULTS["doubao"]["voice"])
        # Reject a changed page rather than replacing the valid local snapshot.
        with self.assertRaises(bridge.BridgeError):
            build_catalog([], [])

    def test_aliases_compile_canonical_inline_tags_without_dirtying_caption_text(self):
        args = self.args("--voice", "\u56e2\u5b50", "--emotion", "\u5f00\u5fc3",
                         "--delivery", "\u8f7b\u67d4", "--vocal", "\u8f7b\u7b11")
        settings, _, spec, fingerprint = library.preview_spec(args, bridge)
        self.assertTrue(spec["requestText"].startswith("[happy] [soft] "))
        self.assertTrue(spec["requestText"].endswith("[chuckles]"))
        self.assertNotIn("[", spec["text"])
        english = self.args("--voice", bridge.DEFAULTS["doubao"]["voice"], "--emotion", "happy",
                            "--delivery", "soft", "--vocal", "chuckles")
        self.assertEqual(library.preview_spec(english, bridge)[3], fingerprint)
        scene = {"voice": spec["voice"], "speed": 1, "emotion": "",
                 "instructions": "", "inline_tags": True}
        _, _, body = bridge.make_request("doubao", settings, scene, spec["requestText"])
        self.assertTrue(body["enable_markdown_filter"])
        self.assertEqual(body["text"], spec["requestText"])

    def test_dry_run_does_not_read_key_create_files_or_request_audio(self):
        args = self.args("--dry-run", "--pitch", "\u9ad8\u97f3", "--volume", "\u5c0f\u58f0")
        with patch.object(bridge, "get_key", side_effect=AssertionError("No credentials")):
            result = library.preview(args, bridge)
        self.assertEqual(result["networkRequestsMade"], 0)
        self.assertEqual(result["wouldMakeRequests"], 1)
        self.assertFalse((self.root / "samples").exists())

    def test_cached_playback_avoids_key_and_network(self):
        args = self.args("--voice", "Tina\u8001\u5e08", "--emotion", "happy")
        pcm = b"\x01\x00" * bridge.RATE
        with patch.object(bridge, "synthesize_chunk", return_value=pcm) as synthesis:
            first = library.preview(args, bridge)
        self.assertEqual(synthesis.call_count, 1)
        self.assertFalse(first["cached"])
        self.assertEqual(first["durationSeconds"], 1)
        with patch.object(bridge, "get_key", side_effect=AssertionError("No key")), \
                patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No POST")):
            second = library.preview(args, bridge)
        self.assertTrue(second["cached"])
        self.assertEqual(second["networkRequestsMade"], 0)
        self.assertEqual(second["sampleCount"], 1)
        self.assertNotIn("offline-key-do-not-export", Path(first["metadata"]).read_text(encoding="utf-8"))
        self.assertIn("<audio controls", Path(second["gallery"]).read_text(encoding="utf-8"))

    def test_changed_controls_text_speed_and_take_produce_different_samples(self):
        variants = [
            (), ("--emotion", "happy"), ("--speed", "1.1"),
            ("--text", "Different text."), ("--take", "2"),
            ("--vocal", "chuckles"), ("--instructions", "Warm and natural."),
        ]
        paths = []
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400) as synthesis:
            for values in variants:
                paths.append(library.preview(self.args(*values), bridge)["audio"])
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(synthesis.call_count, len(variants))

    def test_pause_appends_exact_silence_and_reuses_base_without_credentials(self):
        pcm = b"\x01\x00" * bridge.RATE
        with patch.object(bridge, "synthesize_chunk", return_value=pcm) as synthesis:
            first = library.preview(self.args("--pause-after", ".3"), bridge)
        self.assertEqual(synthesis.call_count, 1)
        self.assertEqual(first["networkRequestsMade"], 1)
        self.assertEqual(first["durationSeconds"], 1.3)
        self.assertEqual(bridge.read_pcm(Path(first["audio"])),
                         pcm + b"\x00\x00" * 7200)
        self.assertEqual(bridge.read_json(Path(first["metadata"]))["pause_after"], .3)
        with patch.object(bridge, "get_key", side_effect=AssertionError("No key")), \
                patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No POST")):
            check = library.preview(self.args("--pause-after", ".7", "--dry-run"), bridge)
            self.assertEqual(check["wouldMakeRequests"], 0)
            changed = library.preview(self.args("--pause-after", ".7"), bridge)
            base = library.preview(self.args("--pause-after", "0"), bridge)
            repeat = library.preview(self.args("--pause-after", ".3"), bridge)
        self.assertEqual(changed["networkRequestsMade"], 0)
        self.assertEqual(changed["durationSeconds"], 1.7)
        self.assertTrue(base["cached"])
        self.assertTrue(repeat["cached"])
        self.assertEqual(bridge.read_pcm(Path(base["audio"])), pcm)

    def test_zero_pause_preserves_legacy_fingerprint(self):
        _, _, spec, fingerprint = library.preview_spec(self.args("--pause-after", "0"), bridge)
        self.assertNotIn("pause_after", spec)
        import hashlib
        self.assertEqual(fingerprint, hashlib.sha256(
            json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest())

    def test_bad_controls_or_conflicts_stop_before_paid_request(self):
        for values in (
            ("--emotion", "made-up-emotion"), ("--voice", "not-a-real-voice"),
            ("--pitch", "high pitch,low pitch"), ("--speed", "nan"),
            ("--text", "[happy] hidden tag"), ("--text", "x" * 151),
            ("--pause-after", "-1"), ("--pause-after", "60.1"),
            ("--pause-after", "nan"), ("--pause-after", "inf"),
        ):
            with self.subTest(values=values), \
                    patch.object(bridge, "get_key", side_effect=AssertionError("No key")), \
                    self.assertRaises(bridge.BridgeError):
                library.preview(self.args(*values), bridge)

    def test_corrupt_cache_does_not_silently_charge_again(self):
        args = self.args()
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400):
            first = library.preview(args, bridge)
        Path(first["audio"]).write_bytes(b"corrupt")
        with patch.object(bridge, "get_key", side_effect=AssertionError("No key")), \
                self.assertRaisesRegex(bridge.BridgeError, "damaged"):
            library.preview(args, bridge)

    def test_failed_paid_request_is_not_retried_and_lock_is_released(self):
        args = self.args()
        with patch.object(bridge, "synthesize_chunk", side_effect=bridge.BridgeError("mock failure")) as synthesis:
            with self.assertRaisesRegex(bridge.BridgeError, "mock failure"):
                library.preview(args, bridge)
        self.assertEqual(synthesis.call_count, 1)
        self.assertFalse(list((self.root / "samples").rglob("generating.lock")))
        self.assertFalse(list((self.root / "samples").rglob("sample.json")))

    def test_lock_stops_duplicate_paid_request_and_is_not_removed(self):
        args = self.args()
        fingerprint = library.preview_spec(args, bridge)[3]
        folder = self.root / "samples" / fingerprint
        folder.mkdir(parents=True)
        lock = folder / "generating.lock"
        lock.write_text("Another process", encoding="utf-8")
        with patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No POST")), \
                self.assertRaisesRegex(bridge.BridgeError, "already generating"):
            library.preview(args, bridge)
        self.assertTrue(lock.exists())

    def test_gallery_escapes_text_and_uses_relative_audio_paths(self):
        args = self.args("--text", '<script>alert("x")</script>', "--instructions", 'a" onclick="bad')
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400):
            result = library.preview(args, bridge)
        page = Path(result["gallery"]).read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn('<script>alert("x")</script>', page)
        self.assertNotIn('onclick="bad', page)
        self.assertNotIn("offline-key-do-not-export", page)
        self.assertNotIn(str(self.root), page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
