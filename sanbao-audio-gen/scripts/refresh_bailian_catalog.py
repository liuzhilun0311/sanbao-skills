"""Refresh only the configured-generation Bailian Flash voice catalogue."""

from datetime import date
from pathlib import Path
import re
import urllib.request

from refresh_doubao_catalog import Tables
from voice_bridge import BridgeError, atomic_json


URL = "https://help.aliyun.com/zh/model-studio/qwen-audio-tts-voice-list"
MODEL = "qwen-audio-3.1-tts-flash"


class ModelTables(Tables):
    def __init__(self):
        super().__init__()
        self.heading = None
        self.heading_tag = None
        self.active = False

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3"):
            self.heading = []
            self.heading_tag = tag
        if self.active:
            super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.active:
            super().handle_data(data)

    def handle_endtag(self, tag):
        if tag == self.heading_tag and self.heading is not None:
            self.active = tag == "h3" and "".join(self.heading).strip() == MODEL
            self.heading = None
            self.heading_tag = None
        if self.active:
            super().handle_endtag(tag)


def build_voices(rows):
    voices = {}
    headings = []
    for row in rows:
        if "音色信息" in row:
            headings = row
            continue
        joined = " ".join(row)
        match = re.search(r"voice\s*参数[：:]?\s*([A-Za-z0-9_.-]+)", joined)
        name = re.search(r"(?:音色名称|名称)[：:]\s*(.+?)(?:本地名称|voice)", joined)
        if not match or not name:
            continue
        fields = dict(zip(headings, row))
        identifier = match[1]
        # Official tables sometimes omit a literal colon after "voice 参数".
        voices[identifier] = {
            "id": identifier, "name": name[1].strip(), "aliases": [],
            "language": fields.get("语种", fields.get("口音", "")),
            "gender": fields.get("性别", ""),
            "scenes": re.split("[、，]", fields["适用场景"]) if fields.get("适用场景") else ["系统音色"],
            "capabilities": " ".join(fields.get(key, "") for key in ("声线特质", "特性支持")),
            "instructionSupported": not bool(re.search(r"指令控制\s*[:：]\s*不支持", joined)),
        }
    return list(voices.values())


def main():
    parser = ModelTables()
    with urllib.request.urlopen(URL, timeout=45) as response:
        parser.feed(response.read().decode("utf-8"))
    voices = build_voices(parser.rows)
    if "longanhuan_v3.1" not in {voice["id"] for voice in voices} or len(voices) < 10:
        raise BridgeError("Bailian voice table layout changed; inspect before replacing.")
    target = Path(__file__).resolve().parents[1] / "references" / "bailian-3.1-catalog.json"
    atomic_json(target, {
        "schemaVersion": 1, "model": MODEL, "checkedOn": date.today().isoformat(),
        "sources": {"voices": URL}, "voices": voices,
        "controls": {key: [] for key in ("emotion", "delivery", "rhythm", "pitch", "volume", "vocal")},
    })
    print(f"Saved {len(voices)} Bailian voices to {target}")


if __name__ == "__main__":
    main()
