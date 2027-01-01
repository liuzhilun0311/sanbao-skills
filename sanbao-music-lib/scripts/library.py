"""Search local background-music and song libraries; copy audio by qualified ID."""

import argparse
from functools import lru_cache
from copy import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys


QUERY_GROUPS = [
    ("广告", "宣传", "推广", "产品介绍", "advertising", "commercial", "commercials"),
    ("口播", "旁白", "配音", "people talking", "verbal messages", "voiceover", "narration"),
    ("解说", "讲解", "explainer", "explainers"),
    ("积极", "励志", "鼓舞", "positive", "uplifting", "inspiring"),
    ("轻松", "放松", "relaxed", "relaxing", "chill"),
    ("欢快", "欢乐", "happy", "cheerful", "upbeat"),
    ("悬疑", "紧张", "suspense", "suspensful", "tension"),
    ("恐怖", "惊悚", "horror", "creepy", "spooky"),
    ("科技", "数码", "technology", "innovation"),
    ("温暖", "温柔", "warm", "gentle"),
]

@lru_cache(maxsize=1)
def library_config():
    config = Path(os.environ.get("SANBAO_MUSIC_CONFIG", str(Path(__file__).resolve().parents[1] / "config.json"))).expanduser()
    return json.loads(config.read_text(encoding="utf-8"))


def description_info(track):
    text = str(track.get("description") or "").strip()
    status = "missing" if not text else "title_only" if text.casefold() == track["title"].strip().casefold() else "available"
    return text, status


def contains(text, term):
    if re.fullmatch(r"[a-z0-9 ]+", term):
        return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) is not None
    return term in text


@lru_cache(maxsize=2)
def video_uses(library):
    path = Path(__file__).resolve().parents[1] / "references" / "video_uses.json"
    return json.loads(path.read_text(encoding="utf-8"))["libraries"][library]["uses"]


def usage_hints(track, library):
    description, status = description_info(track)
    hints = []
    for use in video_uses(library):
        matched = [term for term in use["sourceTerms"]
                   if status == "available" and contains(description.casefold(), term)]
        if matched or track["categorySlug"] in use["categories"]:
            hints.append({
                "key": use["key"], "name": use["name"],
                "basis": "source_description_keyword" if matched else "category_reference",
                "matchedTerms": matched,
            })
    return hints


def catalog(root):
    root = root.resolve(strict=True)
    index = root / "music_index.json"
    if index.is_file():
        tracks = json.loads(index.read_text(encoding="utf-8-sig"))
    else:
        text = (root / "index.html").read_text(encoding="utf-8-sig")
        marker = re.search(r"\bconst\s+TRACKS\s*=\s*", text)
        if marker is None:
            raise ValueError("Cannot find the embedded TRACKS JSON in index.html")
        tracks, _ = json.JSONDecoder().raw_decode(text, marker.end())
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("The music catalog is empty or invalid")
    lookup = {}
    for track in tracks:
        code = track["musicId"]
        if not re.fullmatch(r"[A-Z]\d{3,}", code):
            raise ValueError(f"Invalid current music ID: {code}")
        source = (root / track["relativePath"]).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"Audio path is outside the music library: {code}")
        if source.suffix.lower() not in {".mp3", ".ogg"}:
            raise ValueError(f"Unsupported audio format: {code}")
        track["_path"] = source
        for alias in [code, *track.get("legacyIds", [])]:
            normalized = alias.upper()
            if normalized in lookup:
                raise ValueError(f"Duplicate or ambiguous music ID: {alias}")
            lookup[normalized] = track
    return root, tracks, lookup


def record(track, root, library):
    code = track["musicId"]
    return {
        "library": library,
        "qualifiedId": f"{library}:{code}",
        "libraryRoot": str(root),
        "musicId": code,
        "legacyIds": track.get("legacyIds", []),
        "title": track["title"],
        "titleChinese": track.get("titleChinese", ""),
        "category": track["categoryChinese"],
        "categorySlug": track["categorySlug"],
        "style": track.get("styleChinese", track.get("style", "")),
        "scenes": track.get("targetChinese", track.get("target", "")),
        "durationSeconds": track["duration"],
        "path": str(track["_path"]),
        "exists": track["_path"].is_file(),
        "previewUrl": (root / "index.html").as_uri() + "#" + code,
        "recommendationBasis": track.get("recommendationBasis", ""),
        "sourceDescription": description_info(track)[0],
        "descriptionStatus": description_info(track)[1],
        "sourceUrl": track.get("source", ""),
        "sceneBasis": "category_or_previous_local_suggestion_not_single_track_review",
        "videoUses": usage_hints(track, library),
    }


def select(ids, contexts):
    selected, seen = [], set()
    for value in ids:
        library, separator, code = value.partition(":")
        if separator:
            if library not in contexts:
                raise ValueError(f"Library {library!r} is not selected")
            candidates = [(library, contexts[library], contexts[library][2].get(code.upper()))]
        else:
            candidates = [(name, context, context[2].get(value.upper()))
                          for name, context in contexts.items()]
        candidates = [(name, context, track) for name, context, track in candidates if track is not None]
        if not candidates:
            raise ValueError(f"Unknown music ID: {value}")
        if len(candidates) > 1:
            choices = ", ".join(f"{name}:{track['musicId']}" for name, _, track in candidates)
            raise ValueError(f"Ambiguous music ID: {value}; use a qualified ID: {choices}")
        name, context, track = candidates[0]
        identity = (name, track["musicId"])
        if identity not in seen:
            seen.add(identity)
            selected.append((name, context[0], track))
    return selected


def id_order(library, code):
    return (code,) if library == "bgm" else (int(code[1:]), code)


def search(tracks, args, root, library):
    requested_use = getattr(args, "use", None)
    use = next((item for item in video_uses(library) if requested_use in (item["key"], item["name"])), None) if requested_use else None
    if requested_use and use is None:
        raise ValueError(f"Unknown video use: {requested_use}; run uses to list options")
    categories = {value.casefold() for value in args.category}
    known = {
        value.casefold()
        for track in tracks
        for value in (track["musicId"][0], track["categorySlug"], track["categoryChinese"], track["category"])
    }
    unknown = categories - known
    if unknown:
        raise ValueError("Unknown categories: " + ", ".join(sorted(unknown)))
    query = args.query or (use["query"] if use else "")
    terms = list(dict.fromkeys(query.casefold().split()))
    concepts = []
    for term in terms:
        variants = next((list(group) for group in QUERY_GROUPS if term in group), [term])
        if variants not in concepts:
            concepts.append(variants)
    hits = []
    for track in tracks:
        values = {track["musicId"][0].casefold(), track["categorySlug"].casefold(),
                  track["categoryChinese"].casefold(), track["category"].casefold()}
        if categories and not categories.intersection(values):
            continue
        duration = float(track["duration"])
        if args.min_duration is not None and duration < args.min_duration:
            continue
        if args.max_duration is not None and duration > args.max_duration:
            continue
        if not track["_path"].is_file():
            continue
        description, status = description_info(track)
        fields = [
            ("id", " ".join([track["musicId"], *track.get("legacyIds", [])]).casefold(), 20),
            ("source_description", description.casefold() if status == "available" else "", 8),
            ("title", " ".join([track["title"], track.get("titleChinese", "")]).casefold(), 2),
            ("category_suggestion", " ".join([track.get("targetChinese", ""), track.get("styleChinese", ""),
                                            track.get("target", ""), track.get("style", ""), *sorted(values)]).casefold(), 1),
        ]
        matches = [
            {"basis": basis, "query": variants[0], "matched": next(term for term in variants if contains(text, term))}
            for variants in concepts for basis, text, _ in fields
            if any(contains(text, term) for term in variants)
        ]
        score = sum(weight for variants in concepts for _, text, weight in fields
                    if any(contains(text, term) for term in variants))
        if use:
            use_terms = [term for term in use["sourceTerms"] if status == "available" and contains(description.casefold(), term)]
            if use_terms:
                score += 8
                matches.append({"basis": "source_description", "query": use["name"], "matched": ", ".join(use_terms)})
            if track["categorySlug"] in use["categories"]:
                score += 1
                matches.append({"basis": "category_reference", "query": use["name"], "matched": track["categoryChinese"]})
        if (terms or use) and not score:
            continue
        hits.append((score, track, matches))
    hits.sort(key=lambda pair: (-pair[0], id_order(library, pair[1]["musicId"])))
    return {
        "totalMatches": len(hits),
        "rankingNote": "Public single-track descriptions take priority over category suggestions; score is keyword relevance, not listening quality.",
        "videoUse": {"key": use["key"], "name": use["name"], "note": use["note"]} if use else None,
        "tracks": [{**record(track, root, library), "keywordScore": score, "matchEvidence": matches}
                   for score, track, matches in hits[:args.limit]],
    }


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def output_directory(destination, roots):
    destination = destination.resolve()
    if any(destination.is_relative_to(root) for root in roots):
        raise ValueError("Choose an output directory outside the source music library")
    return destination


def copy_tracks(tracks, destination, roots):
    destination = output_directory(destination, roots)
    planned = []
    for library, root, track in tracks:
        source = track["_path"]
        if not source.is_file():
            raise FileNotFoundError(f"Missing audio for {track['musicId']}: {source}")
        filename = library + "-" + track["musicId"] + "-" + re.sub(r"^\d+-", "", source.name)
        target = destination / filename
        if target.is_symlink():
            raise ValueError(f"Destination is a symbolic link: {target}")
        reused = target.exists()
        if reused and (not target.is_file() or digest(source) != digest(target)):
            raise FileExistsError(f"Different file already exists: {target}")
        planned.append((library, root, track, source, target, reused))
    destination.mkdir(parents=True, exist_ok=True)
    results = []
    for library, root, track, source, target, reused in planned:
        if not reused:
            # Exclusive creation also prevents overwriting a file created after preflight.
            with source.open("rb") as input_stream, target.open("xb") as output_stream:
                shutil.copyfileobj(input_stream, output_stream)
            shutil.copystat(source, target)
            if digest(source) != digest(target):
                raise OSError(f"Audio copy verification failed: {target}")
        results.append({**record(track, root, library), "outputPath": str(target), "reused": reused})
    return {"tracks": results}


def nonnegative(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("Expected a finite nonnegative number")
    return number


def category_values(track):
    return {value.casefold() for value in
            (track["musicId"][0], track["categorySlug"], track["categoryChinese"], track["category"])}


def category_summary(tracks):
    groups = {}
    for track in tracks:
        group = groups.setdefault(track["categorySlug"], {
            "name": track["categoryChinese"], "slug": track["categorySlug"],
            "prefix": track["musicId"][0], "ids": [],
        })
        group["ids"].append(track["musicId"])
    for group in groups.values():
        codes = sorted(group.pop("ids"), key=lambda code: int(code[1:]))
        group.update(count=len(codes), firstId=codes[0], lastId=codes[-1])
    return {"totalTracks": len(tracks), "categories": list(groups.values())}


def search_libraries(contexts, args):
    categories = {value.casefold() for value in args.category}
    known = {value for _, tracks, _ in contexts.values() for track in tracks for value in category_values(track)}
    if categories - known:
        raise ValueError("Unknown categories: " + ", ".join(sorted(categories - known)))
    if args.use and not any(args.use in (use["key"], use["name"])
                            for name in contexts for use in video_uses(name)):
        raise ValueError(f"Unknown video use: {args.use}; run uses to list options")
    results, scopes = [], []
    total = 0
    for name, (root, tracks, _) in contexts.items():
        known_here = {value for track in tracks for value in category_values(track)}
        selected_categories = categories & known_here
        if categories and not selected_categories:
            continue
        if args.use and not any(args.use in (use["key"], use["name"]) for use in video_uses(name)):
            continue
        local_args = copy(args)
        local_args.category = sorted(selected_categories)
        result = search(tracks, local_args, root, name)
        total += result["totalMatches"]
        results.extend(result["tracks"])
        scopes.append({"library": name, "totalMatches": result["totalMatches"], "videoUse": result["videoUse"]})
    results.sort(key=lambda item: (-item["keywordScore"], item["library"], id_order(item["library"], item["musicId"])))
    return {
        "totalMatches": total,
        "libraries": scopes,
        "rankingNote": "Scores measure keyword relevance, not listening quality; categories and uses are library-specific.",
        "tracks": results[:args.limit],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    config = library_config()
    parser.add_argument("--library", choices=["all", "bgm", "music"], default=config.get("default_library", "all"))
    parser.add_argument("--root", type=Path, help="Override the root of one explicitly selected library")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("categories", help="List actual categories and ID ranges")
    commands.add_parser("uses", help="List flexible video-use references")
    inventory_parser = commands.add_parser("inventory", help="Summarize or save existing public track information")
    inventory_parser.add_argument("--dest", type=Path)
    search_parser = commands.add_parser("search", help="Rank matches by catalog keywords")
    search_parser.add_argument("--query", default="")
    search_parser.add_argument("--use", help="Video-use key or Chinese name; a soft reference, not a category filter")
    search_parser.add_argument("--category", action="append", default=[])
    search_parser.add_argument("--limit", type=int, default=8)
    search_parser.add_argument("--min-duration", type=nonnegative)
    search_parser.add_argument("--max-duration", type=nonnegative)
    get_parser = commands.add_parser("get", help="Resolve current or legacy IDs")
    get_parser.add_argument("ids", nargs="+")
    copy_parser = commands.add_parser("copy", help="Copy selected audio without changing the library")
    copy_parser.add_argument("ids", nargs="+")
    copy_parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.root is not None and args.library == "all":
        parser.error("--root requires --library bgm or --library music")
    if args.command == "search":
        if args.limit < 1:
            parser.error("--limit must be positive")
        if args.min_duration is not None and args.max_duration is not None and args.min_duration > args.max_duration:
            parser.error("--min-duration must not exceed --max-duration")
    selected_names = ["bgm", "music"] if args.library == "all" else [args.library]
    roots = [Path(value["root"]).expanduser().resolve() for value in config["libraries"].values() if value.get("root")]
    if args.root is not None:
        roots.append(args.root.resolve())
    if args.command == "uses":
        result = {"libraries": [{"library": name, "uses": video_uses(name)} for name in selected_names]}
    else:
        if args.root is None:
            missing = [name for name in selected_names if not config["libraries"][name].get("root")]
            if missing:
                raise ValueError("Configure library roots in config.json or SANBAO_MUSIC_CONFIG, or select --library and --root: " + ", ".join(missing))
        contexts = {name: catalog(args.root if args.root is not None else Path(config["libraries"][name]["root"]).expanduser())
                    for name in selected_names}
        if args.command == "categories":
            result = {"libraries": [{"library": name, **category_summary(tracks)}
                                     for name, (_, tracks, _) in contexts.items()]}
            result["totalTracks"] = sum(item["totalTracks"] for item in result["libraries"])
        elif args.command == "inventory":
            result = {
                "totalTracks": sum(len(tracks) for _, tracks, _ in contexts.values()),
                "libraries": [{"library": name, "totalTracks": len(tracks), "publicDescriptions": {
                    status: sum(description_info(track)[1] == status for track in tracks)
                    for status in ("available", "title_only", "missing")}}
                    for name, (_, tracks, _) in contexts.items()],
                "basis": "Existing local catalog information; not newly fetched or audio-analyzed.",
                "audioAnalysis": False,
            }
            if args.dest:
                destination = output_directory(args.dest, roots)
                destination.parent.mkdir(parents=True, exist_ok=True)
                payload = {**result, "tracks": [record(track, root, name)
                           for name, (root, tracks, _) in contexts.items() for track in tracks]}
                destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                result["savedTo"] = str(destination)
        elif args.command == "search":
            result = search_libraries(contexts, args)
        elif args.command == "get":
            result = {"tracks": [record(track, root, name) for name, root, track in select(args.ids, contexts)]}
        else:
            result = copy_tracks(select(args.ids, contexts), args.dest, roots)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
