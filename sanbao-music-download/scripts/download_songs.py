#!/usr/bin/env python3
"""Download exact titles, validate complete audio, and preserve source bytes."""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata

AUDIO_EXTS = {".mp3", ".flac", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".wma"}
DEFAULT_SOURCES = ["NeteaseMusicClient", "QQMusicClient", "KuwoMusicClient"]
VERSION = re.compile(
    r"\([^()]*(?:live|cover|piano|instrumental|remix|钢琴|纯音乐|伴奏|翻唱|现场|女声|男声|完整版|原版|版)[^()]*\)", re.I)
EXCERPT = re.compile(r"片段|铃声|试听|高潮|串烧|短版|excerpt|ringtone|snippet", re.I)
COMMIT_LOCK = threading.Lock()
CREATE_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def title_key(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().strip()
    return "".join(c for c in VERSION.sub("", text) if c.isalnum())


def title_matches(requested, candidate):
    return bool(title_key(requested)) and title_key(requested) == title_key(candidate) and not EXCERPT.search(candidate)


def filename_titles(path):
    stem = re.sub(r"_版本\d+$", "", path.stem)
    candidates = [stem, *re.split(r"\s*-\s*", stem)]
    for candidate in list(candidates):
        if match := re.match(r"^([\u3400-\u9fff]+)\s+", candidate):
            candidates.append(match[1])
    return candidates


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,codec_type,duration",
         "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8",
        check=True, timeout=25, creationflags=CREATE_FLAGS)
    data = json.loads(result.stdout)
    audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not audio:
        raise ValueError("No readable audio stream")
    duration = float(data.get("format", {}).get("duration") or audio[0].get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid audio duration")
    return duration


def validate_audio(path, expected):
    if not expected or expected <= 0:
        raise ValueError("No independent full-track duration")
    duration = probe(path)
    if abs(duration - expected) > max(2.5, expected * .015):
        raise ValueError(f"Duration mismatch: source={expected:.2f}s, downloaded={duration:.2f}s")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", "0:a:0", "-f", "null", "-"],
        capture_output=True, check=True, timeout=90, creationflags=CREATE_FLAGS)
    return duration


def audio_digest(path):
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
         "-c:a", "copy", "-f", "hash", "-hash", "sha256", "-"],
        capture_output=True, text=True, check=True, timeout=30, creationflags=CREATE_FLAGS)
    match = re.fullmatch(r"SHA256=([a-f0-9]{64})\s*", result.stdout)
    if not match:
        raise ValueError("Cannot fingerprint audio packets")
    return match[1]


def library_index(out):
    index = {}
    for path in out.iterdir():
        if path.is_file() and path.suffix.lower() in AUDIO_EXTS:
            for name in filename_titles(path):
                index.setdefault(title_key(name), []).append(path)
    return index


def content_index(out):
    fingerprints = {}
    manifest = out / "整理清单.csv"
    if manifest.is_file():
        with manifest.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("处理") != "保留":
                    continue
                path = Path(row["整理后文件"])
                if path.parent.resolve() == out and path.is_file():
                    fingerprints[path] = {"fileHash": row["文件SHA256"], "audioHash": row["音频SHA256"]}
    for path in out.iterdir():
        if path.is_file() and path.suffix.lower() in AUDIO_EXTS and path not in fingerprints:
            fingerprints[path] = {"fileHash": digest(path), "audioHash": audio_digest(path)}
    return fingerprints


def raw_title(row):
    return next((str(row.get(k)) for k in ("name", "title", "songname", "SONGNAME", "songName") if row.get(k)), "")


def source_worker(title, source, folder):
    from musicdl import musicdl
    from musicdl.modules.utils import SongInfo
    from types import MethodType
    import requests

    folder.mkdir(parents=True, exist_ok=True)
    observations = {"seen": [], "exactResults": 0, "rejected": []}
    cfg = {source: {"work_dir": str(folder), "max_retries": 1, "disable_print": True,
                    "search_size_per_source": 8, "search_size_per_page": 8, "auto_set_proxies": False}}
    client = musicdl.MusicClient(music_sources=[source], init_music_clients_cfg=cfg)
    platform = client.music_clients[source]
    # Avoid unofficial parser services and encrypted-media adapters.
    platform._parsewiththirdpartapis = MethodType(lambda self, **kwargs: SongInfo(source=source), platform)
    if source == "QQMusicClient":
        platform.use_encrypted_endpoint = False
    if source == "NeteaseMusicClient":
        import musicdl.modules.sources.netease as netease
        netease.MUSIC_QUALITIES = ["lossless", "exhigh", "standard"]
    if source == "KuwoMusicClient":
        # Its nominal FLAC endpoint can return unreadable/encrypted packet data.
        # Request the ordinary MP3 file, without decrypting or transcoding it.
        platform.MUSIC_QUALITIES = [(320, "mp3")]
        type(platform).MUSIC_QUALITIES = [(320, "mp3")]
    original = platform._parsewithofficialapiv1

    def parse_exact(self, search_result, **kwargs):
        name = raw_title(search_result)
        observations["seen"].append(name)
        if not title_matches(title, name):
            return SongInfo(source=source)
        observations["exactResults"] += 1
        if source == "NeteaseMusicClient" and search_result.get("fee") in {1, 4}:
            observations["rejected"].append("subscription_or_purchase_required")
            return SongInfo(source=source)
        song = original(search_result=search_result, **kwargs)
        if source == "NeteaseMusicClient":
            song.duration_s = float(search_result.get("dt") or 0) / 1000
        elif source == "QQMusicClient":
            song.duration_s = float(search_result.get("interval") or 0)
        elif source == "KuwoMusicClient":
            song.duration_s = float(search_result.get("DURATION") or search_result.get("duration") or 0)
        download = getattr(song, "raw_data", {}).get("download", {})
        values = download.get("data", []) if isinstance(download, dict) else []
        for value in values if isinstance(values, list) else []:
            if isinstance(value, dict) and value.get("freeTrialInfo"):
                observations["rejected"].append("preview_only")
                return SongInfo(source=source)
        return song

    platform._parsewithofficialapiv1 = MethodType(parse_exact, platform)
    results = platform.search(keyword=title, num_threadings=1, request_overrides={"timeout": (5, 10)})
    errors = []
    for song in results[:3]:
        name = str(song.song_name or "")
        if not title_matches(title, name):
            continue
        expected = float(song.duration_s or 0)
        if expected <= 0 or song.protocol not in {None, "HTTP"}:
            errors.append("No full-duration metadata or unsupported transport")
            continue
        ext = "." + str(song.ext or "").lstrip(".").lower()
        if ext not in AUDIO_EXTS:
            errors.append("Encrypted or unsupported audio format")
            continue
        path = folder / ("audio" + ext)
        try:
            session = requests.Session()
            session.headers.update(song.default_download_headers or platform.default_download_headers or {})
            with session.get(song.download_url, stream=True, timeout=(8, 20)) as response:
                response.raise_for_status()
                if "text/html" in response.headers.get("Content-Type", ""):
                    raise ValueError("Download returned HTML")
                length = int(response.headers.get("Content-Length") or 0)
                with path.open("wb") as stream:
                    for chunk in response.iter_content(256 * 1024):
                        stream.write(chunk)
                if length and path.stat().st_size != length:
                    raise ValueError("Incomplete HTTP transfer")
            measured = validate_audio(path, expected)
            return {"status": "verified", "title": title, "matchedTitle": name,
                    "performer": song.singers or "", "source": source, "sourceId": str(song.identifier or ""),
                    "expectedSeconds": expected, "durationSeconds": measured, "stagedPath": str(path),
                    "fileHash": digest(path), "audioHash": audio_digest(path), "observations": observations}
        except Exception as error:
            detail = str(error)
            if isinstance(error, subprocess.CalledProcessError):
                detail = (error.stderr or b"").decode("utf-8", "replace")[:350]
            errors.append(type(error).__name__ + ": " + detail[:350])
    return {"status": "unresolved", "title": title, "source": source, "observations": observations, "errors": errors}


def safe_filename(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip().rstrip(". ")[:170] or "audio"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", type=Path)
    parser.add_argument("--out", type=Path, default=Path.cwd() / "music_output")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--sources", nargs="+", default=DEFAULT_SOURCES)
    parser.add_argument("--source-timeout", type=int, default=100)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--worker-title")
    parser.add_argument("--worker-source")
    parser.add_argument("--worker-result", type=Path)
    args = parser.parse_args()
    if args.worker_title:
        result_path = args.worker_result
        with (result_path.parent / "worker.log").open("w", encoding="utf-8") as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                try:
                    result = source_worker(args.worker_title, args.worker_source, result_path.parent)
                except Exception as error:
                    result = {"status": "unresolved", "source": args.worker_source,
                              "error": type(error).__name__ + ": " + str(error)[:300]}
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    if not args.list:
        parser.error("--list is required")
    titles = list(dict.fromkeys(line.strip() for line in args.list.read_text(encoding="utf-8-sig").splitlines()
                                if line.strip() and not line.lstrip().startswith("#")))
    if args.limit:
        titles = titles[:args.limit]
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = args.work.resolve() if args.work else Path(tempfile.mkdtemp(prefix="music-download-"))
    work.mkdir(parents=True, exist_ok=True)
    index, fingerprints, rows = library_index(out), content_index(out), {}
    report = work / "report.json"

    def persist():
        payload = {"output": str(out), "requested": len(titles),
                   "counts": {status: sum(row["status"] == status for row in rows.values())
                              for status in ("downloaded", "existing", "duplicate", "unresolved")},
                   "tracks": [rows[t] for t in titles if t in rows]}
        temporary = report.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, report)

    def task(number, title):
        for path in index.get(title_key(title), []):
            try:
                return {"title": title, "status": "existing", "path": str(path), "durationSeconds": probe(path),
                        "note": "Existing library file; not downloaded again"}
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
        attempts = []
        for source in args.sources:
            stage = work / f"{number:03d}" / source
            stage.mkdir(parents=True, exist_ok=True)
            result_path = stage / "result.json"
            command = [sys.executable, str(Path(__file__).resolve()), "--worker-title", title,
                       "--worker-source", source, "--worker-result", str(result_path)]
            try:
                subprocess.run(command, timeout=args.source_timeout, check=True, capture_output=True,
                               creationflags=CREATE_FLAGS, cwd=stage)
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except subprocess.TimeoutExpired:
                attempts.append({"source": source, "error": "Source time budget exceeded"})
                continue
            except Exception as error:
                attempts.append({"source": source, "error": type(error).__name__ + ": " + str(error)[:250]})
                continue
            if result["status"] != "verified":
                attempts.append(result)
                continue
            staged = Path(result.pop("stagedPath"))
            with COMMIT_LOCK:
                for path, fingerprint in fingerprints.items():
                    if result["fileHash"] != fingerprint["fileHash"] and result["audioHash"] != fingerprint["audioHash"]:
                        continue
                    if path.is_file() and digest(path) == fingerprint["fileHash"]:
                        return {**result, "status": "duplicate", "path": str(path), "attempts": attempts}
                base = safe_filename(result["matchedTitle"] + "-" + result["performer"])
                target, version = out / (base + staged.suffix), 1
                while target.exists():
                    version += 1
                    target = out / (base + f"_版本{version}" + staged.suffix)
                with staged.open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                if digest(target) != result["fileHash"]:
                    raise OSError("Final file checksum mismatch")
                fingerprints[target] = {"fileHash": result["fileHash"], "audioHash": result["audioHash"]}
            return {**result, "status": "downloaded", "path": str(target), "attempts": attempts}
        return {"title": title, "status": "unresolved", "attempts": attempts}

    print(json.dumps({"requested": len(titles), "work": str(work), "out": str(out)}, ensure_ascii=False), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(args.workers, 4))) as pool:
        futures = {pool.submit(task, n, title): title for n, title in enumerate(titles, 1)}
        for future in concurrent.futures.as_completed(futures):
            title = futures[future]
            try:
                row = future.result()
            except Exception as error:
                row = {"title": title, "status": "unresolved", "error": type(error).__name__ + ": " + str(error)[:250]}
            rows[title] = row
            persist()
            print(json.dumps({"completed": len(rows), "total": len(titles), "title": title,
                              "status": row["status"], "path": row.get("path")}, ensure_ascii=False), flush=True)
    final = json.loads(report.read_text(encoding="utf-8"))
    destination_report = out / "歌曲补齐报告.json"
    shutil.copyfile(report, destination_report)
    print(json.dumps({"counts": final["counts"], "report": str(destination_report)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
