#!/usr/bin/env python3
"""Re-encode library to compact MP3 + copy sidecar .lrc for player import."""

from __future__ import annotations

import argparse
import concurrent.futures
import shutil
import subprocess
import sys
from pathlib import Path

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".ogg", ".wav", ".aac", ".aiff", ".alac"}


def convert_one(src: Path, dest: Path, bitrate: str) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 50_000:
        status = "skip"
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-map",
            "0:a:0",
            "-c:a",
            "libmp3lame",
            "-b:a",
            bitrate,
            "-ar",
            "44100",
            "-ac",
            "2",
            "-map_metadata",
            "0",
            "-id3v2_version",
            "3",
            str(dest),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not dest.exists():
            return f"FAIL {src}: {r.stderr[-300:]}"
        status = "ok"

    lrc_src = src.with_suffix(".lrc")
    lrc_dst = dest.with_suffix(".lrc")
    if lrc_src.is_file():
        shutil.copy2(lrc_src, lrc_dst)
    return f"{status} {src.name}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Compact audio for local player import")
    parser.add_argument("--src", type=Path, required=True, help="Downloaded library root")
    parser.add_argument("--out", type=Path, required=True, help="Import-ready output folder")
    parser.add_argument("--bitrate", default="192k", help="MP3 bitrate (default 192k)")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--flat",
        action="store_true",
        default=True,
        help="Write all files into out/ (default). Disambiguate collisions by parent name.",
    )
    parser.add_argument("--no-flat", action="store_false", dest="flat")
    args = parser.parse_args()

    src: Path = args.src.expanduser().resolve()
    out: Path = args.out.expanduser().resolve()
    if not src.is_dir():
        print(f"src not found: {src}")
        return 1
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found on PATH")
        return 1

    files = sorted(p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_EXTS)
    if not files:
        print(f"no audio under {src}")
        return 1

    out.mkdir(parents=True, exist_ok=True)
    jobs: list[tuple[Path, Path]] = []
    used_names: set[str] = set()

    for f in files:
        if args.flat:
            name = f"{f.stem}.mp3"
            if name in used_names:
                # avoid overwrite when stems collide across folders
                name = f"{f.parent.name} - {f.stem}.mp3"
            used_names.add(name)
            dest = out / name
        else:
            rel = f.relative_to(src)
            dest = (out / rel).with_suffix(".mp3")
        jobs.append((f, dest))

    ok = fail = 0
    print(f"src={src}")
    print(f"out={out}")
    print(f"tracks={len(jobs)} bitrate={args.bitrate}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = [ex.submit(convert_one, s, d, args.bitrate) for s, d in jobs]
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            result = fut.result()
            if result.startswith("FAIL"):
                fail += 1
                print(result)
            else:
                ok += 1
            if i % 20 == 0:
                print(f"progress {i}/{len(jobs)}")

    mp3s = list(out.rglob("*.mp3"))
    lrcs = list(out.rglob("*.lrc"))
    size = sum(p.stat().st_size for p in mp3s)
    print("==== done ====")
    print(f"ok={ok} fail={fail}")
    print(f"mp3={len(mp3s)} lrc={len(lrcs)} size_mb={size / 1024 / 1024:.1f}")
    print(f"IMPORT_PATH={out}")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
