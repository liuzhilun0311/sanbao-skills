"""Official current-model input contracts shared by the CLI and audition UI."""

import copy
import json
import math
import re
import xml.etree.ElementTree as ET

CHECKED_ON = "2026-11-26"
SOURCES = {
    "doubao": "https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh",
    "bailian": "https://help.aliyun.com/zh/model-studio/qwen-audio-tts-http-api",
}


def field(path, label, kind, **options):
    return {"path": path, "label": label, "type": kind, **options}


FIELDS = {
    "doubao": [
        field("language_code", "语言 / 方言代码", "string", placeholder="auto / zh / en / zh-CN-x-sichuan"),
        field("voice_settings.volume", "音量倍率", "number", min=.5, max=2, step=.05, default=1),
        field("voice_settings.pitch", "音高偏移", "integer", min=-12, max=12, step=1, default=0),
        field("silence_duration", "模型尾部静音（毫秒）", "number", min=0, max=30000, step=1, default=0),
        field("enable_subtitle", "字词级字幕", "boolean", default=False),
        field("voice_settings.dialect_boost", "方言增强", "boolean", default=False),
        field("text_normalization", "文本归一化", "boolean", default=True),
        field("enable_markdown_filter", "Markdown 解析", "boolean", default=False),
        field("output_format.format", "接口音频格式", "enum", values=["pcm", "mp3", "ogg_opus"], default="pcm"),
        field("output_format.sample_rate", "接口采样率（Hz）", "enum", values=[8000,16000,22050,24000,32000,44100,48000], default=24000),
        field("output_format.bit_rate", "接口码率（bps）", "enum", values=[64000,160000]),
        field("pronunciation_dictionary", "发音词典（JSON）", "json",
              placeholder='{"tone":["北京/(bei3)(jing1)","omg/oh my god"]}'),
        field("session_id", "上下文会话 ID", "string"),
        field("voice_settings.instructions", "表达指令数组（JSON，可替代上方表达指令）", "json",
              placeholder='["温柔自然","句尾稍作停顿"]'),
        field("watermark", "水印配置（JSON）", "json",
              placeholder='{"aigc_watermark":true,"aigc_metadata":{"enable":true}}'),
    ],
    "bailian": [
        field("volume", "音量", "integer", min=0, max=100, step=1, default=50),
        field("pitch", "音调倍率", "number", min=.5, max=2, step=.05, default=1),
        field("seed", "随机种子", "integer", min=0, max=65535, step=1, default=0),
        field("language_hints", "目标语言 / 方言代码", "language", placeholder="en / zh / zh-sh / zh-yue / other"),
        field("enable_ssml", "SSML 输入", "boolean", default=False),
        field("word_timestamp_enabled", "字级时间戳（流式）", "boolean", default=False),
        field("stream", "流式返回", "boolean", default=False),
        field("enable_markdown_filter", "Markdown 过滤", "boolean", default=False),
        field("format", "接口音频格式", "enum", values=["wav","mp3","pcm","opus"], default="wav"),
        field("sample_rate", "接口采样率（Hz）", "enum", values=[8000,12000,16000,22050,24000,44100,48000], default=24000),
        field("bit_rate", "Opus 码率（kbps）", "integer", min=6, max=510, step=1),
        field("hot_fix", "发音 / 文本修正（JSON）", "json",
              placeholder='{"pronunciation":[{"天气":"tian1 qi4"}],"replace":[{"今天":"金天"}]}'),
        field("enable_aigc_tag", "接口音频 AIGC 隐性标识", "boolean", default=False),
        field("aigc_propagator", "AIGC 传播者", "string"),
        field("aigc_propagate_id", "AIGC 传播编号", "string"),
    ],
}


def schema(provider):
    return {"checkedOn": CHECKED_ON, "source": SOURCES[provider], "fields": FIELDS[provider],
            "unavailable": ({"voice_settings.similarity_boost": "仅复刻音色支持；当前技能使用系统音色。"}
                            if provider == "doubao" else {})}


def get_path(data, path, default=None):
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


def set_path(data, path, value):
    keys = path.split(".")
    for key in keys[:-1]:
        data = data.setdefault(key, {})
    data[keys[-1]] = value


def load_options(args, bridge):
    raw = getattr(args, "model_params", None)
    file = getattr(args, "model_params_file", None)
    if file:
        return bridge.read_json(file)
    if raw:
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            raise bridge.BridgeError("model_params must be a JSON object.") from None
    return {}


def validate(provider, model, options, bridge):
    if not isinstance(options, dict):
        raise bridge.BridgeError("model_params must be an object.")
    if not options:
        return {}
    expected = "doubao-seed-tts-3.0" if provider == "doubao" else "qwen-audio-3.1-tts-flash"
    if model != expected:
        raise bridge.BridgeError(f"These model_params are documented for {expected}, not {model}.")
    definitions = {entry["path"]: entry for entry in FIELDS[provider]}
    flat = {}

    def walk(data, prefix=""):
        for key, value in data.items():
            path = f"{prefix}.{key}" if prefix else key
            if path in definitions:
                flat[path] = value
            elif isinstance(value, dict) and any(p.startswith(path + ".") for p in definitions):
                walk(value, path)
            else:
                raise bridge.BridgeError(f"Unsupported {provider} model parameter: {path}")
    walk(options)
    for path, value in flat.items():
        entry = definitions[path]
        kind = entry["type"]
        if kind in ("number", "integer"):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise bridge.BridgeError(f"{path} must be a JSON number.")
            bridge.finite_number(value, path, entry["min"], entry["max"])
            if kind == "integer" and int(value) != value:
                raise bridge.BridgeError(f"{path} must be an integer.")
        elif kind == "boolean":
            if not isinstance(value, bool):
                raise bridge.BridgeError(f"{path} must be boolean.")
        elif kind == "enum":
            if isinstance(value, bool) or value not in entry["values"]:
                raise bridge.BridgeError(f"Invalid {path}.")
            if isinstance(entry["values"][0], int) and not isinstance(value, int):
                raise bridge.BridgeError(f"{path} must be an integer.")
        elif kind == "string":
            if not isinstance(value, str) or not value.strip() or len(value) > 1000:
                raise bridge.BridgeError(f"{path} needs 1-1000 characters.")
        elif kind == "language":
            if (not isinstance(value, list) or len(value) != 1
                    or not isinstance(value[0], str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,59}", value[0])):
                raise bridge.BridgeError("language_hints must contain one language/dialect code.")
    if provider == "doubao":
        instructions = get_path(options, "voice_settings.instructions")
        if instructions is not None:
            string_list(instructions, bridge, "voice_settings.instructions")
        dictionary = options.get("pronunciation_dictionary")
        if dictionary is not None:
            object_keys(dictionary, {"tone"}, bridge, "pronunciation_dictionary")
            string_list(dictionary.get("tone"), bridge, "pronunciation_dictionary.tone")
            if any("/" not in value for value in dictionary["tone"]):
                raise bridge.BridgeError("Pronunciation rules need original/replacement pairs.")
        watermark = options.get("watermark")
        if watermark is not None:
            object_keys(watermark, {"aigc_watermark", "aigc_metadata"}, bridge, "watermark")
            if "aigc_watermark" in watermark and not isinstance(watermark["aigc_watermark"], bool):
                raise bridge.BridgeError("aigc_watermark must be boolean.")
            if "aigc_metadata" in watermark:
                meta = watermark["aigc_metadata"]
                object_keys(meta, {"enable","content_producer","produce_id","content_propagator","propagate_id"}, bridge, "aigc_metadata")
                for key, value in meta.items():
                    if not (isinstance(value, bool) if key == "enable" else isinstance(value, str)):
                        raise bridge.BridgeError("Invalid AIGC metadata value.")
        fmt = get_path(options, "output_format.format", "pcm")
        rate = get_path(options, "output_format.sample_rate", 48000 if fmt == "ogg_opus" else 24000)
        bitrate = get_path(options, "output_format.bit_rate")
        if fmt == "ogg_opus" and rate != 48000:
            raise bridge.BridgeError("ogg_opus requires sample_rate 48000.")
        if bitrate is not None and (fmt == "pcm" or (fmt == "mp3" and rate == 8000 and bitrate != 64000)):
            raise bridge.BridgeError("Invalid bit_rate for the selected Doubao format/sample_rate.")
    else:
        hot_fix = options.get("hot_fix")
        if hot_fix is not None:
            object_keys(hot_fix, {"pronunciation","replace"}, bridge, "hot_fix")
            for rules in hot_fix.values():
                if not isinstance(rules, list) or any(
                    not isinstance(rule, dict) or len(rule) != 1 or any(
                        not key or not isinstance(value, str) or not value
                        for key, value in rule.items()) for rule in rules):
                    raise bridge.BridgeError("hot_fix expects lists of single-entry text maps.")
        fmt, rate = options.get("format", "wav"), options.get("sample_rate", 24000)
        if fmt == "opus" and rate not in (8000,12000,16000,24000,48000):
            raise bridge.BridgeError("Invalid Opus sample_rate.")
        if "bit_rate" in options and fmt != "opus":
            raise bridge.BridgeError("Bailian bit_rate is supported only for opus.")
        if any(key in options for key in ("aigc_propagator", "aigc_propagate_id")) and not options.get("enable_aigc_tag"):
            raise bridge.BridgeError("AIGC propagation fields require enable_aigc_tag.")
        if options.get("enable_aigc_tag") and fmt == "pcm":
            raise bridge.BridgeError("AIGC metadata requires wav, mp3 or opus.")
    return copy.deepcopy(options)


def object_keys(value, allowed, bridge, name):
    if not isinstance(value, dict) or set(value) - allowed:
        raise bridge.BridgeError(f"Invalid {name} object fields.")


def string_list(value, bridge, name):
    if (not isinstance(value, list) or len(value) > 100 or any(
            not isinstance(item, str) or not item.strip() or len(item) > 2000 for item in value)):
        raise bridge.BridgeError(f"{name} must be an array of strings.")


def validate_scene(provider, settings, scene, bridge):
    options = validate(provider, settings["model"], scene.get("model_params", {}), bridge)
    if scene.get("input_mode", "text") not in ("text", "ssml"):
        raise bridge.BridgeError("input_mode must be text or ssml.")
    if provider == "doubao" and get_path(options, "voice_settings.instructions") is not None and bridge.expression(scene):
        raise bridge.BridgeError("Use either instructions text or voice_settings.instructions, not both.")
    if (provider == "doubao" and options and scene.get("input_mode", "text") == "text"
            and len(scene["text"]) > 10000):
        raise bridge.BridgeError("Doubao text is limited to 10000 characters per request; use multiple segments.")
    ssml = scene.get("input_mode") == "ssml" or options.get("enable_ssml", False)
    if ssml:
        if settings["model"] not in ("doubao-seed-tts-3.0", "qwen-audio-3.1-tts-flash"):
            raise bridge.BridgeError("SSML is not enabled by this adapter for the selected legacy model.")
        text = scene["text"]
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            raise bridge.BridgeError("SSML cannot include DTDs or entity definitions.")
        try:
            elements = ET.fromstring("<root>" + text + "</root>")
        except ET.ParseError:
            raise bridge.BridgeError("Invalid SSML XML.") from None
        if (not len(elements) or (elements.text or "").strip()
                or any(el.tag != "speak" or (el.tail or "").strip() for el in elements)):
            raise bridge.BridgeError("SSML needs complete <speak> elements.")
        if provider == "doubao" and len(elements) != 1:
            raise bridge.BridgeError("Doubao SSML needs one complete <speak> element.")
    return options


def output_spec(provider, options):
    if provider == "doubao":
        fmt = get_path(options, "output_format.format", "pcm")
        return fmt, get_path(options, "output_format.sample_rate", 48000 if fmt == "ogg_opus" else 24000)
    return options.get("format", "wav"), options.get("sample_rate", 24000)


def preflight(provider, options, bridge):
    fmt, rate = output_spec(provider, options)
    if (fmt not in ("wav", "pcm") or rate != bridge.RATE) and not bridge.shutil.which("ffmpeg"):
        raise bridge.BridgeError("FFmpeg is required to normalize this output format/sample rate before a paid call.")


def request_view(provider, settings, scene, text, bridge):
    _, headers, body = bridge.make_request(provider, settings, scene, text)
    return {"body": body, "voice_id": scene["voice"],
            "transport": {"stream": (True if provider == "doubao" else headers.get("X-DashScope-SSE") == "enable")}}


class AudioPCM(bytes):
    def __new__(cls, pcm, words=None, original=None, extension=None):
        value = super().__new__(cls, pcm)
        value.words = words or []
        value.original = original
        value.extension = extension
        return value


def normalized_words(items, bridge, provider):
    words = []
    for item in items:
        text = item.get("word" if provider == "doubao" else "text")
        start = item.get("startTime" if provider == "doubao" else "begin_time")
        end = item.get("endTime" if provider == "doubao" else "end_time")
        if (not isinstance(text, str) or any(isinstance(v, bool) or not isinstance(v, (int,float))
                or not math.isfinite(v) for v in (start,end)) or not 0 <= start <= end):
            raise bridge.BridgeError("Provider returned invalid word timestamps.")
        scale = 1 if provider == "doubao" else 1000
        words.append({"text": text, "startSeconds": start / scale, "endSeconds": end / scale})
    return words
