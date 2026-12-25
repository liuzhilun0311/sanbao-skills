"""Offline checks against the current models' documented request/response contracts."""

import base64
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import model_parameters as params
import voice_bridge as bridge
import voice_library as library


class ModelParameterTests(unittest.TestCase):
    def test_encoded_doubao_audio_does_not_require_pcm_sample_boundaries(self):
        events = [
            json.dumps({"event": "audio", "audio": base64.b64encode(b"mp3").decode()}).encode(),
            json.dumps({"event": "final", "is_final": True,
                        "reason": "TTS_STREAM_FINAL_REASON_CLOSED"}).encode(),
        ]
        self.assertEqual(bridge.parse_doubao(events, pcm_format=False), b"mp3")
        with self.assertRaises(bridge.BridgeError):
            bridge.parse_doubao(events)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="model-input-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {
            "VOICE_BRIDGE_CONFIG": str(self.root / "config.json"),
            "DOUBAO_TTS_API_KEY": "offline-key",
            "DASHSCOPE_API_KEY": "offline-key",
        })
        env.start()
        self.addCleanup(env.stop)
        bridge.atomic_json(bridge.config_path(), {"bailian": {"workspace": "offline-workspace"}})
        network = patch("urllib.request.urlopen", side_effect=AssertionError("No real network"))
        network.start()
        self.addCleanup(network.stop)

    def preview(self, provider="doubao", options=None, *extra):
        return bridge.parser().parse_args([
            "preview", "--provider", provider, "--library", str(self.root / "samples"),
            "--model-params", json.dumps(options or {}), *extra])

    def request(self, provider, options, text="Hello.", instructions=""):
        settings = bridge.settings_for(provider)
        scene = {"voice": settings["voice"], "text": text, "speed": 1.1, "emotion": "",
                 "instructions": instructions, "model_params": options}
        return bridge.make_request(provider, settings, scene, text)

    def test_doubao_all_supported_options_reach_official_body(self):
        options = {
            "language_code": "zh", "silence_duration": 800, "enable_subtitle": True,
            "voice_settings": {"volume": 1.2, "pitch": -2, "instructions": ["warm","natural"], "dialect_boost": True},
            "output_format": {"format": "mp3", "sample_rate": 48000, "bit_rate": 160000},
            "pronunciation_dictionary": {"tone":["北京/(bei3)(jing1)"]},
            "session_id": "example", "text_normalization": False, "enable_markdown_filter": False,
            "watermark": {"aigc_watermark": True, "aigc_metadata": {"enable": True, "produce_id": "example"}},
        }
        _, _, body = self.request("doubao", options)
        for key, value in options.items():
            if key == "voice_settings":
                self.assertEqual(body[key], {"speed": 1.1, **value})
            else:
                self.assertEqual(body[key], value)
        self.assertNotIn("pause_after", body)
        self.assertEqual(options["voice_settings"]["instructions"], ["warm","natural"])

    def test_bailian_parameters_use_input_and_streaming_header(self):
        options = {
            "volume": 70, "pitch": .8, "seed": 1234, "language_hints": ["zh-sh"],
            "word_timestamp_enabled": True, "enable_ssml": False,
            "format": "opus", "sample_rate": 48000, "bit_rate": 128,
            "hot_fix": {"pronunciation":[{"天气":"tian1 qi4"}], "replace":[{"今天":"金天"}]},
            "enable_markdown_filter": True, "enable_aigc_tag": True,
            "aigc_propagator": "example", "aigc_propagate_id": "id",
        }
        _, headers, body = self.request("bailian", options, instructions="warm")
        self.assertEqual(headers["X-DashScope-SSE"], "enable")
        self.assertEqual(body["input"], {"text":"Hello.", "voice":bridge.DEFAULTS["bailian"]["voice"],
                                        "rate":1.1, "instruction":"warm", **options})
        self.assertNotIn("silence_duration", body["input"])
        _, headers, body = self.request("bailian", {"stream":True})
        self.assertEqual(headers["X-DashScope-SSE"], "enable")
        self.assertNotIn("stream", body["input"])

    def test_platform_ranges_types_and_combinations_are_not_interchangeable(self):
        invalid = {
            "doubao": [
                {"volume":1}, {"voice_settings":{"volume":50}}, {"voice_settings":{"pitch":.5}},
                {"silence_duration":30001}, {"silence_duration":-1}, {"seed":1},
                {"enable_subtitle":"true"}, {"unknown":1},
                {"voice_settings":{"similarity_boost":True}},
                {"output_format":{"format":"pcm","bit_rate":64000}},
                {"output_format":{"format":"ogg_opus","sample_rate":24000}},
                {"output_format":{"format":"mp3","sample_rate":8000,"bit_rate":160000}},
                {"pronunciation_dictionary":{"tone":["bad"]}},
                {"watermark":{"unknown":True}},
            ],
            "bailian": [
                {"volume":101}, {"volume":.5}, {"pitch":-1}, {"seed":65536},
                {"seed":True}, {"pitch":float("nan")}, {"silence_duration":500},
                {"word_timestamp_enabled":1}, {"language_hints":"en"},
                {"language_hints":["en","zh"]}, {"hot_fix":{"bad":[]}},
                {"bit_rate":128}, {"format":"opus","sample_rate":44100},
                {"aigc_propagator":"a"}, {"enable_aigc_tag":True,"format":"pcm"},
            ],
        }
        for provider, variants in invalid.items():
            for options in variants:
                with self.subTest(provider=provider,options=options), \
                        patch.object(bridge,"get_key",side_effect=AssertionError("No credentials")), \
                        self.assertRaises(bridge.BridgeError):
                    library.preview(self.preview(provider, options, "--dry-run"), bridge)

    def test_ssml_has_platform_specific_request_mapping_and_stays_intact(self):
        text = '<speak>第一段。<break time="500ms"/>第二段。</speak>'
        for provider in ("doubao","bailian"):
            args = self.preview(provider, {}, "--input-mode","ssml","--text",text,"--dry-run")
            result = library.preview(args, bridge)
            body = result["modelRequest"]["body"]
            if provider == "doubao":
                self.assertEqual(body["ssml"], text)
                self.assertNotIn("text", body)
            else:
                self.assertEqual(body["input"]["text"], text)
                self.assertTrue(body["input"]["enable_ssml"])
            self.assertNotIn("pause_after", json.dumps(body))
        for text in ('<speak>broken', '<foo>Hello</foo>', '<!DOCTYPE x><speak>x</speak>'):
            with self.subTest(text=text), self.assertRaises(bridge.BridgeError):
                library.preview(self.preview("bailian", {}, "--input-mode","ssml","--text",text,"--dry-run"), bridge)

    def test_native_pause_changes_paid_cache_key_local_pause_reuses_voice(self):
        pcm = b"\x01\x00" * 2400
        with patch.object(bridge,"synthesize_chunk",return_value=pcm) as remote:
            first = library.preview(self.preview("doubao", {"silence_duration":500}), bridge)
            second = library.preview(self.preview("doubao", {"silence_duration":600}), bridge)
            changed_local = library.preview(self.preview("doubao", {"silence_duration":500}, "--pause-after",".5"), bridge)
        self.assertEqual(remote.call_count, 2)
        self.assertNotEqual(first["audio"],second["audio"])
        self.assertEqual(first["durationSeconds"], .1)  # The adapter must not simulate a native pause.
        self.assertEqual(changed_local["networkRequestsMade"], 0)
        self.assertEqual(changed_local["durationSeconds"], .6)
        record = bridge.read_json(first["metadata"])
        self.assertEqual(record["modelRequest"]["body"]["silence_duration"],500)

    def test_doubao_alignment_is_saved_and_original_audio_can_be_retained(self):
        pcm = b"\x01\x00" * 2400
        events = [
            {"event":"ready"},
            {"event":"audio","audio":base64.b64encode(pcm).decode()},
            {"event":"alignment","text":"你好","words":[{"word":"你好","startTime":0,"endTime":.1}]},
            {"event":"final","is_final":True,"reason":"TTS_STREAM_FINAL_REASON_CLOSED"},
        ]
        with patch.object(bridge,"open_url",return_value=io.BytesIO(
                b"\n".join(json.dumps(e).encode() for e in events))):
            result = library.preview(self.preview("doubao",{"enable_subtitle":True}),bridge)
        record = bridge.read_json(result["metadata"])
        self.assertEqual(record["words"],[{"text":"你好","startSeconds":0,"endSeconds":.1}])
        self.assertEqual(record["wordTimingSource"],"provider")
        original = Path(result["audio"]).parent / record["providerAudio"]["file"]
        self.assertEqual(original.read_bytes(),pcm)
        original.write_bytes(b"corrupt")
        with self.assertRaises(bridge.BridgeError):
            library.preview(self.preview("doubao",{"enable_subtitle":True},"--dry-run"),bridge)

    def test_bailian_sse_complete_audio_and_millisecond_word_times(self):
        pcm = b"\x01\x00" * 2400
        events = [
            {"output":{"type":"sentence-end","sentence":{"index":0,"words":[{"text":"Hi","begin_time":10,"end_time":100}]} }},
            {"output":{"finish_reason":"stop","audio":{"url":"https://example.oss/a.wav?Signature=private"}}},
        ]
        stream = b"\n\n".join(b"data: "+json.dumps(e).encode() for e in events)+b"\n\n"
        with patch.object(bridge,"open_url",side_effect=[io.BytesIO(stream),io.BytesIO(bridge.wav_bytes(pcm))]) as network:
            result = library.preview(self.preview("bailian",{"word_timestamp_enabled":True}),bridge)
        record = bridge.read_json(result["metadata"])
        self.assertEqual(record["words"],[{"text":"Hi","startSeconds":.01,"endSeconds":.1}])
        self.assertEqual(network.call_args_list[0].args[0].get_header("X-dashscope-sse"),"enable")
        self.assertIsNone(network.call_args_list[1].args[0].get_header("Authorization"))
        self.assertNotIn("Signature",json.dumps(record))
        with self.assertRaises(bridge.BridgeError):
            bridge.parse_bailian_stream(io.BytesIO(b'data: {"output":{"type":"sentence-begin"}}\n\n'))

    def test_synthesis_exports_real_words_offsets_request_and_resumes(self):
        source = self.root / "scenes.json"
        bridge.atomic_json(source, {"segments":[
            {"id":"one","text":"One","model_params":{"enable_subtitle":True},"pause_after":.5},
            {"id":"two","text":"Two","model_params":{"enable_subtitle":True}},
        ]})
        args = bridge.parser().parse_args(["synthesize","--provider","doubao","--segments-file",str(source),
                                          "--output",str(self.root/"output")])
        chunk = params.AudioPCM(b"\x01\x00"*bridge.RATE,
                                [{"text":"Word","startSeconds":0,"endSeconds":1}])
        with patch.object(bridge,"synthesize_chunk",return_value=chunk):
            result = bridge.synthesize(args)
        manifest = bridge.read_json(result["manifest"])
        self.assertTrue(manifest["wordAlignment"])
        self.assertEqual(manifest["words"][1]["startSeconds"],1.5)
        self.assertTrue(manifest["segments"][0]["modelRequests"][0]["body"]["enable_subtitle"])
        args.resume = True
        with patch.object(bridge,"synthesize_chunk",side_effect=AssertionError("Must resume")):
            resumed = bridge.read_json(bridge.synthesize(args)["manifest"])
        self.assertEqual(resumed["words"],manifest["words"])

    def test_resume_rejects_missing_changed_or_escaped_original_audio_without_paid_calls(self):
        source = self.root / "text.txt"
        source.write_text("Hello.", encoding="utf-8")
        args = bridge.parser().parse_args([
            "synthesize", "--provider", "doubao", "--text-file", str(source),
            "--model-params", '{"enable_subtitle":true}', "--output", str(self.root / "output"),
        ])
        chunk = params.AudioPCM(b"\x01\x00" * 240, original=b"original", extension="pcm")
        with patch.object(bridge, "synthesize_chunk", return_value=chunk):
            result = bridge.synthesize(args)
        output = Path(args.output)
        original = output / bridge.read_json(result["manifest"])["segments"][0]["providerAudio"][0]
        args.resume = True
        for data in (None, b"changed"):
            with self.subTest(data=data):
                if data is None:
                    original.unlink()
                else:
                    original.write_bytes(data)
                with patch.object(bridge, "get_key", side_effect=AssertionError("No credentials")), \
                        patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No paid calls")), \
                        self.assertRaisesRegex(bridge.BridgeError, "Original provider audio"):
                    bridge.synthesize(args)
        original.write_bytes(b"original")
        checkpoint_path = output / "checkpoint.json"
        checkpoint = bridge.read_json(checkpoint_path)
        checkpoint["clips"]["narration"]["providerAudio"] = ["../outside.pcm"]
        bridge.atomic_json(checkpoint_path, checkpoint)
        with patch.object(bridge, "synthesize_chunk", side_effect=AssertionError("No paid calls")), \
                self.assertRaisesRegex(bridge.BridgeError, "Original provider audio"):
            bridge.synthesize(args)

    def test_cli_file_options_and_long_ssml_are_not_split_inside_tags(self):
        text = "<speak>" + "Text. "*100 + "</speak>"
        source, options = self.root/"ssml.txt", self.root/"options.json"
        source.write_text(text,encoding="utf-8")
        bridge.atomic_json(options,{"silence_duration":300})
        args = bridge.parser().parse_args(["synthesize","--provider","doubao","--text-file",str(source),
            "--input-mode","ssml","--model-params-file",str(options),
            "--output",str(self.root/"output"),"--dry-run"])
        plan = bridge.synthesize(args)
        self.assertEqual(plan["requestCount"],1)
        self.assertEqual(plan["modelRequests"][0]["body"]["ssml"],text)
        self.assertEqual(plan["modelRequests"][0]["body"]["silence_duration"],300)

    def test_output_decoding_preflight_and_missing_subtitles_do_not_invent_data(self):
        args = self.preview("doubao",{"output_format":{"format":"mp3"}})
        with patch.object(bridge.shutil,"which",return_value=None), \
                patch.object(bridge,"get_key",side_effect=AssertionError("No credentials")), \
                self.assertRaisesRegex(bridge.BridgeError,"FFmpeg"):
            library.preview(args,bridge)
        with patch.object(bridge,"synthesize_chunk",return_value=b"\x01\x00"*240):
            result = library.preview(self.preview("doubao",{"enable_subtitle":True}),bridge)
        self.assertEqual(bridge.read_json(result["metadata"])["words"],[])
        self.assertIsNone(bridge.read_json(result["metadata"])["wordTimingSource"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
