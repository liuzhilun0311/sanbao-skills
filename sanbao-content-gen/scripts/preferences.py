"""Read and update one private Markdown preferences file without external dependencies."""

import argparse
import json
from pathlib import Path
import tempfile


FIELDS = frozenset((
    "preset", "type", "density", "style", "palette", "language", "aspect_ratio",
    "references", "reference_usage", "watermark.enabled", "watermark.content",
    "watermark.position", "model", "resolution", "quality", "background",
    "output_format", "output_compression", "moderation", "variants_per_image",
    "generation_batch_size", "show_cost", "limit", "output_dir",
    "article_action", "existing_images",
))
ENUMS = {
    "density": {"rich", "balanced", "minimal", "per-section"},
    "model": {"gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2"},
    "resolution": {"1k", "2k", "4k"},
    "quality": {"auto", "low", "medium", "high", "xhigh", "max"},
    "background": {"design", "auto", "opaque", "transparent"},
    "output_format": {"png", "jpeg", "webp"},
    "moderation": {"auto", "low"},
    "references": {"none", "attachments", "provide"},
    "reference_usage": {"direct", "style", "palette"},
    "limit": {"teaching", "image-count", "budget"},
    "output_dir": {"imgs", "same-directory", "illustrations", "custom"},
    "article_action": {"new-copy", "custom-copy"},
    "existing_images": {"reuse", "new-version", "skip"},
}
BOOLEAN_FIELDS = {"show_cost", "watermark.enabled"}
NULLABLE_FIELDS = {"background", "output_format", "output_compression", "moderation"}
INTEGER_FIELDS = {
    "generation_batch_size": (1, 8),
    "variants_per_image": (1, None),
    "output_compression": (0, 100),
}
MARKER = "```json\n"


def empty_preferences():
    return {
        "version": 1, "defaults": {},
        "learning": {"enabled": True, "threshold": 3},
        "tracked_defaults": {}, "history": {}, "recorded_tasks": [],
    }


def validate_choices(choices):
    if not isinstance(choices, dict) or set(choices) - FIELDS:
        raise ValueError("Choices must contain only supported preference fields")
    for key, value in choices.items():
        if value is None and key in NULLABLE_FIELDS:
            continue
        if key in BOOLEAN_FIELDS:
            valid = type(value) is bool
        elif key in INTEGER_FIELDS:
            low, high = INTEGER_FIELDS[key]
            valid = type(value) is int and value >= low and (high is None or value <= high)
        elif key in ENUMS:
            valid = isinstance(value, str) and value in ENUMS[key]
        else:
            valid = isinstance(value, str) and 0 < len(value) <= 300
        if not valid:
            raise ValueError(f"Invalid preference value: {key}")


def validate(data):
    expected = set(empty_preferences())
    if not isinstance(data, dict) or set(data) != expected or data["version"] != 1:
        raise ValueError("Unsupported preference structure or version")
    validate_choices(data["defaults"])
    validate_choices(data["tracked_defaults"])
    learning = data["learning"]
    if (not isinstance(learning, dict) or set(learning) != {"enabled", "threshold"}
            or type(learning["enabled"]) is not bool
            or type(learning["threshold"]) is not int
            or not 3 <= learning["threshold"] <= 100):
        raise ValueError("Learning requires enabled=true/false and threshold between 3 and 100")
    tasks = data["recorded_tasks"]
    if (not isinstance(tasks, list)
            or any(not isinstance(task, str) or not 1 <= len(task) <= 100 for task in tasks)
            or len(tasks) != len(set(tasks))):
        raise ValueError("Invalid recorded task IDs")
    history = data["history"]
    if not isinstance(history, dict) or set(history) - FIELDS:
        raise ValueError("Invalid history fields")
    for key, records in history.items():
        if not isinstance(records, list):
            raise ValueError("Invalid preference history")
        previous = -1
        for record in records:
            if not isinstance(record, dict) or set(record) != {"task", "value"}:
                raise ValueError("Invalid preference record")
            if record["task"] not in tasks:
                raise ValueError("History task is not recorded")
            index = tasks.index(record["task"])
            if index <= previous:
                raise ValueError("History tasks must be distinct and ordered")
            previous = index
            validate_choices({key: record["value"]})


def read_document(path):
    if path.is_symlink():
        raise ValueError("Preferences must not be a symbolic link")
    if not path.exists():
        return None, "# Default settings\n\n", "\n", empty_preferences()
    original = path.read_bytes()
    text = original.decode("utf-8-sig").replace("\r\n", "\n")
    if text.count(MARKER) != 1:
        raise ValueError("extend.md must contain exactly one JSON block")
    before, block = text.split(MARKER, 1)
    content, separator, after = block.partition("\n```")
    if not separator:
        raise ValueError("Unclosed preference JSON block")
    try:
        data = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError("Invalid preference JSON; file left unchanged") from error
    validate(data)
    return original, before, after, data


def load_preferences(path):
    return read_document(Path(path))[3]


def record_choices(path, task, choices):
    path = Path(path)
    validate_choices(choices)
    if not isinstance(task, str) or not 1 <= len(task) <= 100:
        raise ValueError("Use a stable non-sensitive task ID of 1 to 100 characters")
    original, before, after, data = read_document(path)
    result = {"recorded": False, "duplicate": False, "initialized": {}, "promoted": {}}
    if not choices:
        return result
    if task in data["recorded_tasks"]:
        result["duplicate"] = True
        return result
    defaults = data["defaults"]
    tracked = data["tracked_defaults"]
    history = data["history"]
    for key in set(defaults) | set(tracked):
        if (key in defaults) != (key in tracked) or defaults.get(key) != tracked.get(key):
            history.pop(key, None)
    threshold = data["learning"]["threshold"]
    if not data["learning"]["enabled"]:
        history.clear()
    data["recorded_tasks"].append(task)
    for key, value in choices.items():
        if key not in defaults:
            defaults[key] = value
            result["initialized"][key] = value
        if not data["learning"]["enabled"]:
            history.pop(key, None)
            continue
        records = history.setdefault(key, [])
        records.append({"task": task, "value": value})
        history[key] = records[-threshold:]
        if (len(history[key]) == threshold
                and all(record["value"] == value for record in history[key])
                and defaults[key] != value):
            result["promoted"][key] = {"old": defaults[key], "new": value}
            defaults[key] = value
    data["tracked_defaults"] = defaults.copy()
    validate(data)
    document = before + MARKER + json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n```" + after
    path.parent.mkdir(parents=True, exist_ok=True)
    # Check for an intervening manual edit before replacing the file.
    if (path.read_bytes() if path.exists() else None) != original:
        raise ValueError("Preferences changed during update; reload before retrying")
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(document.encode("utf-8"))
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    result["recorded"] = True
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parent.parent / "extend.md")
    parser.add_argument("--task")
    parser.add_argument("--answers", type=Path, help="JSON object of explicit, finalized preference answers")
    args = parser.parse_args()
    if bool(args.task) != bool(args.answers):
        parser.error("--task and --answers must be provided together")
    try:
        if args.answers:
            answers = json.loads(args.answers.read_text(encoding="utf-8-sig"))
            output = record_choices(args.file, args.task, answers)
        else:
            data = load_preferences(args.file)
            output = {"defaults": data["defaults"], "learning": data["learning"]}
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
