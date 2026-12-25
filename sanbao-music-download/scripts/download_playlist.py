#!/usr/bin/env python3
"""Download a playlist URL (QQ / NetEase / Kuwo / …) via musicdl."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from musicdl import musicdl

SOURCE_HINTS = [
    (re.compile(r"y\.qq\.com|qq\.com"), "QQMusicClient"),
    (re.compile(r"music\.163\.com|163\.com"), "NeteaseMusicClient"),
    (re.compile(r"kuwo\.cn"), "KuwoMusicClient"),
    (re.compile(r"kugou\.com"), "KugouMusicClient"),
    (re.compile(r"music\.migu\.cn|migu\.cn"), "MiguMusicClient"),
]


def detect_source(url: str) -> str:
    for pattern, source in SOURCE_HINTS:
        if pattern.search(url):
            return source
    return "QQMusicClient"


def find_cookie_file(out: Path) -> Path | None:
    candidates = [
        out / "qq-cookies.txt",
        out.parent / "qq-cookies.txt",
        Path(os.environ.get("MUSIC_LIBRARY", "") or ".") / "qq-cookies.txt",
        Path.cwd() / "qq-cookies.txt",
    ]
    for c in candidates:
        if c.is_file() and c.stat().st_size > 0:
            return c
    return None


def load_cookies(path: Path | None) -> str | None:
    if not path:
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def build_client(source: str, work_dir: Path, cookies: str | None) -> musicdl.MusicClient:
    cfg: dict = {"work_dir": str(work_dir)}
    if cookies and source == "QQMusicClient":
        cfg["default_search_cookies"] = cookies
        cfg["default_download_cookies"] = cookies
        cfg["default_parse_cookies"] = cookies
        print("[ok] cookies loaded (values not printed)")
    elif source == "QQMusicClient":
        print(
            "[tip] cookies optional — only needed for VIP quality / hard playlists. "
            "Run extract_cookies.py or create qq-cookies.txt if downloads fail."
        )

    return musicdl.MusicClient(
        music_sources=[source],
        init_music_clients_cfg={source: cfg},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Download playlist for local import")
    parser.add_argument("url", help="Playlist share URL")
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=Path(os.environ.get("MUSIC_LIBRARY", "downloads")) / "from-playlists",
    )
    parser.add_argument("-m", "--source", default=None, help="Force client class name")
    parser.add_argument("--no-cookies", action="store_true",
                        help="Do not discover or read saved cookie files")
    args = parser.parse_args()

    url = args.url.strip()
    source = args.source or detect_source(url)
    out: Path = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    cookies = None
    if not args.no_cookies:
        cookies = load_cookies(find_cookie_file(out))

    print(f"playlist: {url}")
    print(f"source:   {source}")
    print(f"out:      {out}")

    client = build_client(source, out, cookies)
    print("parsing playlist...")
    song_infos = client.parseplaylist(url)
    if not song_infos:
        print("no tracks parsed — check URL / share permission / optional cookies")
        return 1

    if isinstance(song_infos, dict):
        flat = []
        for items in song_infos.values():
            flat.extend(items or [])
        song_infos = flat

    print(f"tracks:   {len(song_infos)}")
    print("downloading (audio + .lrc when available)...")
    client.download(song_infos=song_infos)

    audio_exts = {".mp3", ".flac", ".m4a", ".ogg", ".wav", ".aac"}
    audio = [p for p in out.rglob("*") if p.suffix.lower() in audio_exts]
    lrc = list(out.rglob("*.lrc"))
    print(f"done. audio={len(audio)} lrc={len(lrc)}")
    print("Preserve originals; create converted import copies only when requested.")
    print(f"  raw download: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
