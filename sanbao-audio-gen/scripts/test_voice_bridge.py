"""Offline contract, credential, resume and audio-processing checks."""

import base64
import io
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import voice_bridge as bridge


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="voice-bridge-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.environment = patch.dict(os.environ, {
            "VOICE_BRIDGE_CONFIG": str(self.root / "config.json"),
            "DOUBAO_TTS_API_KEY": "offline-test-key",
            "DASHSCOPE_API_KEY": "offline-test-key",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        # Unexpected network access in any test must fail before leaving the machine.
        self.network = patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)
        bridge.atomic_json(bridge.config_path(), {"bailian": {"workspace": "offline-workspace"}})

    def args(self, scenes=None, provider="doubao", **overrides):
        source = self.root / "input.json"
        source.write_text(json.dumps(scenes or [
            {"id": "intro", "text": "Hello.", "pause_after": 0.25},
            {"id": "body", "text": "World."},
        ]), encoding="utf-8")
        args = bridge.parser().parse_args([
            "synthesize", "--provider", provider, "--segments-file", str(source),
            "--output", str(self.root / "output"),
        ])
        for key, value in overrides.items():
            setattr(args, key, value)
        return args

    def test_split_preserves_unicode_and_whitespace(self):
        text = ("\u4f60\u597d\uff0c\u4e16\u754c\u3002 \n" * 200) + "tail"
        chunks = bridge.split_text(text)
        self.assertEqual("".join(chunks), text)
        self.assertTrue(all(0 < len(chunk) <= 400 for chunk in chunks))

    def test_doubao_modern_contract(self):
        args = self.args([{"text": "Hello", "speed": 1.2, "emotion": "warm"}])
        settings = bridge.settings_for("doubao")
        scene = bridge.scenes_for(args, settings)[0]
        url, headers, payload = bridge.make_request("doubao", settings, scene, scene["text"])
        self.assertEqual(
            url, "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/"
            "multi_female_tuanzi_v3_uranus_bigtts/streaming",
        )
        self.assertIn("X-Request-Id", headers)
        self.assertEqual(payload["model_id"], "doubao-seed-tts-3.0")
        self.assertEqual(payload["voice_settings"]["speed"], 1.2)
        self.assertEqual(payload["voice_settings"]["instructions"], ["warm"])
        self.assertEqual(payload["output_format"], {"format": "pcm", "sample_rate": 24000})

    def test_doubao_3_uses_api_key_header(self):
        args = self.args([{"text": "Hello"}])
        settings = bridge.settings_for("doubao")
        scene = bridge.scenes_for(args, settings)[0]
        pcm = b"\x01\x00" * 10
        with patch.object(bridge, "open_url", return_value=self.events(
            {"event": "audio", "audio": base64.b64encode(pcm).decode()},
            {"event": "final", "is_final": True, "reason": "TTS_STREAM_FINAL_REASON_CLOSED"},
        )) as transport:
            self.assertEqual(bridge.synthesize_chunk("doubao", settings, scene, "Hello", "test-key"), pcm)
        headers = {name.lower(): value for name, value in transport.call_args.args[0].header_items()}
        self.assertEqual(headers.get("x-api-key"), "test-key")
        self.assertNotIn("authorization", headers)

    def test_doubao_2_http_contract_and_auth(self):
        args = self.args([{"text": "Hello", "speed": 1.2, "emotion": "warm"}])
        settings = bridge.select_model("doubao", bridge.settings_for("doubao"), "2.0")
        bridge.validate_settings("doubao", settings)
        scene = bridge.scenes_for(args, settings)[0]
        url, headers, payload = bridge.make_request("doubao", settings, scene, "Hello")
        self.assertEqual(url, "https://openspeech.bytedance.com/api/v3/tts/unidirectional")
        self.assertIn("X-Api-Request-Id", headers)
        self.assertEqual(headers["X-Api-Resource-Id"], "seed-tts-2.0")
        self.assertNotIn("X-Request-Id", headers)
        self.assertEqual(payload["req_params"]["speaker"], "zh_female_vv_uranus_bigtts")
        self.assertNotIn("model", payload["req_params"])
        self.assertEqual(payload["req_params"]["audio_params"]["speech_rate"], 20)
        self.assertEqual(
            json.loads(payload["req_params"]["additions"])["context_texts"], ["warm"],
        )
        pcm = b"\x01\x00" * 10
        with patch.object(bridge, "open_url", return_value=self.events(
            {"code": 0, "data": base64.b64encode(pcm).decode()},
            {"code": 20000000},
        )) as transport:
            self.assertEqual(bridge.synthesize_chunk("doubao", settings, scene, "Hello", "test-key"), pcm)
        post_headers = {
            name.lower(): value for name, value in transport.call_args.args[0].header_items()
        }
        self.assertEqual(post_headers.get("x-api-key"), "test-key")
        self.assertNotIn("authorization", post_headers)

    def test_doubao_2_completion_and_errors(self):
        pcm = b"\x01\x00" * 10
        audio = {"code": 0, "data": base64.b64encode(pcm).decode()}
        self.assertEqual(bridge.parse_doubao_2(self.events(audio, {"code": 20000000})), pcm)
        for events in (
            (audio,),
            (audio, {"code": 45000000}),
            ({"code": 0, "data": ""},),
            ({"code": 0, "data": base64.b64encode(b"\x01").decode()},),
        ):
            with self.assertRaises(bridge.BridgeError):
                bridge.parse_doubao_2(self.events(*events))

    def test_doubao_model_selection_preserves_credential_and_saved_default(self):
        bridge.atomic_json(bridge.config_path(), {"doubao": {
            "key_dpapi": "synthetic-encrypted-value",
        }})
        config_args = bridge.parser().parse_args(["configure", "doubao", "--model", "2.0"])
        bridge.configure(config_args)
        saved = bridge.settings_for("doubao")
        self.assertEqual(saved["model"], "seed-tts-2.0")
        self.assertEqual(saved["voice"], "zh_female_vv_uranus_bigtts")
        self.assertEqual(saved["key_dpapi"], "synthetic-encrypted-value")
        args = self.args(dry_run=True)
        args.model = "3.0"
        plan = bridge.synthesize(args)
        self.assertEqual(plan["model"], "doubao-seed-tts-3.0")
        self.assertEqual(plan["segments"][0]["voice"], "multi_female_tuanzi_v3_uranus_bigtts")
        self.assertEqual(bridge.settings_for("doubao")["model"], "seed-tts-2.0")

    def test_model_switch_does_not_reuse_other_model_audio(self):
        args = self.args()
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400):
            bridge.synthesize(args)
        args.model, args.resume = "2.0", True
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400) as synthesis:
            result = bridge.synthesize(args)
        self.assertEqual(synthesis.call_count, 2)
        self.assertEqual(bridge.read_json(result["manifest"])["model"], "seed-tts-2.0")

    def test_new_bailian_contract(self):
        args = self.args([{"text": "Hello", "speed": 0.8, "emotion": "warm"}], provider="bailian")
        settings = {
            **bridge.DEFAULTS["bailian"], "model": "qwen-audio-3.1-tts-flash",
            "workspace": "workspace123", "voice": "longanhuan_v3.1",
        }
        scene = bridge.scenes_for(args, settings)[0]
        url, _, payload = bridge.make_request("bailian", settings, scene, "Hello")
        self.assertEqual(
            url, "https://workspace123.cn-beijing.maas.aliyuncs.com/"
            "api/v1/services/audio/tts/SpeechSynthesizer",
        )
        self.assertEqual(payload["input"]["rate"], 0.8)
        self.assertEqual(payload["input"]["instruction"], "warm")
        self.assertEqual(payload["input"]["voice"], "longanhuan_v3.1")
        settings["region"] = "international"
        url, _, _ = bridge.make_request("bailian", settings, scene, "Hello")
        self.assertIn(".ap-southeast-1.maas.aliyuncs.com/", url)

    def test_qwen3_contract_and_unsupported_expression(self):
        args = self.args([{"text": "Hello", "emotion": "warm"}], provider="bailian")
        settings = {**bridge.settings_for("bailian"), "model": "qwen3-tts-flash", "voice": "Cherry"}
        with self.assertRaises(bridge.BridgeError):
            bridge.scenes_for(args, settings)
        args = self.args([{"text": "Hello"}], provider="bailian")
        scene = bridge.scenes_for(args, settings)[0]
        _, _, body = bridge.make_request("bailian", settings, scene, "Hello")
        self.assertNotIn("instructions", body["input"])
        self.assertNotIn("rate", body["input"])
        settings["model"] = "qwen3-tts-instruct-flash"
        with self.assertRaises(bridge.BridgeError):
            bridge.validate_settings("bailian", settings)

    def events(self, *events):
        return io.BytesIO(b"\n".join(json.dumps(event).encode() for event in events))

    def test_doubao_event_completion(self):
        pcm = b"\x01\x00" * 10
        result = bridge.parse_doubao(self.events(
            {"event": "ready"},
            {"event": "audio", "audio": base64.b64encode(pcm).decode()},
            {"event": "final", "is_final": True, "reason": "TTS_STREAM_FINAL_REASON_CLOSED"},
        ))
        self.assertEqual(result, pcm)
        for ending in (
            {"event": "error", "error": {"code": "limit"}},
            {"event": "final", "is_final": True, "reason": "unknown"},
        ):
            with self.assertRaises(bridge.BridgeError):
                bridge.parse_doubao(self.events(
                    {"event": "audio", "audio": base64.b64encode(pcm).decode()}, ending,
                ))
        with self.assertRaises(bridge.BridgeError):
            bridge.parse_doubao(self.events({"event": "ready"}))

    def test_bailian_download_has_no_authorization(self):
        args = self.args([{"text": "Hello"}], provider="bailian")
        settings = bridge.settings_for("bailian")
        scene = bridge.scenes_for(args, settings)[0]
        pcm = b"\x01\x00" * bridge.RATE
        response = {"output": {"audio": {"url": "http://example.oss-cn-beijing.aliyuncs.com/a.wav?Signature=test"}}}
        with patch.object(bridge, "open_url", side_effect=[
            io.BytesIO(json.dumps(response).encode()), io.BytesIO(bridge.wav_bytes(pcm)),
        ]) as transport:
            self.assertEqual(bridge.synthesize_chunk("bailian", settings, scene, "Hello", "test-key"), pcm)
        post, download = (call.args[0] for call in transport.call_args_list)
        self.assertEqual(post.get_header("Authorization"), "Bearer test-key")
        self.assertIsNone(download.get_header("Authorization"))
        self.assertTrue(download.full_url.startswith("https://"))

    def test_manifest_audio_and_resume(self):
        args = self.args()
        one_second = b"\x01\x00" * bridge.RATE
        with patch.object(bridge, "synthesize_chunk", return_value=one_second) as synthesis:
            result = bridge.synthesize(args)
            self.assertEqual(synthesis.call_count, 2)
        manifest = bridge.read_json(result["manifest"])
        self.assertEqual(manifest["durationSeconds"], 2.25)
        self.assertEqual(manifest["durationInFrames"], 68)
        self.assertEqual(manifest["segments"][1]["startSeconds"], 1.25)
        self.assertEqual(len(bridge.read_pcm(result["audio"])) // 2, 54000)
        self.assertFalse(manifest["wordAlignment"])
        args.resume = True
        with patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No regeneration")), \
                patch.object(bridge, "get_key", side_effect=AssertionError("No key needed")):
            bridge.synthesize(args)
        # Changed content is regenerated while matching scenes remain reusable.
        scenes = bridge.read_json(args.segments_file)
        scenes[1]["text"] = "Changed."
        Path(args.segments_file).write_text(json.dumps(scenes), encoding="utf-8")
        with patch.object(bridge, "synthesize_chunk", return_value=one_second) as synthesis:
            bridge.synthesize(args)
            self.assertEqual(synthesis.call_count, 1)
        artifacts = "".join(path.read_text(encoding="utf-8") for path in Path(args.output).rglob("*")
                            if path.suffix in (".json", ".tsx", ".html"))
        self.assertNotIn("offline-test-key", artifacts)

    def test_resume_after_first_request_failure(self):
        args = self.args()
        with patch.object(bridge, "synthesize_chunk", side_effect=bridge.BridgeError("mock failure")) as synthesis:
            with self.assertRaises(bridge.BridgeError):
                bridge.synthesize(args)
            self.assertEqual(synthesis.call_count, 1)
        args.resume = True
        with patch.object(bridge, "synthesize_chunk", return_value=b"\x01\x00" * 2400):
            result = bridge.synthesize(args)
        self.assertGreater(result["durationSeconds"], 0)

    def test_invalid_parameters_and_traversal_stop_before_network(self):
        for item in (
            {"text": "Hello", "id": "../escape"},
            {"text": "Hello", "id": "CON"},
            {"text": "Hello", "speed": float("nan")},
            {"text": "Hello", "speed": 2.1},
            {"text": "Hello", "pause_after": -1},
            {"text": "Hello", "unsupported": True},
        ):
            with self.assertRaises(bridge.BridgeError):
                bridge.synthesize(self.args([item], dry_run=True))
        for prefix in ("../escape", "assets/../escape", 'a" bad', "https://example.com"):
            with self.assertRaises(bridge.BridgeError):
                bridge.public_prefix(prefix)
        with self.assertRaises(bridge.BridgeError):
            bridge.synthesize(self.args([
                {"id": "Intro", "text": "Hello"},
                {"id": "intro", "text": "Again"},
            ], dry_run=True))

    def test_empty_nonobject_segment_model_parameters_are_rejected(self):
        for value in (None, [], False, 0, ""):
            with self.subTest(value=value), self.assertRaises(bridge.BridgeError):
                bridge.synthesize(self.args([{"text": "Hello", "model_params": value}], dry_run=True))

    def test_dry_run_is_offline_and_does_not_create_output(self):
        args = self.args(provider="bailian", speed=1.2, dry_run=True)
        plan = bridge.synthesize(args)
        self.assertEqual(plan["networkRequestsMade"], 0)
        self.assertEqual(plan["requestCount"], 2)
        self.assertEqual(plan["speedMethod"], "provider")
        self.assertFalse(Path(args.output).exists())

    def test_missing_workspace_error_explains_configuration(self):
        bridge.config_path().unlink()
        with self.assertRaisesRegex(bridge.BridgeError, "configure bailian --workspace"):
            bridge.synthesize(self.args(provider="bailian", dry_run=True))

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_first_time_interactive_configuration(self):
        bridge.config_path().unlink()
        args = bridge.parser().parse_args(["configure", "bailian", "--save-key"])
        with patch("sys.stdin.isatty", return_value=True), \
                patch("builtins.input", return_value="first-workspace") as prompt, \
                patch("getpass.getpass", return_value="synthetic-interactive-key"):
            bridge.configure(args)
        self.assertEqual(prompt.call_count, 1)
        settings = bridge.settings_for("bailian")
        self.assertEqual(settings["workspace"], "first-workspace")
        self.assertNotIn("synthetic-interactive-key", bridge.config_path().read_text())
        self.assertEqual(
            bridge.dpapi(base64.b64decode(settings["key_dpapi"]), decrypt=True),
            b"synthetic-interactive-key",
        )

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_dpapi_roundtrip_and_no_plaintext_in_config(self):
        secret = b"synthetic-credential-for-offline-test"
        encrypted = bridge.dpapi(secret)
        self.assertNotIn(secret, encrypted)
        self.assertEqual(bridge.dpapi(encrypted, decrypt=True), secret)
        bridge.atomic_json(bridge.config_path(), {"doubao": {
            "key_dpapi": base64.b64encode(encrypted).decode(),
        }})
        with patch.dict(os.environ, {"DOUBAO_TTS_API_KEY": ""}):
            self.assertEqual(bridge.get_key(bridge.settings_for("doubao")), secret.decode())
        self.assertNotIn(secret.decode(), bridge.config_path().read_text())
        self.assertNotIn(secret.decode(), json.dumps(bridge.status()))

    @unittest.skipUnless(bridge.shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_real_ffmpeg_speed_changes_decoded_duration(self):
        pcm = b"".join(struct.pack("<h", round(8000 * math.sin(2 * math.pi * 440 * i / bridge.RATE)))
                       for i in range(bridge.RATE * 2))
        faster = bridge.normalize_wav(bridge.wav_bytes(pcm), 1.5)
        self.assertAlmostEqual(len(faster) / 2 / bridge.RATE, 2 / 1.5, delta=0.08)
        self.assertGreater(max(faster), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
