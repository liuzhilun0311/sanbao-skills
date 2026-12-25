"""Offline catalogue browsing and cached, on-demand Doubao 3.0 auditions."""

from datetime import datetime, timezone
import copy
import hashlib
import html
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import model_parameters as model_inputs


SKILL_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_TEXT = "\u4f60\u597d\uff0c\u4eca\u5929\u6211\u4eec\u4e00\u8d77\u628a\u590d\u6742\u7684\u77e5\u8bc6\uff0c\u8bb2\u5f97\u7b80\u5355\u53c8\u6709\u8da3\u3002"
GROUPS = ("emotion", "delivery", "rhythm", "pitch", "volume", "vocal")
PROVIDERS = {
    "doubao": {"name": "豆包", "catalog": "doubao-3-catalog.json", "inlineTags": True},
    "bailian": {"name": "阿里百炼", "catalog": "bailian-3.1-catalog.json", "inlineTags": False},
}


def catalog(bridge, provider="doubao"):
    if provider not in PROVIDERS:
        raise bridge.BridgeError("Unknown audition provider.")
    return bridge.read_json(SKILL_ROOT / "references" / PROVIDERS[provider]["catalog"])


def library_path(args):
    if args.library:
        return Path(args.library).expanduser().resolve()
    home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    return home / "data" / "voice-bridge" / "samples"


def resolve_voice(value, data, bridge):
    name = re.sub(r"\s*3\.0$", "", value.strip()).casefold()
    matches = [
        voice for voice in data["voices"]
        if name in [item.casefold() for item in
                    (voice["id"], voice["name"], *voice.get("aliases", []))]
    ]
    if len(matches) != 1:
        raise bridge.BridgeError(
            "Voice name/ID must uniquely match the selected model's local catalogue. "
            "Run 'catalog --kind voices --search <name>'."
        )
    return matches[0]


def resolve_controls(args, data, bridge):
    controls = {}
    for group in GROUPS:
        value = getattr(args, group)
        options = {
            alias.casefold(): entry["tag"]
            for entry in data["controls"][group]
            for alias in (entry["name"], entry["tag"], f'[{entry["tag"]}]')
        }
        tags = []
        for part in re.split(r"[,;\uff0c\uff1b\u3001]", value):
            if not part.strip():
                continue
            token = options.get(part.strip().casefold())
            if not token:
                raise bridge.BridgeError(
                    f"Unknown {group}: use 'catalog --kind {group}' for exact names. "
                    "Use --instructions for free-form expression prompts."
                )
            if token not in tags:
                tags.append(token)
        if group in ("rhythm", "pitch", "volume") and len(tags) > 1:
            raise bridge.BridgeError(f"Choose only one {group} tag per preview.")
        controls[group] = tags
    return controls


def preview_spec(args, bridge):
    provider = getattr(args, "provider", "doubao")
    data = catalog(bridge, provider)
    settings = bridge.settings_for(provider)
    if settings["model"] != data["model"]:
        raise bridge.BridgeError(f"Audition catalogue requires {data['model']}; check saved model settings.")
    bridge.validate_settings(provider, settings)
    voice = resolve_voice(args.voice or settings["voice"], data, bridge)
    controls = resolve_controls(args, data, bridge)
    if args.instructions.strip() and voice.get("instructionSupported") is False:
        raise bridge.BridgeError("This voice does not support expression instructions.")
    text = (Path(args.text_file).read_text(encoding="utf-8-sig") if args.text_file
            else args.text if args.text is not None else SAMPLE_TEXT).strip()
    options = model_inputs.validate(provider, settings["model"], model_inputs.load_options(args, bridge), bridge)
    is_ssml = args.input_mode == "ssml" or options.get("enable_ssml", False)
    if not text or len(text) > (2000 if is_ssml else 150):
        raise bridge.BridgeError("A preview needs 1-150 text characters; use synthesize for longer narration.")
    if not is_ssml and ("[" in text or "]" in text):
        raise bridge.BridgeError("Preview text is plain text. Choose inline tags through the control options.")
    if is_ssml and any(controls.values()):
        raise bridge.BridgeError("Use text mode for inline controls; do not combine them with SSML.")
    scene = {"text": text, "emotion": "", "instructions": args.instructions.strip(),
             "input_mode": args.input_mode, "model_params": options}
    model_inputs.validate_scene(provider, settings, scene, bridge)
    if is_ssml and len("".join(ET.fromstring("<root>" + text + "</root>").itertext())) > 150:
        raise bridge.BridgeError("Preview SSML may contain at most 150 spoken text characters.")
    if provider == "bailian":
        for key, capability in (("enable_ssml", "SSML"), ("word_timestamp_enabled", "时间戳")):
            if ((options.get(key) or (key == "enable_ssml" and is_ssml))
                    and re.search(rf"{capability}\s*[:：]\s*不支持", voice.get("capabilities", ""))):
                raise bridge.BridgeError(f"This voice does not support {key}.")
    if not args.take.strip() or len(args.take) > 60:
        raise bridge.BridgeError("take must be a nonempty label of at most 60 characters.")
    speed = bridge.finite_number(args.speed, "speed", 0.5, 2.0)
    pause = bridge.finite_number(args.pause_after, "pause_after", 0, 60)
    control_tags = [f"[{tag}]" for group in GROUPS[:-1] for tag in controls[group]]
    vocal_tags = [f"[{tag}]" for tag in controls["vocal"]]
    parts = control_tags + (vocal_tags if args.vocal_position == "start" else []) + [text]
    if args.vocal_position == "end":
        parts += vocal_tags
    spec = {
        "schemaVersion": 1, "provider": provider, "model": settings["model"],
        "voice": voice["id"], "text": text, "requestText": " ".join(parts),
        "speed": speed, "controls": controls, "instructions": args.instructions.strip(),
        "vocalPosition": args.vocal_position, "take": args.take.strip(),
    }
    if provider == "bailian":
        # Quotas/voices may differ between regional workspaces.
        spec["region"] = settings["region"]
        spec["workspace"] = settings.get("workspace", "")
    # Keep zero-pause fingerprints compatible with existing paid samples.
    if pause:
        spec["pause_after"] = pause
    if options:
        spec["model_params"] = options
    if args.input_mode != "text":
        spec["input_mode"] = args.input_mode
    fingerprint = hashlib.sha256(
        json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return settings, voice, spec, fingerprint


def scene_for_spec(spec):
    return {"text": spec["text"], "voice": spec["voice"], "speed": spec["speed"],
            "emotion": "", "instructions": spec["instructions"],
            "inline_tags": any(spec["controls"].values()),
            "model_params": spec.get("model_params", {}), "input_mode": spec.get("input_mode", "text")}


def cached_record(folder, fingerprint, bridge):
    record_path = folder / "sample.json"
    if not record_path.exists():
        if (folder / "audio.wav").exists():
            raise bridge.BridgeError("Incomplete sample metadata; inspect it or choose a new --take label.")
        return None
    record = bridge.read_json(record_path)
    audio = folder / "audio.wav"
    if (record.get("fingerprint") != fingerprint or not audio.is_file()
            or record.get("sha256") != bridge.digest_file(audio)):
        raise bridge.BridgeError("Sample cache is damaged; choose a new --take label to generate again.")
    bridge.read_pcm(audio)
    original = record.get("providerAudio")
    if original:
        name = original.get("file", "")
        if (not re.fullmatch(r"provider-audio\.(wav|pcm|mp3|ogg|opus)", name)
                or not (folder / name).is_file()
                or bridge.digest_file(folder / name) != original.get("sha256")):
            raise bridge.BridgeError("Original provider audio cache is damaged.")
    return record


def sample_records(root, bridge):
    records = []
    if root.exists():
        for metadata in root.glob("*/sample.json"):
            if not re.fullmatch(r"[a-f0-9]{64}", metadata.parent.name):
                continue
            try:
                record = bridge.read_json(metadata)
                audio = metadata.parent / "audio.wav"
                if isinstance(record, dict) and record.get("fingerprint") == metadata.parent.name and audio.is_file():
                    records.append(record)
            except (OSError, ValueError, TypeError):
                continue
    return sorted(records, key=lambda record: record.get("createdAt", ""), reverse=True)


def write_gallery(root, bridge):
    records = sample_records(root, bridge)
    labels = {entry["tag"]: entry["name"] for provider in PROVIDERS
              for entries in catalog(bridge, provider)["controls"].values() for entry in entries}
    rows = []
    for record in records:
        controls = " / ".join(
            labels.get(tag, tag) for group in GROUPS
            for tag in record.get("controls", {}).get(group, [])
        ) or "\u9ed8\u8ba4\u8868\u8fbe"
        name = record.get("voiceName", record["voice"])
        provider_name = PROVIDERS.get(record["provider"], {}).get("name", record["provider"])
        searchable = " ".join((name, record["voice"], controls,
                               record["text"], record.get("instructions", "")))
        esc = lambda value: html.escape(str(value), quote=True)
        rows.append(
            f'<tr data-search="{esc(searchable)}" data-voice="{esc(name)}">'
            f'<td><strong>{esc(provider_name)} / {esc(name)}</strong><small>{esc(record["voice"])}</small></td>'
            f'<td>{esc(controls)}<small>{esc(record["speed"])}x / Take {esc(record["take"])}'
            f' / 段后停顿 {esc(record.get("pause_after", 0))} 秒</small>'
            f'<small>{esc(record.get("instructions", ""))}</small></td>'
            f'<td>{esc(record["text"])}</td>'
            f'<td><audio controls preload="none" src="{record["fingerprint"]}/audio.wav"></audio>'
            f'<small>{record["durationSeconds"]:.2f}s / {esc(record["createdAt"][:10])}</small></td></tr>'
        )
    options = "".join(f'<option>{html.escape(name)}</option>'
                      for name in sorted({record.get("voiceName", record["voice"]) for record in records}))
    template = (SKILL_ROOT / "assets" / "sample-library.html").read_text(encoding="utf-8")
    result = template.replace("{{ROWS}}", "\n".join(rows)).replace("{{VOICES}}", options)
    result = result.replace("{{COUNT}}", str(len(records)))
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text(result, encoding="utf-8")
    return {"library": str(root), "gallery": str(root / "index.html"), "sampleCount": len(records)}


def preview(args, bridge):
    settings, voice, spec, fingerprint = preview_spec(args, bridge)
    root = library_path(args)
    folder = root / fingerprint
    record = cached_record(folder, fingerprint, bridge)
    result = {
        "voice": voice["name"], "voiceId": voice["id"], "cached": record is not None,
        "audio": str(folder / "audio.wav"), "metadata": str(folder / "sample.json"),
    }
    base_args = copy.copy(args)
    base_args.pause_after = 0
    base_cached = None
    if spec.get("pause_after") and record is None:
        base_fingerprint = preview_spec(base_args, bridge)[3]
        base_cached = cached_record(root / base_fingerprint, base_fingerprint, bridge)
    if args.dry_run:
        return {**result, "spec": spec,
                "modelRequest": model_inputs.request_view(spec["provider"], settings, scene_for_spec(spec), spec["requestText"], bridge),
                "localProcessing": {"pause_after": spec.get("pause_after", 0), "export": "mono PCM16 WAV 24000Hz"},
                "networkRequestsMade": 0,
                "wouldMakeRequests": 0 if record or base_cached else 1}
    requests = 0
    if record is None:
        folder.mkdir(parents=True, exist_ok=True)
        lock = folder / "generating.lock"
        try:
            with lock.open("x", encoding="utf-8") as handle:
                handle.write(datetime.now(timezone.utc).isoformat())
        except FileExistsError:
            raise bridge.BridgeError("This sample is already generating; inspect its lock before another paid call.") from None
        try:
            # Another process may have completed just before we acquired the lock.
            record = cached_record(folder, fingerprint, bridge)
            if record is not None:
                result["cached"] = True
            else:
                scene = scene_for_spec(spec)
                provider_audio = None
                if spec.get("pause_after"):
                    base = preview(base_args, bridge)
                    requests = base["networkRequestsMade"]
                    pcm = bridge.read_pcm(Path(base["audio"]))
                    base_meta = bridge.read_json(base["metadata"])
                    words = base_meta.get("words", [])
                    if base_meta.get("providerAudio"):
                        provider_audio = base_meta["providerAudio"]
                        (folder / provider_audio["file"]).write_bytes(
                            (Path(base["audio"]).parent / provider_audio["file"]).read_bytes())
                else:
                    model_inputs.preflight(spec["provider"], spec.get("model_params", {}), bridge)
                    key = bridge.get_key(settings)
                    pcm = bridge.synthesize_chunk(spec["provider"], settings, scene, spec["requestText"], key)
                    requests = 1
                    words = getattr(pcm, "words", [])
                    if getattr(pcm, "original", None) is not None and spec.get("model_params"):
                        original = folder / f"provider-audio.{pcm.extension}"
                        original.write_bytes(pcm.original)
                        provider_audio = {"file": original.name, "sha256": bridge.digest_file(original)}
                if not pcm or len(pcm) % 2:
                    raise bridge.BridgeError("Provider returned empty or malformed preview audio.")
                pcm += b"\x00\x00" * round(spec.get("pause_after", 0) * bridge.RATE)
                audio = folder / "audio.wav"
                audio.write_bytes(bridge.wav_bytes(pcm))
                bridge.read_pcm(audio)
                record = {
                    **spec, "voiceName": voice["name"], "fingerprint": fingerprint,
                    "durationSeconds": len(pcm) / 2 / bridge.RATE,
                    "sha256": bridge.digest_file(audio),
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                    "modelRequest": model_inputs.request_view(spec["provider"], settings, scene, spec["requestText"], bridge),
                    "words": words, "wordTimingSource": "provider" if words else None,
                }
                if provider_audio:
                    record["providerAudio"] = provider_audio
                bridge.atomic_json(folder / "sample.json", record)
        finally:
            lock.unlink(missing_ok=True)
    return {**result, **write_gallery(root, bridge),
            "durationSeconds": record["durationSeconds"],
            "networkRequestsMade": requests}


def add_commands(commands):
    listing = commands.add_parser("catalog", help="Browse saved official voices and controls, offline.")
    listing.add_argument("--provider", choices=tuple(PROVIDERS), default="doubao")
    listing.add_argument("--kind", choices=("all", "voices", *GROUPS), default="voices")
    listing.add_argument("--search", default="")
    sample = commands.add_parser("preview", help="Generate or reuse one short audition.")
    sample.add_argument("--provider", choices=tuple(PROVIDERS), default="doubao")
    sample.add_argument("--voice", help="Exact official voice name or ID.")
    sample.add_argument("--speed", type=float, default=1)
    sample.add_argument("--pause-after", type=float, default=0, help="Append 0-60 seconds of local silence.")
    for group in GROUPS:
        sample.add_argument(f"--{group}", default="", help="Official Chinese name or English tag; comma-separated.")
    sample.add_argument("--instructions", default="")
    sample.add_argument("--input-mode", choices=("text", "ssml"), default="text")
    model_group = sample.add_mutually_exclusive_group()
    model_group.add_argument("--model-params", help="Official model parameter JSON object.")
    model_group.add_argument("--model-params-file", help="UTF-8 JSON with official model parameters.")
    source = sample.add_mutually_exclusive_group()
    source.add_argument("--text")
    source.add_argument("--text-file")
    sample.add_argument("--vocal-position", choices=("start", "end"), default="end")
    sample.add_argument("--take", default="1", help="Use another label to request a separate, paid take.")
    sample.add_argument("--dry-run", action="store_true")
    sample.add_argument("--library", help="Optional sample library directory.")
    samples = commands.add_parser("samples", help="List saved auditions and rebuild their offline player page.")
    samples.add_argument("--library")


def run(args, bridge):
    if args.command == "preview":
        return preview(args, bridge)
    if args.command == "samples":
        return {**write_gallery(library_path(args), bridge), "networkRequestsMade": 0}
    data = catalog(bridge, args.provider)
    query = args.search.casefold()
    result = {
        "model": data["model"], "checkedOn": data["checkedOn"], "sources": data["sources"],
        "networkRequestsMade": 0,
    }
    if args.kind in ("all", "voices"):
        result["voices"] = [item for item in data["voices"]
                            if query in json.dumps(item, ensure_ascii=False).casefold()]
    for group in GROUPS:
        if args.kind in ("all", group):
            result[group] = [item for item in data["controls"][group]
                             if query in json.dumps(item, ensure_ascii=False).casefold()]
    return result
