"""Two-provider TTS bridge. Standard library only; FFmpeg handles Qwen3 speed."""

import argparse
import base64
import ctypes
import getpass
import hashlib
import html
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
import model_parameters as model_inputs
from storage_paths import config_root


VERSION = 1
RATE = 24000
DOUBAO_VOICES = {
    "doubao-seed-tts-3.0": "multi_female_tuanzi_v3_uranus_bigtts",
    "seed-tts-2.0": "zh_female_vv_uranus_bigtts",
}
DEFAULTS = {
    "doubao": {
        "key_env": "DOUBAO_TTS_API_KEY",
        "voice": "multi_female_tuanzi_v3_uranus_bigtts",
        "model": "doubao-seed-tts-3.0",
    },
    "bailian": {
        "key_env": "DASHSCOPE_API_KEY",
        "voice": "longanhuan_v3.1",
        "model": "qwen-audio-3.1-tts-flash",
        "region": "china",
    },
}


class BridgeError(Exception):
    pass


def provider_name(value):
    aliases = {
        "doubao": "doubao", "\u8c46\u5305": "doubao",
        "bailian": "bailian", "aliyun": "bailian",
        "\u767e\u70bc": "bailian", "\u963f\u91cc": "bailian",
    }
    try:
        return aliases[value.lower()]
    except KeyError:
        raise argparse.ArgumentTypeError("Choose doubao or bailian.") from None


def config_path():
    override = os.environ.get("VOICE_BRIDGE_CONFIG")
    if override:
        return Path(override).expanduser().resolve()
    return config_root() / "config.json"


def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    ) as handle:
        temporary = Path(handle.name)
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    try:
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_config():
    path = config_path()
    return read_json(path) if path.exists() else {}


def dpapi(data, decrypt=False):
    if os.name != "nt":
        raise BridgeError("Saved keys require Windows DPAPI; use an environment variable.")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        ok = crypt.CryptUnprotectData(
            ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
        )
    else:
        ok = crypt.CryptProtectData(
            ctypes.byref(source), "voice-bridge", None, None, None, 1,
            ctypes.byref(result),
        )
    if not ok:
        raise BridgeError("Windows could not access the encrypted credential.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def get_key(settings):
    key = os.environ.get(settings["key_env"], "").strip()
    if key:
        return key
    encrypted = settings.get("key_dpapi")
    if encrypted:
        return dpapi(base64.b64decode(encrypted), decrypt=True).decode("utf-8")
    raise BridgeError(
        f"Missing credential. Set {settings['key_env']} or run interactive "
        "'configure <provider> --save-key'."
    )


def settings_for(provider):
    return {**DEFAULTS[provider], **load_config().get(provider, {})}


def select_model(provider, settings, model):
    if provider == "doubao":
        model = {
            "3.0": "doubao-seed-tts-3.0", "seed-tts-3.0": "doubao-seed-tts-3.0",
            "2.0": "seed-tts-2.0", "doubao-seed-tts-2.0": "seed-tts-2.0",
        }.get(model, model)
    selected = {**settings, "model": model}
    if provider == "doubao" and model != settings["model"] and model in DOUBAO_VOICES:
        selected["voice"] = DOUBAO_VOICES[model]
    return selected


def configure(args):
    config = load_config()
    settings = settings_for(args.provider)
    if args.model:
        settings = select_model(args.provider, settings, args.model)
    for name in ("voice", "region", "workspace", "key_env"):
        value = getattr(args, name, None)
        if value is not None:
            settings[name] = value
    if args.forget_key:
        settings.pop("key_dpapi", None)
    if args.save_key:
        if os.name != "nt":
            raise BridgeError("Use the configured environment variable on non-Windows systems.")
        if not sys.stdin.isatty():
            raise BridgeError("--save-key needs an interactive terminal with hidden input.")
        if (args.provider == "bailian" and settings["model"].startswith("qwen-audio-")
                and not settings.get("workspace")):
            settings["workspace"] = input("Bailian workspace ID (not a secret): ").strip()
        validate_settings(args.provider, settings)
        key = getpass.getpass("API key (hidden): ").strip()
        if not key:
            raise BridgeError("An empty key was not saved.")
        settings["key_dpapi"] = base64.b64encode(dpapi(key.encode())).decode("ascii")
    validate_settings(args.provider, settings)
    config[args.provider] = settings
    atomic_json(config_path(), config)
    return {"provider": args.provider, "config": str(config_path()), "saved": True}


def status():
    result = {"config": str(config_path()), "providers": {}}
    for provider in DEFAULTS:
        settings = settings_for(provider)
        result["providers"][provider] = {
            name: settings[name] for name in ("model", "voice", "region", "key_env")
            if name in settings
        }
        result["providers"][provider]["credentialAvailable"] = bool(
            os.environ.get(settings["key_env"]) or settings.get("key_dpapi")
        )
        if provider == "doubao":
            result["providers"][provider]["supportedModels"] = list(DOUBAO_VOICES)
    return result


def validate_settings(provider, settings):
    if provider == "doubao":
        if settings["model"] not in DOUBAO_VOICES:
            raise BridgeError("Choose Doubao model 2.0 or 3.0 with --model.")
    else:
        if settings["region"] not in ("china", "international"):
            raise BridgeError("Region must be china or international.")
        model = settings["model"]
        if not model.startswith(("qwen3-tts-flash", "qwen-audio-")):
            raise BridgeError(
                "Use a supported qwen-audio-* or qwen3-tts-flash model; "
                "deprecated Qwen3 instruct models are not supported."
            )
        if model.startswith("qwen-audio-") and not settings.get("workspace"):
            raise BridgeError(
                "Qwen-Audio-TTS requires a workspace ID. First run "
                "'configure bailian --workspace <id>'; --workspace belongs to configure."
            )
        if (model.startswith("qwen-audio-")
                and not re.fullmatch(r"[A-Za-z0-9-]+", settings["workspace"])):
            raise BridgeError("Workspace ID must be a valid host label from the Bailian console.")


def finite_number(value, name, low, high):
    if isinstance(value, bool):
        raise BridgeError(f"{name} must be numeric.")
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise BridgeError(f"{name} must be numeric.") from None
    if not math.isfinite(number) or not low <= number <= high:
        raise BridgeError(f"{name} must be between {low} and {high}.")
    return number


def split_text(text, limit=400):
    """Preserve every character, preferring punctuation for bounded requests."""
    parts = []
    while len(text) > limit:
        boundary = max(
            (i + 1 for i, char in enumerate(text[:limit])
             if char in ".!?;\n\u3002\uff01\uff1f\uff1b"), default=0
        )
        cut = boundary if boundary >= limit // 3 else limit
        parts.append(text[:cut])
        text = text[cut:]
    if text:
        parts.append(text)
    return parts


def scenes_for(args, settings):
    if args.segments_file:
        raw = read_json(args.segments_file)
        raw = raw.get("segments") if isinstance(raw, dict) else raw
    else:
        raw = [{"id": "narration", "text": Path(args.text_file).read_text(encoding="utf-8-sig")}]
    if not isinstance(raw, list) or not raw:
        raise BridgeError("segments must be a nonempty list.")
    scenes, identifiers = [], set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise BridgeError("Each segment must be an object.")
        unknown = set(item) - {
            "id", "text", "voice", "speed", "emotion", "instructions", "pause_after", "model_params", "input_mode",
        }
        if unknown:
            raise BridgeError(f"Unknown segment fields: {', '.join(sorted(unknown))}")
        identifier = item.get("id", f"scene-{index + 1:03d}")
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", identifier):
            raise BridgeError("Segment IDs must be 1-80 ASCII letters, digits, underscores or hyphens.")
        portable_id = identifier.casefold()
        if portable_id in {"con", "prn", "aux", "nul"} or re.fullmatch(r"(com|lpt)[1-9]", portable_id):
            raise BridgeError("Segment ID is a reserved Windows filename.")
        if portable_id in identifiers:
            raise BridgeError(f"Duplicate segment ID: {identifier}")
        identifiers.add(portable_id)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            raise BridgeError(f"Segment {identifier} needs nonempty text.")
        scene = {
            "id": identifier, "text": text,
            "voice": item.get("voice", args.voice or settings["voice"]),
            "speed": finite_number(item.get("speed", args.speed), "speed", 0.5, 2.0),
            "emotion": item.get("emotion", args.emotion) or "",
            "instructions": item.get("instructions", args.instructions) or "",
            "pause_after": finite_number(item.get("pause_after", 0), "pause_after", 0, 60),
        }
        for field in ("voice", "emotion", "instructions"):
            if not isinstance(scene[field], str):
                raise BridgeError(f"{field} must be a string.")
        if not scene["voice"].strip():
            raise BridgeError("Voice must not be empty.")
        options = item.get("model_params", model_inputs.load_options(args, sys.modules[__name__]))
        if not isinstance(options, dict):
            raise BridgeError("model_params must be an object.")
        if options:
            scene["model_params"] = options
        mode = item.get("input_mode", args.input_mode)
        if mode != "text":
            scene["input_mode"] = mode
        model_inputs.validate_scene(args.provider, settings, scene, sys.modules[__name__])
        if (args.provider == "bailian" and settings["model"].startswith("qwen3-")
                and (scene["emotion"] or scene["instructions"])):
            raise BridgeError("Use Qwen-Audio-TTS for expression instructions; current Qwen3 Flash does not support them.")
        scenes.append(scene)
    return scenes


def expression(scene):
    return "\n".join(value for value in (scene["emotion"], scene["instructions"]) if value)


def make_request(provider, settings, scene, text):
    options = model_inputs.validate(provider, settings["model"], scene.get("model_params", {}), sys.modules[__name__])
    if provider == "doubao":
        if settings["model"] == "seed-tts-2.0":
            params = {
                "text": text, "speaker": scene["voice"],
                "audio_params": {
                    "format": "pcm", "sample_rate": RATE,
                    "speech_rate": round((scene["speed"] - 1) * 100),
                },
            }
            if expression(scene):
                params["additions"] = json.dumps(
                    {"context_texts": [expression(scene)]}, ensure_ascii=False,
                )
            return (
                "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
                {"X-Api-Request-Id": str(uuid.uuid4()), "X-Api-Resource-Id": "seed-tts-2.0"},
                {"req_params": params},
            )
        voice = urllib.parse.quote(scene["voice"], safe="")
        voice_settings = {"speed": scene["speed"]}
        if expression(scene):
            voice_settings["instructions"] = [expression(scene)]
        voice_settings.update(options.pop("voice_settings", {}))
        output = {"format": "pcm", "sample_rate": RATE}
        output.update(options.pop("output_format", {}))
        if output["format"] == "ogg_opus" and model_inputs.get_path(scene.get("model_params", {}), "output_format.sample_rate") is None:
            output["sample_rate"] = 48000
        body = (
            {"text": text, "model_id": settings["model"], "voice_settings": voice_settings,
             "output_format": output, **options}
        )
        if scene.get("input_mode") == "ssml":
            body["ssml"] = body.pop("text")
        if scene.get("inline_tags") and "enable_markdown_filter" not in options:
            body["enable_markdown_filter"] = True
        return (
            f"https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice}/streaming",
            {"X-Request-Id": str(uuid.uuid4())},
            body,
        )
    host = ("dashscope.aliyuncs.com" if settings["region"] == "china"
            else "dashscope-intl.aliyuncs.com")
    if settings["model"].startswith("qwen-audio-"):
        region = "cn-beijing" if settings["region"] == "china" else "ap-southeast-1"
        host = f'{settings["workspace"]}.{region}.maas.aliyuncs.com'
        input_data = {
            "text": text, "voice": scene["voice"], "format": "wav",
            "sample_rate": RATE, "rate": scene["speed"],
        }
        if expression(scene):
            input_data["instruction"] = expression(scene)
        streaming = options.pop("stream", False) or options.get("word_timestamp_enabled", False)
        input_data.update(options)
        if scene.get("input_mode") == "ssml":
            input_data["enable_ssml"] = True
        return (
            f"https://{host}/api/v1/services/audio/tts/SpeechSynthesizer",
            {"X-DashScope-SSE": "enable"} if streaming else {},
            {"model": settings["model"], "input": input_data},
        )
    input_data = {"text": text, "voice": scene["voice"], "language_type": "Auto"}
    return (
        f"https://{host}/api/v1/services/aigc/multimodal-generation/generation", {},
        {"model": settings["model"], "input": input_data},
    )


def open_url(request, timeout=180):
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        # Avoid logging response bodies, signed URLs or authorization headers.
        raise BridgeError(f"Provider HTTP {error.code}; check model, region, quota and credentials.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise BridgeError("Network request failed; no automatic paid-request retry was made.") from None


def parse_doubao(response, words=None, *, pcm_format=True):
    chunks, completed = [], False
    for line in response:
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event.get("event")
        if kind == "audio" and event.get("audio"):
            chunks.append(base64.b64decode(event["audio"], validate=True))
        elif kind == "alignment":
            parsed = model_inputs.normalized_words(event.get("words", []), sys.modules[__name__], "doubao")
            if words is not None:
                words.extend(parsed)
        elif kind == "final":
            completed = (
                event.get("is_final") is True
                and event.get("reason") == "TTS_STREAM_FINAL_REASON_CLOSED"
            )
            if not completed:
                raise BridgeError("Doubao reported an incomplete final event.")
            break
        elif kind != "ready":
            raise BridgeError("Doubao returned an unexpected or error event; partial audio was discarded.")
    if not completed or not chunks:
        raise BridgeError("Doubao stream ended without a complete audio result.")
    pcm = b"".join(chunks)
    if pcm_format and len(pcm) % 2:
        raise BridgeError("Provider returned an incomplete PCM sample.")
    return pcm


def parse_doubao_2(response):
    chunks, completed = [], False
    for line in response:
        if not line.strip():
            continue
        event = json.loads(line)
        code = event.get("code")
        if code not in (0, 20000000):
            raise BridgeError("Doubao 2.0 returned an error; partial audio was discarded.")
        if event.get("data"):
            chunks.append(base64.b64decode(event["data"], validate=True))
        if code == 20000000:
            completed = True
            break
    if not completed or not chunks:
        raise BridgeError("Doubao 2.0 stream ended without complete audio and its completion code.")
    pcm = b"".join(chunks)
    if len(pcm) % 2:
        raise BridgeError("Provider returned an incomplete PCM sample.")
    return pcm


def wav_bytes(pcm, rate=RATE):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(pcm)
    return buffer.getvalue()


def read_pcm(path):
    with wave.open(str(path), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, RATE):
            raise BridgeError("Expected mono PCM16 WAV at 24000 Hz.")
        frames = audio.getnframes()
        pcm = audio.readframes(frames)
        if frames == 0 or len(pcm) != frames * 2:
            raise BridgeError("Empty or truncated audio.")
        return pcm


def normalize_wav(data, speed=1):
    try:
        with wave.open(io.BytesIO(data), "rb") as audio:
            if (speed == 1 and audio.getnchannels() == 1 and audio.getsampwidth() == 2
                    and audio.getframerate() == RATE and audio.getcomptype() == "NONE"):
                frames = audio.getnframes()
                pcm = audio.readframes(frames)
                if frames and len(pcm) == frames * 2:
                    return pcm
    except (wave.Error, EOFError):
        pass
    executable = shutil.which("ffmpeg")
    if not executable:
        raise BridgeError("FFmpeg is required for numeric Qwen3 speed or audio normalization.")
    with tempfile.TemporaryDirectory(prefix="voice-bridge-") as directory:
        source, target = Path(directory) / "source.audio", Path(directory) / "result.wav"
        source.write_bytes(data)
        command = [
            executable, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", str(source), "-vn", "-ac", "1", "-ar", str(RATE),
            "-c:a", "pcm_s16le",
        ]
        if speed != 1:
            command += ["-af", f"atempo={speed}"]
        command += [str(target)]
        result = subprocess.run(command, capture_output=True, timeout=180)
        if result.returncode:
            raise BridgeError("FFmpeg could not decode or change the speed of the downloaded audio.")
        return read_pcm(target)


def synthesize_chunk(provider, settings, scene, text, key):
    options = scene.get("model_params", {})
    model_inputs.preflight(provider, options, sys.modules[__name__])
    url, headers, body = make_request(provider, settings, scene, text)
    headers["Content-Type"] = "application/json"
    headers["X-Api-Key" if provider == "doubao" else "Authorization"] = (
        key if provider == "doubao" else f"Bearer {key}"
    )
    request = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers,
        method="POST",
    )
    with open_url(request) as response:
        if provider == "doubao":
            if settings["model"] == "seed-tts-2.0":
                return parse_doubao_2(response)
            words = []
            fmt, rate = model_inputs.output_spec(provider, options)
            original = parse_doubao(response, words, pcm_format=fmt == "pcm")
            pcm = decode_provider_audio(original, fmt, rate)
            return model_inputs.AudioPCM(pcm, words, original, "ogg" if fmt == "ogg_opus" else fmt)
        if headers.get("X-DashScope-SSE") == "enable":
            payload, words, chunks = parse_bailian_stream(response)
        else:
            payload, words, chunks = json.load(response), [], []
    if payload.get("code"):
        raise BridgeError("Bailian returned an API error; check account access and model parameters.")
    audio_url = payload.get("output", {}).get("audio", {}).get("url")
    if not isinstance(audio_url, str):
        if not chunks:
            raise BridgeError("Bailian returned no complete audio.")
        data = b"".join(chunks)
        fmt, rate = model_inputs.output_spec(provider, options)
        return model_inputs.AudioPCM(decode_provider_audio(data, fmt, rate), words, data, fmt)
    parsed = urllib.parse.urlsplit(audio_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise BridgeError("Provider returned an invalid audio download URL.")
    # Official examples include HTTP OSS URLs; preserve signatures while using TLS.
    audio_url = urllib.parse.urlunsplit(parsed._replace(scheme="https"))
    # A separate GET without provider authentication prevents key forwarding.
    with open_url(urllib.request.Request(audio_url)) as response:
        data = response.read()
    fmt, rate = model_inputs.output_spec(provider, options)
    return model_inputs.AudioPCM(decode_provider_audio(data, fmt, rate), words, data, fmt)


def decode_provider_audio(data, fmt, rate):
    if fmt == "pcm":
        if not data or len(data) % 2:
            raise BridgeError("Provider returned invalid PCM.")
        return data if rate == RATE else normalize_wav(wav_bytes(data, rate))
    return normalize_wav(data)


def parse_bailian_stream(response):
    chunks, sentences, final = [], {}, None
    lines = []

    def consume():
        nonlocal final
        if not lines:
            return
        data = "\n".join(lines)
        lines.clear()
        if data == "[DONE]":
            return
        event = json.loads(data)
        if event.get("code"):
            raise BridgeError("Bailian returned a stream error; partial audio was discarded.")
        output = event.get("output", {})
        if output.get("audio", {}).get("data"):
            chunks.append(base64.b64decode(output["audio"]["data"], validate=True))
        sentence = output.get("sentence", {})
        if sentence.get("words"):
            sentences[sentence.get("index", 0)] = model_inputs.normalized_words(
                sentence["words"], sys.modules[__name__], "bailian")
        if output.get("finish_reason") == "stop":
            final = event
    for raw in response:
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            consume()
        elif line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
    consume()
    if final is None:
        raise BridgeError("Bailian stream ended without a complete result; partial audio was discarded.")
    return final, [word for index in sorted(sentences) for word in sentences[index]], chunks


def scene_chunks(scene):
    options = scene.get("model_params", {})
    # SSML must stay intact. Native options must apply once to the submitted text.
    if options or scene.get("input_mode") == "ssml":
        return [scene["text"]]
    return split_text(scene["text"])


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scene_fingerprint(provider, settings, scene):
    public_settings = {key: settings.get(key) for key in ("model", "region", "workspace")}
    data = {"version": VERSION, "provider": provider, "settings": public_settings, "scene": scene}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def public_prefix(value):
    value = value.strip("/")
    if (not value or "\\" in value or any(c in value for c in ('"', "'", "<", ">", "?", "#", ":"))
            or any(part in (".", "..", "") for part in value.split("/"))
            or not re.fullmatch(r"[A-Za-z0-9_./-]+", value)):
        raise BridgeError("public-prefix must be a relative ASCII public asset path.")
    return value


def write_handoff(output, manifest, prefix, target):
    asset = f"{prefix}/audio.wav"
    remotion = (
        'import {Html5Audio, staticFile} from "remotion";\n\n'
        f'export const fps = {manifest["fps"]};\n'
        f'export const durationInFrames = {manifest["durationInFrames"]};\n\n'
        'export const Voiceover = () => (\n'
        f'  <Html5Audio src={{staticFile({json.dumps(asset)})}} />\n'
        ');\n'
    )
    if target in ("remotion", "all"):
        (output / "remotion.tsx").write_text(remotion, encoding="utf-8")
    fragment = (
        f'<audio id="voiceover" src="{html.escape(asset, quote=True)}" '
        f'data-start="0" data-duration="{manifest["durationSeconds"]:.9f}" '
        'data-track-index="0" data-volume="1"></audio>\n'
    )
    if target in ("hyperframes", "all"):
        (output / "hyperframes.html").write_text(fragment, encoding="utf-8")


def synthesize(args):
    settings = settings_for(args.provider)
    if args.model:
        settings = select_model(args.provider, settings, args.model)
    validate_settings(args.provider, settings)
    scenes = scenes_for(args, settings)
    fps = finite_number(args.fps, "fps", 1, 120)
    prefix = public_prefix(args.public_prefix)
    local_speed = args.provider == "bailian" and settings["model"].startswith("qwen3-")
    needs_ffmpeg = local_speed and any(scene["speed"] != 1 for scene in scenes)
    if args.dry_run:
        return {
            "provider": args.provider, "model": settings["model"],
            "region": settings.get("region"), "fps": fps,
            "speedMethod": "ffmpeg-atempo" if local_speed else "provider",
            "ffmpegRequiredForSpeed": needs_ffmpeg, "ffmpegAvailable": bool(shutil.which("ffmpeg")),
            "requestCount": sum(len(scene_chunks(scene)) for scene in scenes),
            "modelRequests": [model_inputs.request_view(args.provider, settings, scene, text, sys.modules[__name__])
                              for scene in scenes for text in scene_chunks(scene)],
            "segments": scenes, "networkRequestsMade": 0,
        }
    output = Path(args.output).expanduser().resolve()
    if output.exists() and any(output.iterdir()) and not args.resume:
        raise BridgeError("Output directory is not empty; choose another directory or use --resume.")
    checkpoint_path = output / "checkpoint.json"
    if args.resume and output.exists() and any(output.iterdir()) and not checkpoint_path.exists():
        raise BridgeError("Cannot resume a nonempty directory without its checkpoint.")
    checkpoint = read_json(checkpoint_path) if args.resume and checkpoint_path.exists() else {"clips": {}}
    key = None
    (output / "clips").mkdir(parents=True, exist_ok=True)
    atomic_json(checkpoint_path, checkpoint)
    timeline, master, cursor, all_words = [], [], 0, []
    for scene in scenes:
        model_inputs.preflight(args.provider, scene.get("model_params", {}), sys.modules[__name__])
        path = output / "clips" / f'{scene["id"]}.wav'
        fingerprint = scene_fingerprint(args.provider, settings, scene)
        cached = checkpoint["clips"].get(scene["id"])
        reusable = (
            cached and cached["fingerprint"] == fingerprint and path.is_file()
            and cached["sha256"] == digest_file(path)
        )
        if reusable:
            pcm = read_pcm(path)
            words = cached.get("words", [])
            provider_files = cached.get("providerAudio", [])
            for name in provider_files:
                if (not isinstance(name, str) or not re.fullmatch(
                        rf"clips/{re.escape(scene['id'])}-provider-[1-9][0-9]*\.(wav|pcm|mp3|ogg|opus)", name)):
                    raise BridgeError("Original provider audio has an invalid checkpoint path.")
                original_path = output / name
                expected_hash = cached.get("providerAudioSHA256", {}).get(name)
                if (not original_path.is_file()
                        or not original_path.resolve().is_relative_to(output)
                        or (expected_hash is not None and digest_file(original_path) != expected_hash)):
                    raise BridgeError("Original provider audio is missing or damaged; restore it before resuming.")
        else:
            if local_speed and scene["speed"] != 1 and not shutil.which("ffmpeg"):
                raise BridgeError("Install FFmpeg before requesting numeric speed with Qwen3.")
            if key is None:
                key = get_key(settings)
            # No network retries. A failed POST may already have consumed quota.
            chunks = [
                synthesize_chunk(args.provider, settings, scene, text, key)
                for text in scene_chunks(scene)
            ]
            words, offset, provider_files = [], 0, []
            for index, chunk in enumerate(chunks):
                words.extend({**word, "startSeconds": word["startSeconds"] + offset,
                              "endSeconds": word["endSeconds"] + offset}
                             for word in getattr(chunk, "words", []))
                offset += len(chunk) / 2 / RATE
                if getattr(chunk, "original", None) is not None and scene.get("model_params"):
                    original_path = output / "clips" / f'{scene["id"]}-provider-{index + 1}.{chunk.extension}'
                    original_path.write_bytes(chunk.original)
                    provider_files.append(original_path.relative_to(output).as_posix())
            pcm = b"".join(chunks)
            if local_speed and scene["speed"] != 1:
                pcm = normalize_wav(wav_bytes(pcm), scene["speed"])
            if not pcm or len(pcm) % 2:
                raise BridgeError("Provider returned empty or malformed PCM.")
            path.write_bytes(wav_bytes(pcm))
            read_pcm(path)
            checkpoint["clips"][scene["id"]] = {
                "fingerprint": fingerprint, "sha256": digest_file(path),
                "words": words, "providerAudio": provider_files,
                "providerAudioSHA256": {name: digest_file(output / name) for name in provider_files},
            }
            atomic_json(checkpoint_path, checkpoint)
        samples = len(pcm) // 2
        start, duration = cursor / RATE, samples / RATE
        pause_samples = round(scene["pause_after"] * RATE)
        timeline.append({
            "id": scene["id"], "text": scene["text"], "voice": scene["voice"],
            "speed": scene["speed"], "emotion": scene["emotion"],
            "instructions": scene["instructions"],
            "speedMethod": "ffmpeg-atempo" if local_speed else "provider",
            "audio": path.relative_to(output).as_posix(), "startSeconds": start,
            "durationSeconds": duration, "endSeconds": start + duration,
            "pauseAfterSeconds": pause_samples / RATE,
            "startFrame": math.floor(start * fps),
            "endFrame": math.ceil((cursor + samples) / RATE * fps),
            "sha256": digest_file(path),
            "modelParams": scene.get("model_params", {}), "inputMode": scene.get("input_mode", "text"),
            "modelRequests": [model_inputs.request_view(args.provider, settings, scene, text, sys.modules[__name__])
                              for text in scene_chunks(scene)],
            "words": words, "providerAudio": provider_files,
        })
        all_words.extend({**word, "startSeconds": word["startSeconds"] + start,
                          "endSeconds": word["endSeconds"] + start} for word in words)
        master += [pcm, b"\x00\x00" * pause_samples]
        cursor += samples + pause_samples
    master_path = output / "audio.wav"
    master_path.write_bytes(wav_bytes(b"".join(master)))
    read_pcm(master_path)
    manifest = {
        "schemaVersion": VERSION, "provider": args.provider, "model": settings["model"],
        "region": settings.get("region"), "sampleRate": RATE, "channels": 1,
        "fps": fps, "audio": "audio.wav", "durationSeconds": cursor / RATE,
        "durationInFrames": math.ceil(cursor / RATE * fps), "segments": timeline,
        "timingSource": "decoded-pcm-sample-count", "wordAlignment": bool(all_words),
        "wordTimingSource": "provider" if all_words else None, "words": all_words,
        "sha256": digest_file(master_path),
    }
    if args.handoff != "none":
        write_handoff(output, manifest, prefix, args.handoff)
    atomic_json(output / "manifest.json", manifest)
    return {
        "audio": str(master_path), "manifest": str(output / "manifest.json"),
        "durationSeconds": manifest["durationSeconds"],
        "durationInFrames": manifest["durationInFrames"],
    }


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="Report defaults and credential availability without printing keys.")
    config = commands.add_parser("configure", help="Save provider defaults; optionally prompt for a key.")
    config.add_argument("provider", type=provider_name)
    for field in ("voice", "model", "region", "workspace", "key-env"):
        config.add_argument(f"--{field}")
    group = config.add_mutually_exclusive_group()
    group.add_argument("--save-key", action="store_true")
    group.add_argument("--forget-key", action="store_true")
    generate = commands.add_parser("synthesize", help="Generate narration and video timing artifacts.")
    generate.add_argument("--provider", type=provider_name, required=True)
    source = generate.add_mutually_exclusive_group(required=True)
    source.add_argument("--text-file")
    source.add_argument("--segments-file")
    generate.add_argument("--voice")
    generate.add_argument("--model", help="Optional model override; Doubao accepts 2.0 or 3.0.")
    generate.add_argument("--speed", type=float, default=1)
    generate.add_argument("--emotion", default="")
    generate.add_argument("--instructions", default="")
    generate.add_argument("--input-mode", choices=("text", "ssml"), default="text")
    model_group = generate.add_mutually_exclusive_group()
    model_group.add_argument("--model-params", help="Official model parameter JSON object.")
    model_group.add_argument("--model-params-file", help="UTF-8 JSON with official model parameters.")
    generate.add_argument("--output", required=True)
    generate.add_argument("--fps", type=float, default=30)
    generate.add_argument("--public-prefix", default="voiceover")
    generate.add_argument("--handoff", choices=("none", "remotion", "hyperframes", "all"), default="none",
                          help="Optional video framework snippets; default: audio and manifest only")
    generate.add_argument("--dry-run", action="store_true")
    generate.add_argument("--resume", action="store_true")
    from voice_library import add_commands
    add_commands(commands)
    return root


def main():
    args = parser().parse_args()
    try:
        if args.command in ("catalog", "preview", "samples"):
            from voice_library import run
            result = run(args, sys.modules[__name__])
        else:
            result = (
                status() if args.command == "status"
                else configure(args) if args.command == "configure"
                else synthesize(args)
            )
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (BridgeError, OSError, ValueError, KeyError, TypeError, wave.Error,
            EOFError, http.client.HTTPException, subprocess.SubprocessError):
        # Only controlled messages are safe; other exceptions may contain secrets.
        error = sys.exc_info()[1]
        message = str(error) if isinstance(error, BridgeError) else (
            "Invalid config/input/audio or local processing failure. "
            "Check files and settings; completed clips remain available for --resume."
        )
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
