"""Refresh the local Doubao 3.0 catalogue from public official documentation."""

from datetime import date
from html.parser import HTMLParser
import re
import urllib.request

from voice_bridge import BridgeError, atomic_json
from pathlib import Path


VOICE_URL = "https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1"
TAG_URL = "https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices"


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(re.sub(r"[\s\u200b]+", " ", "".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def fetch_tables(url):
    with urllib.request.urlopen(url, timeout=45) as response:
        parser = Tables()
        parser.feed(response.read().decode("utf-8"))
    return parser.rows


def build_catalog(voice_rows, tag_rows):
    voices = {}
    for row in voice_rows:
        if len(row) < 5 or not re.fullmatch(r"multi_[A-Za-z0-9_-]+", row[2]):
            continue
        name = re.sub(r"\s*3\.0$", "", row[1]).strip()
        voice = voices.setdefault(row[2], {
            "id": row[2], "name": name, "aliases": [],
            "language": row[3], "scenes": [], "capabilities": row[4],
        })
        if name != voice["name"] and name not in voice["aliases"]:
            voice["aliases"].append(name)
        if row[0] not in voice["scenes"]:
            voice["scenes"].append(row[0])
    groups = {name: [] for name in ("emotion", "delivery", "rhythm", "pitch", "volume", "vocal")}
    delivery = {
        "laughing", "crying", "thoughtful", "hurried", "stammering", "whispering",
        "soft", "shouting", "muttering", "weak", "tired", "in pain", "panting", "trembling",
    }
    seen = set()
    for row in tag_rows:
        # The first table contains the bilingual, canonical 54 + 28 labels.
        if len(row) < 2 or not ("54" in row[0] or "28" in row[0]):
            continue
        for name, token in re.findall(r"【([^】]+)】\s*\[([^\]]+)\]", row[1]):
            if token in seen:
                continue
            seen.add(token)
            group = (
                "vocal" if "28" in row[0] else
                "pitch" if "pitch" in token else
                "rhythm" if token in ("very slow", "slow", "fast", "very fast") else
                "volume" if token in ("very quiet", "quiet", "loud", "very loud") else
                "delivery" if token in delivery else "emotion"
            )
            groups[group].append({"name": name, "tag": token})
    if len(voices) < 20 or len(seen) != 82 or len(groups["vocal"]) != 28:
        raise BridgeError("Official catalogue layout or tag counts changed; inspect before replacing.")
    return {
        "schemaVersion": 1, "model": "doubao-seed-tts-3.0",
        "checkedOn": date.today().isoformat(),
        "sources": {"voices": VOICE_URL, "tags": TAG_URL},
        "voices": list(voices.values()), "controls": groups,
    }


def main():
    catalog = build_catalog(fetch_tables(VOICE_URL), fetch_tables(TAG_URL))
    target = Path(__file__).resolve().parents[1] / "references" / "doubao-3-catalog.json"
    atomic_json(target, catalog)
    write_reference(target.with_suffix(".md"), catalog)
    print(f"Saved {len(catalog['voices'])} voices and 82 tags to {target}")


def write_reference(target, catalog):
    headings = {
        "emotion": "情绪", "delivery": "说话方式与发声状态",
        "rhythm": "节奏", "pitch": "音高", "volume": "音量",
        "vocal": "独立人声（副语言）",
    }
    lines = [
        "# 豆包 3.0 音色与声音控制目录", "",
        f"核对日期：{catalog['checkedOn']}。由官方文档生成，本地离线可查。", "",
        f"- 音色来源：{VOICE_URL}", f"- 标签来源：{TAG_URL}", "",
        "## 使用区别", "",
        "音色决定基础声音身份；情绪、说话方式、节奏、音高和音量是控制标签，"
        "作用于后面的文字。独立人声在指定位置插入真实笑声、叹气等声音，"
        "不应再添加重复拟声词。标签用官方英文方括号格式，中文名仅用于选择。",
        "",
        "54 个控制标签 + 28 个独立人声标签适用于官方单向流式文本模式，"
        "不是双向 WebSocket 或 SSML 模式的通用清单。试听命令自动处理标签并开启"
        " Markdown 过滤，元数据分别保存干净文案和实际请求文本。",
        "",
        "数值 `--speed` 控制 0.5–2.0 倍速；节奏标签表达表演方式，不承诺精确时长。"
        "同一组合不要叠加相反的标签；微调可用自然语言 `--instructions`。"
        "实际效果随音色和文本而变，目录不代表账号对所有音色都已获授权。",
        "",
        "## 全部音色", "",
        f"按官方 voice ID 去重，共 {len(catalog['voices'])} 个。"
        "选择时可使用中文名、英文名或完整 ID；名称重名时使用 ID。",
        "",
        "| 音色 | 场景 | 语种 / 方言 | Voice ID |",
        "|---|---|---|---|",
    ]
    for voice in catalog["voices"]:
        lines.append(
            f'| {voice["name"]} | {"、".join(voice["scenes"])} | '
            f'{voice["language"]} | `{voice["id"]}` |'
        )
    for group, heading in headings.items():
        entries = catalog["controls"][group]
        lines += ["", f"## {heading}（{len(entries)}）", "",
                  "| 中文选择名 | 官方标签 |", "|---|---|"]
        lines += [f'| {entry["name"]} | `[{entry["tag"]}]` |' for entry in entries]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
