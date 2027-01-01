"""Offline HTTP behavior checks. Provider calls are always mocked."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import library_server as server


class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="voice-web-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        environment = patch.dict(os.environ, {
            "VOICE_BRIDGE_DATA": str(self.root / "data"),
            "VOICE_BRIDGE_CONFIG": str(self.root / "config.json"),
            "DOUBAO_TTS_API_KEY": "offline-no-real-key",
            "DASHSCOPE_API_KEY": "offline-bailian-key",
        })
        environment.start()
        self.addCleanup(environment.stop)
        server.bridge.atomic_json(self.root / "config.json", {"bailian": {"workspace": "test-workspace"}})
        self.app = server.App(root=self.root / "samples")
        thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def request(self, path, payload=None, token=True, headers=None):
        headers = dict(headers or {})
        if token:
            headers["X-Session-Token"] = self.app.token
        if payload is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.app.origin + path, headers=headers,
            data=json.dumps(payload).encode() if payload is not None else None)
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=8)

    def test_platform_catalogues_are_separate_and_never_expose_credentials(self):
        with self.request("/", token=False) as response:
            page = response.read().decode()
        self.assertIn(f'name="voice-library-session" content="{self.app.token}"', page)
        self.assertNotIn("offline-", page)
        with self.request("/api/catalog") as response:
            data = json.load(response)
        self.assertEqual([p["id"] for p in data["providers"]], ["doubao", "bailian"])
        doubao, bailian = data["providers"]
        self.assertEqual(len(doubao["voices"]), 68)
        self.assertGreater(len(bailian["voices"]), 100)
        self.assertTrue(doubao["controls"]["vocal"])
        self.assertFalse(bailian["controls"]["vocal"])
        self.assertNotIn("offline-", json.dumps(data))
        self.assertNotIn("key_dpapi", json.dumps(data))

    def test_preferences_survive_reopening_without_provider_calls(self):
        preferences = {"version": 1, "current": "bailian", "drafts": {
            "bailian": {"form": {"provider": "bailian", "voice": "longanhuan_v3.1",
                                "speed": 1.2, "text": "Remember this", "pause_after": 0.7,
                                "instructions": "warm", "model_params": {}, "take": "2"},
                        "voiceSearch": "teacher", "sampleSearch": "hello"},
            "doubao": {"form": {"provider": "doubao",
                               "voice": server.bridge.DEFAULTS["doubao"]["voice"], "speed": 0.9},
                       "voiceSearch": "", "sampleSearch": ""}}}
        with patch.object(server.bridge, "synthesize_chunk", side_effect=AssertionError("No paid calls")):
            with self.request("/api/preferences") as response:
                self.assertIsNone(json.load(response)["preferences"])
            with self.request("/api/preferences", preferences) as response:
                self.assertTrue(json.load(response)["saved"])
            with self.request("/api/preferences") as response:
                self.assertEqual(json.load(response)["preferences"], preferences)
            self.assertEqual(server.bridge.read_json(server.data_root() / "preferences.json"), preferences)
            with self.assertRaises(urllib.error.HTTPError):
                self.request("/api/preferences", {**preferences, "apiKey": "must-not-save"})
            with self.request("/api/preferences") as response:
                self.assertEqual(json.load(response)["preferences"], preferences)
            (server.data_root() / "preferences.json").write_text("broken", encoding="utf-8")
            with self.request("/api/preferences") as response:
                self.assertIsNone(json.load(response)["preferences"])

    def test_older_queued_save_cannot_overwrite_exit_save(self):
        latest = {"version": 1, "revision": 300, "current": "doubao", "drafts": {
            "doubao": {"form": {"provider": "doubao", "speed": 1.3},
                       "voiceSearch": "", "sampleSearch": ""}}}
        older = {**latest, "revision": 200, "drafts": {
            "doubao": {"form": {"provider": "doubao", "speed": 1.2},
                       "voiceSearch": "", "sampleSearch": ""}}}
        with self.request("/api/preferences", latest) as response:
            self.assertTrue(json.load(response)["saved"])
        with self.request("/api/preferences", older) as response:
            self.assertFalse(json.load(response)["saved"])
        with self.request("/api/preferences") as response:
            self.assertEqual(json.load(response)["preferences"], latest)

    def test_corrupt_fields_recover_without_discarding_valid_choices(self):
        value = {"version": 1, "revision": 50, "current": "obsolete-platform", "drafts": {
            "doubao": {"form": {"provider": "doubao", "speed": 1.2, "text": None,
                               "vocal_position": "invalid", "voice": "removed-voice",
                               "emotion": "retired-tag", "pause_after": False},
                       "voiceSearch": [], "sampleSearch": "keep"},
            "bailian": {"form": {"provider": "bailian", "text": "keep this",
                                "model_params": {"language_hints": "wrong type"}},
                        "voiceSearch": "", "sampleSearch": ""}}}
        with self.assertRaises(server.bridge.BridgeError):
            server.validate_preferences(value)
        server.bridge.atomic_json(server.data_root() / "preferences.json", value)
        with self.request("/api/preferences") as response:
            restored = json.load(response)["preferences"]
        self.assertEqual(restored["current"], "doubao")
        self.assertEqual(restored["drafts"]["doubao"],
                         {"form": {"provider": "doubao", "speed": 1.2},
                          "voiceSearch": "", "sampleSearch": "keep"})
        self.assertEqual(restored["drafts"]["bailian"]["form"],
                         {"provider": "bailian", "text": "keep this"})

    def test_service_reuse_requires_matching_build_and_library(self):
        server.bridge.atomic_json(server.data_root() / "server.json",
                                  {"port": self.app.server_port, "token": self.app.token})
        self.assertEqual(server.running_url(self.app.library_root), self.app.origin + "/")
        self.assertIsNone(server.running_url(self.root / "another-library"))
        for health in ({"app": "voice-library", "version": 4},
                       {"app": "voice-library", "version": server.SERVER_VERSION,
                        "build": "old-build", "skillRoot": str(server.BRIDGE_ROOT),
                        "sampleLibrary": str(self.app.library_root)}):
            with patch.object(server.urllib.request.OpenerDirector, "open",
                              return_value=io.BytesIO(json.dumps(health).encode())):
                self.assertIsNone(server.running_url(self.app.library_root))

    def test_token_origin_and_host_checks_block_paid_actions(self):
        with patch.object(server.bridge, "synthesize_chunk") as synthesis:
            for token, headers in [(False, {}), (True, {"Origin": "https://foreign.example"}),
                                   (True, {"Host": "foreign.example"})]:
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    self.request("/api/preview", {"text": "test"}, token, headers)
                self.assertEqual(failure.exception.code, 403)
            synthesis.assert_not_called()

    def test_dry_run_is_free_and_cached_generation_downloads_exact_wav(self):
        payload = {"provider": "doubao", "text": "offline test", "emotion": "happy"}
        with patch.object(server.bridge, "get_key", side_effect=AssertionError("No key for check")):
            with self.request("/api/check", payload) as response:
                self.assertEqual(json.load(response)["wouldMakeRequests"], 1)
        pcm = b"\x01\x00" * server.bridge.RATE
        with patch.object(server.bridge, "synthesize_chunk", return_value=pcm) as synthesis:
            with self.request("/api/preview", payload) as response:
                result = json.load(response)
            self.assertFalse(result["cached"])
            with self.request("/api/preview", payload) as response:
                self.assertTrue(json.load(response)["cached"])
            self.assertEqual(synthesis.call_count, 1)
        fingerprint = Path(result["audio"]).parent.name
        with self.request(f"/audio/{fingerprint}/audio.wav") as response:
            self.assertEqual(response.headers["Content-Type"], "audio/wav")
            self.assertEqual(response.read(), server.bridge.wav_bytes(pcm))
        with self.request("/api/samples") as response:
            self.assertEqual(len(json.load(response)["samples"]), 1)

    def test_bailian_uses_its_own_voice_and_instruction_request(self):
        payload = {"provider": "bailian", "voice": "longanhuan_v3.1",
                   "text": "offline", "instructions": "warm", "speed": 1.1}
        with patch.object(server.bridge, "synthesize_chunk", return_value=b"\x00\x00" * 240) as synthesis:
            with self.request("/api/preview", payload) as response:
                self.assertEqual(json.load(response)["networkRequestsMade"], 1)
            provider, settings, scene, text, _ = synthesis.call_args.args
            self.assertEqual(provider, "bailian")
            self.assertEqual(scene["instructions"], "warm")
            self.assertEqual(text, "offline")
            _, _, body = server.bridge.make_request(provider, settings, scene, text)
            self.assertEqual(body["input"]["voice"], "longanhuan_v3.1")
            self.assertNotIn("[happy]", body["input"]["text"])
        with self.assertRaises(urllib.error.HTTPError):
            self.request("/api/check", {**payload, "emotion": "happy"})

    def test_pause_download_and_reuse_for_both_platforms(self):
        pcm = b"\x01\x00" * 240
        for provider in ("doubao", "bailian"):
            payload = {"provider": provider, "text": "pause test", "pause_after": .2}
            with patch.object(server.bridge, "synthesize_chunk", return_value=pcm) as synthesis:
                with self.request("/api/preview", payload) as response:
                    result = json.load(response)
                self.assertEqual(synthesis.call_count, 1)
                self.assertNotIn("pause_after", synthesis.call_args.args[2])
            fingerprint = Path(result["audio"]).parent.name
            with self.request(f"/audio/{fingerprint}/audio.wav") as response:
                self.assertEqual(response.read(),
                                 server.bridge.wav_bytes(pcm + b"\x00\x00" * 4800))
            with patch.object(server.bridge, "get_key", side_effect=AssertionError("No paid request")):
                with self.request("/api/preview", {**payload, "pause_after": 60}) as response:
                    self.assertEqual(json.load(response)["networkRequestsMade"], 0)
            with self.request("/api/samples") as response:
                records = json.load(response)["samples"]
            saved = next(record for record in records if record["fingerprint"] == fingerprint)
            self.assertEqual(saved["pause_after"], .2)
        for value in (-1, 61, "nan"):
            with self.assertRaises(urllib.error.HTTPError) as failure:
                self.request("/api/check", {"pause_after": value})
            self.assertEqual(failure.exception.code, 400)

    def test_same_voice_text_from_other_platform_cannot_reuse_cache(self):
        doubao = server.preview_args({"provider": "doubao", "text": "same"}, self.root)
        bailian = server.preview_args({"provider": "bailian", "text": "same"}, self.root)
        self.assertNotEqual(server.library.preview_spec(doubao, server.bridge)[3],
                            server.library.preview_spec(bailian, server.bridge)[3])

    def test_native_contract_dry_run_and_platform_rejection(self):
        with self.request("/api/catalog") as response:
            providers = json.load(response)["providers"]
        self.assertIn("silence_duration", [entry["path"] for entry in providers[0]["modelInputs"]["fields"]])
        self.assertNotIn("silence_duration", [entry["path"] for entry in providers[1]["modelInputs"]["fields"]])
        with patch.object(server.bridge, "get_key", side_effect=AssertionError("Free check")):
            with self.request("/api/check", {"provider":"doubao", "pause_after":1,
                    "model_params":{"silence_duration":500,"voice_settings":{"volume":1.2}}}) as response:
                result = json.load(response)
        self.assertEqual(result["modelRequest"]["body"]["silence_duration"],500)
        self.assertNotIn("pause_after",result["modelRequest"]["body"])
        self.assertEqual(result["localProcessing"]["pause_after"],1)
        for payload in (
            {"provider":"bailian","model_params":{"silence_duration":500}},
            {"model_params":{"headers":{"Authorization":"untrusted"}}},
            {"model_params":{"voice_settings":{"volume":50}}},
            {"model_params":"not-an-object"},
        ):
            with self.assertRaises(urllib.error.HTTPError) as failure:
                self.request("/api/check",payload)
            self.assertEqual(failure.exception.code,400)

    def test_native_parameters_words_and_original_download_are_retained(self):
        pcm = b"\x01\x00" * 240
        audio = server.model_inputs.AudioPCM(pcm,[{"text":"Hi","startSeconds":0,"endSeconds":.01}],
                                             b"original-encoded-mp3","mp3")
        payload = {"provider":"doubao","text":"Hi","model_params":{"enable_subtitle":True}}
        with patch.object(server.bridge, "synthesize_chunk", return_value=audio):
            with self.request("/api/preview",payload) as response:
                result = json.load(response)
        with self.request("/api/samples") as response:
            record = json.load(response)["samples"][0]
        self.assertEqual(record["model_params"],payload["model_params"])
        self.assertEqual(record["words"],audio.words)
        self.assertTrue(record["modelRequest"]["body"]["enable_subtitle"])
        fingerprint = Path(result["audio"]).parent.name
        with self.request(f"/audio/{fingerprint}/provider-audio.mp3") as response:
            self.assertEqual(response.headers["Content-Type"],"audio/mpeg")
            self.assertEqual(response.read(),audio.original)
        with self.assertRaises(urllib.error.HTTPError) as failure:
            self.request(f"/audio/{fingerprint}/provider-audio.wav")
        self.assertEqual(failure.exception.code,404)

    def test_arbitrary_paths_configuration_mutations_and_remote_fetch_are_rejected(self):
        with patch.object(server.bridge, "synthesize_chunk") as synthesis:
            for payload in [{"text": "hi", "library": "C:/other"}, {"text": "hi", "key": "secret"},
                            {"provider": "unknown", "text": "hi"}, {"text": "hi", "text_file": "C:/secret"}]:
                with self.assertRaises(urllib.error.HTTPError):
                    self.request("/api/preview", payload)
            synthesis.assert_not_called()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/audio/../../config.json")
        self.assertEqual(error.exception.code, 404)

    def test_concurrent_generation_returns_conflict_and_does_not_charge_twice(self):
        started, finish = threading.Event(), threading.Event()

        def slow(*_):
            started.set()
            self.assertTrue(finish.wait(3))
            return b"\x00\x00" * 240

        def request_first():
            with self.request("/api/preview", {"text": "concurrent"}) as response:
                return json.load(response)

        with patch.object(server.bridge, "synthesize_chunk", side_effect=slow) as synthesis:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(request_first)
                self.assertTrue(started.wait(3))
                try:
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        self.request("/api/preview", {"text": "concurrent"})
                    self.assertEqual(error.exception.code, 409)
                finally:
                    finish.set()
                self.assertFalse(future.result()["cached"])
            self.assertEqual(synthesis.call_count, 1)

    def test_failed_provider_call_is_not_retried_and_does_not_leak_exception(self):
        with patch.object(server.bridge, "synthesize_chunk", side_effect=ValueError("secret-key")) as synthesis:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request("/api/preview", {"text": "fail"})
            self.assertNotIn("secret-key", error.exception.read().decode())
            self.assertEqual(synthesis.call_count, 1)
        self.assertFalse(list((self.root / "samples").glob("*/sample.json")))

    def saved_records(self):
        with self.request("/api/samples") as response:
            return json.load(response)["samples"]

    def seed_records(self):
        with patch.object(server.bridge, "synthesize_chunk", return_value=b"\x01\x00" * 240):
            for provider, text in [("doubao", "first"), ("doubao", "second"),
                                   ("bailian", "other platform"), ("doubao", "third")]:
                with self.request("/api/preview", {"provider": provider, "text": text}) as response:
                    json.load(response)
        return self.saved_records()

    def test_record_moves_persist_and_leave_other_platform_order_unchanged(self):
        initial = self.seed_records()
        doubao = [r["fingerprint"] for r in initial if r["provider"] == "doubao"]
        bailian = [r["fingerprint"] for r in initial if r["provider"] == "bailian"]
        with patch.object(server.bridge, "synthesize_chunk", side_effect=AssertionError("No paid calls")):
            with self.request("/api/samples/move", {"fingerprint": doubao[0], "direction": "down"}) as response:
                self.assertEqual(json.load(response)["networkRequestsMade"], 0)
            updated = self.saved_records()
            self.assertEqual([r["fingerprint"] for r in updated if r["provider"] == "doubao"],
                             [doubao[1], doubao[0], doubao[2]])
            self.assertEqual([r["fingerprint"] for r in updated if r["provider"] == "bailian"], bailian)
            # Read the saved state independently of the current server instance.
            reopened = server.ordered_records(self.app.library_root, server.bridge, server.library)
            self.assertEqual([r["fingerprint"] for r in reopened], [r["fingerprint"] for r in updated])
            with self.request("/api/samples/move", {"fingerprint": doubao[1], "direction": "up"}) as response:
                unchanged = json.load(response)["samples"]
            self.assertEqual([r["fingerprint"] for r in unchanged], [r["fingerprint"] for r in updated])

    def test_removal_archives_exact_audio_and_hides_record_without_affecting_others(self):
        initial = self.seed_records()
        fingerprint = initial[0]["fingerprint"]
        folder = self.app.library_root / fingerprint
        original = (folder / "audio.wav").read_bytes()
        with patch.object(server.bridge, "synthesize_chunk", side_effect=AssertionError("No paid calls")):
            with self.request("/api/samples/delete", {"fingerprint": fingerprint}) as response:
                remaining = json.load(response)["samples"]
            self.assertEqual(len(remaining), len(initial) - 1)
            self.assertNotIn(fingerprint, [r["fingerprint"] for r in self.saved_records()])
            self.assertFalse(folder.exists())
            archived = list((self.app.library_root / ".trash").glob(fingerprint + "-*"))
            self.assertEqual(len(archived), 1)
            self.assertEqual((archived[0] / "audio.wav").read_bytes(), original)
            self.assertTrue((archived[0] / "sample.json").is_file())
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request(f"/audio/{fingerprint}/audio.wav")
            self.assertEqual(error.exception.code, 404)
            with self.assertRaises(urllib.error.HTTPError):
                self.request("/api/samples/delete", {"fingerprint": fingerprint})

    def test_invalid_record_actions_and_generation_conflicts_leave_samples_untouched(self):
        initial = self.seed_records()
        fingerprint = initial[0]["fingerprint"]
        for path, payload in [
            ("/api/samples/delete", {"fingerprint": "../config"}),
            ("/api/samples/delete", {"fingerprint": fingerprint, "path": "C:/outside"}),
            ("/api/samples/move", {"fingerprint": fingerprint, "direction": "sideways"}),
            ("/api/samples/move", {"fingerprint": "a" * 64, "direction": "up"}),
        ]:
            with self.assertRaises(urllib.error.HTTPError):
                self.request(path, payload)
        self.app.generation_lock.acquire()
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request("/api/samples/delete", {"fingerprint": fingerprint})
            self.assertEqual(error.exception.code, 409)
        finally:
            self.app.generation_lock.release()
        self.assertEqual([r["fingerprint"] for r in self.saved_records()],
                         [r["fingerprint"] for r in initial])


if __name__ == "__main__":
    unittest.main()
