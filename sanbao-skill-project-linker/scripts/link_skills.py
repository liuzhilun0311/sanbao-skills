"""Discover project skills and link selected sources into client directories."""

import argparse
import base64
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid
from urllib.parse import unquote


CLIENTS = {"agents": ".agents", "codex": ".codex", "claude": ".claude"}
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", ".cache", "skill-backups"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def is_link(p):
    s = p.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(
        getattr(s, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def exists(p):
    return os.path.lexists(p)


def within(p, parent):
    return p == parent or parent in p.parents


def skill_name(source):
    text = (source / "SKILL.md").read_text(encoding="utf-8-sig")
    front = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)", text, re.S)
    if not front:
        raise ValueError(f"Missing YAML frontmatter: {source}")
    matches = re.findall(r"^name:\s*([^\r\n]+)", front[1], re.M)
    if len(matches) != 1:
        raise ValueError(f"Expected one scalar name: {source}")
    name = matches[0].strip()
    if name.startswith(("'", '"')) and name[-1:] == name[0]:
        name = name[1:-1]
    if not NAME.fullmatch(name) or len(name) > 64:
        raise ValueError(f"Unsupported skill name {name!r}: {source}")
    return name, text


def references(source, text):
    paths = set()
    for raw in re.findall(r"\]\(([^)]+)\)", text):
        ref = raw.split("#", 1)[0]
        if not ref or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", ref):
            continue
        paths.add(source / unquote(ref))
    missing = sorted(str(p) for p in paths if not p.exists())
    if missing:
        raise ValueError("Missing local references: " + ", ".join(missing))
    return len(paths)


def scan(roots):
    results, errors = [], []
    for root in roots:
        root = Path(root).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"Scan root is not a directory: {root}")

        def on_error(error):
            errors.append(str(error))

        for current, dirs, files in os.walk(root, followlinks=False, onerror=on_error):
            current = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not is_link(current / d))
            if "SKILL.md" not in files:
                continue
            try:
                name, text = skill_name(current)
                results.append({"name": name, "source": str(current),
                                "entry_sha256": hashlib.sha256(text.encode()).hexdigest()})
            except (ValueError, OSError) as error:
                errors.append(str(error))
    return {"skills": results, "errors": errors}


def points_to(entry, source):
    return exists(entry) and is_link(entry) and entry.resolve() == source.resolve()


def make_link(entry, target):
    if os.name != "nt":
        entry.symlink_to(target, target_is_directory=True)
        return
    quote = lambda p: "'" + str(p).replace("'", "''") + "'"
    command = ("$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path "
               + quote(entry) + " -Target " + quote(target) + " | Out-Null")
    encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
    )
    if completed.returncode:
        detail = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
        raise RuntimeError(f"Junction creation exited {completed.returncode}: {detail}")


def resolve_backup_root(value=None, home=None):
    configured = value if value is not None else os.environ.get("SANBAO_SKILL_BACKUP_ROOT")
    if configured:
        root = Path(configured).expanduser()
    else:
        user_home = Path(home) if home is not None else Path.home()
        state = user_home / ("AppData/Local" if os.name == "nt" else ".local/state")
        root = state / "sanbao-skill-project-linker" / "backups"
    if not root.is_absolute():
        raise ValueError("Skill backup root must be an absolute path")
    return root.resolve()


def copy_backup_entry(source, destination):
    """Copy physical data and recreate links, without traversing link targets."""
    if exists(destination):
        raise FileExistsError(f"Backup entry already exists: {destination}")
    info = source.lstat()
    if is_link(source):
        target = source.resolve()
        if os.name == "nt" and not stat.S_ISLNK(info.st_mode):
            if getattr(info, "st_reparse_tag", None) != stat.IO_REPARSE_TAG_MOUNT_POINT:
                raise ValueError(f"Unsupported reparse point; original preserved: {source}")
            make_link(destination, target)
        else:
            destination.symlink_to(target, target_is_directory=bool(
                getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0)))
    elif stat.S_ISDIR(info.st_mode):
        destination.mkdir()
        for child in source.iterdir():
            copy_backup_entry(child, destination / child.name)
        shutil.copystat(source, destination, follow_symlinks=False)
    elif stat.S_ISREG(info.st_mode):
        shutil.copy2(source, destination, follow_symlinks=False)
    else:
        raise ValueError(f"Unsupported backup entry; original preserved: {source}")


def backup_snapshot(entry):
    if is_link(entry):
        return ("link", str(entry.resolve()))
    info = entry.lstat()
    if stat.S_ISDIR(info.st_mode):
        return ("directory", {child.name: backup_snapshot(child) for child in entry.iterdir()})
    if stat.S_ISREG(info.st_mode):
        with entry.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            return ("file", info.st_size, digest.hexdigest())
    raise ValueError(f"Unsupported backup entry; original preserved: {entry}")


def remove_backed_up_entry(entry):
    """Remove only a verified source tree; never descend into reparse points."""
    info = entry.lstat()
    if is_link(entry):
        if os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
            entry.rmdir()
        else:
            entry.unlink()
    elif stat.S_ISDIR(info.st_mode):
        for child in entry.iterdir():
            remove_backed_up_entry(child)
        entry.rmdir()
    elif stat.S_ISREG(info.st_mode):
        if getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_READONLY", 0):
            entry.chmod(info.st_mode | stat.S_IWRITE)
        entry.unlink()
    else:
        raise ValueError(f"Unsupported source entry; backup retained: {entry}")


def move_to_backup(entry, stored):
    if exists(stored):
        raise FileExistsError(f"Backup entry already exists: {stored}")
    if not is_link(entry) and within(stored.resolve(), entry.resolve()):
        raise ValueError(f"Backup cannot be inside its source: {stored}")
    try:
        entry.rename(stored)
        return "rename"
    except OSError as error:
        if error.errno != errno.EXDEV and getattr(error, "winerror", None) != 17:
            raise
    before = backup_snapshot(entry)
    copy_backup_entry(entry, stored)
    if backup_snapshot(entry) != before or backup_snapshot(stored) != before:
        raise RuntimeError(f"Cross-volume backup verification failed; original preserved: {entry}")
    remove_backed_up_entry(entry)
    return "copy-verify-remove-entry"


def plan_links(sources, home, clients, replace, retire, backup_root=None, skills_dirs=None):
    home = Path(home).expanduser().resolve()
    selected = set(clients or ())
    if not selected and not skills_dirs:
        raise ValueError("Select --client or --skills-dir explicitly")
    roots = {c: home / CLIENTS[c] / "skills" for c in CLIENTS if c in selected}
    for index, raw in enumerate(skills_dirs or []):
        directory = Path(raw).expanduser()
        if not directory.is_absolute():
            raise ValueError("--skills-dir must be an absolute directory")
        directory = directory.resolve()
        if directory in [item.resolve() for item in roots.values()]:
            raise ValueError(f"Duplicate skill discovery directory: {directory}")
        roots[f"custom-{index + 1}"] = directory
    sources_by_name, checks = {}, []
    for raw in sources:
        source = Path(raw).expanduser().resolve(strict=True)
        name, text = skill_name(source)
        if name in sources_by_name:
            raise ValueError(f"Select exactly one source for {name}")
        for client in CLIENTS:
            if within(source, (home / CLIENTS[client] / "skills").resolve()):
                raise ValueError(f"Source must live outside client skill directories: {source}")
        for directory in roots.values():
            if within(source, directory.resolve()):
                raise ValueError(f"Source must live outside target skill directories: {source}")
            if within(directory.resolve(), source):
                raise ValueError(f"Target skill directories must live outside the source: {directory}")
        sources_by_name[name] = source
        checks.append({"name": name, "source": str(source), "local_references": references(source, text)})
    for old in retire:
        if not NAME.fullmatch(old) or len(old) > 64 or old in sources_by_name:
            raise ValueError(f"Invalid or still-selected retired name: {old}")
    actions = []
    for old in dict.fromkeys(retire):
        for client, root in roots.items():
            entry = root / old
            if exists(entry):
                actions.append({"operation": "retire", "client": client, "entry": str(entry)})
    for name, source in sources_by_name.items():
        for client, root in roots.items():
            entry = root / name
            if points_to(entry, source):
                state = "unchanged"
            elif exists(entry):
                if not replace:
                    raise ValueError(f"Existing entry needs explicit --replace authorization: {entry}")
                state = "replace"
            else:
                state = "create"
            target = home / ".agents" / "skills" / name if "agents" in selected and client in selected and client != "agents" else source
            actions.append({"operation": "link", "client": client, "entry": str(entry),
                            "target": str(target), "source": str(source), "state": state})
    return {"home": str(home), "backup_root": str(resolve_backup_root(backup_root, home)),
            "sources": checks, "actions": actions}


def apply_plan(plan):
    active = [a for a in plan["actions"] if a.get("state") != "unchanged"]
    if not active:
        return {"status": "unchanged", "plan": plan}
    batch = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    backup = resolve_backup_root(plan.get("backup_root")) / ("sanbao-skill-project-linker-" + batch)
    for action in active:
        entry = Path(action["entry"])
        if exists(entry) and not is_link(entry) and within(backup, entry.resolve()):
            raise ValueError(f"Backup cannot be inside an entry being replaced: {entry}")
    backup.mkdir(parents=True, exist_ok=False)
    manifest = {"status": "in_progress", "plan": plan, "steps": []}
    journal = backup / "manifest.json"

    def save():
        temporary = backup / "manifest.tmp"
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(journal)

    save()
    try:
        for index, action in enumerate(active):
            entry = Path(action["entry"])
            stored = backup / f"{index:03d}-{action['client']}-{entry.name}"
            step = {**action, "backup": str(stored), "status": "planned"}
            manifest["steps"].append(step)
            save()
            if exists(entry):
                if action["operation"] == "link" and action["state"] == "create":
                    raise RuntimeError(f"Entry appeared after planning: {entry}")
                if entry.parent.resolve() == entry.resolve():
                    raise RuntimeError(f"Invalid entry: {entry}")
                if stored.parent.resolve() != backup.resolve():
                    raise RuntimeError(f"Backup outside selected directory: {stored}")
                step["backup_method"] = move_to_backup(entry, stored)
                step["status"] = "backed_up"
                save()
            if action["operation"] == "link":
                entry.parent.mkdir(parents=True, exist_ok=True)
                make_link(entry, Path(action["target"]))
                step["status"] = "linked"
                save()
                if not points_to(entry, Path(action["source"])):
                    raise RuntimeError(f"Link verification failed: {entry}")
            step["status"] = "complete"
            save()
        for action in plan["actions"]:
            entry = Path(action["entry"])
            if action["operation"] == "retire" and exists(entry):
                raise RuntimeError(f"Retired entry still exists: {entry}")
            if action["operation"] == "link" and not points_to(entry, Path(action["source"])):
                raise RuntimeError(f"Final verification failed: {entry}")
        manifest["status"] = "complete"
        save()
    except Exception as error:
        manifest["status"] = "partial_failure"
        manifest["error"] = str(error)
        save()
        raise RuntimeError(f"{error}; inspect partial state and backups: {journal}") from error
    return {"status": "complete", "manifest": str(journal), "plan": plan}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("scan", help="Read-only discovery; SKILL entry hashes only")
    discover.add_argument("roots", nargs="+")
    link = commands.add_parser("link", help="Plan links; mutate only with --apply")
    link.add_argument("sources", nargs="+")
    link.add_argument("--home", default=str(Path.home()))
    link.add_argument("--backup-root", help="Absolute backup directory (or SANBAO_SKILL_BACKUP_ROOT); default: user state directory")
    link.add_argument("--client", action="append", choices=tuple(CLIENTS))
    link.add_argument("--skills-dir", action="append", help="Absolute skill discovery directory for any host; repeatable")
    link.add_argument("--replace", action="store_true")
    link.add_argument("--retire", action="append", default=[])
    link.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            result = scan(args.roots)
            code = 1 if result["errors"] else 0
        else:
            plan = plan_links(args.sources, args.home, args.client, args.replace, args.retire,
                              backup_root=args.backup_root, skills_dirs=args.skills_dir)
            result = apply_plan(plan) if args.apply else {"status": "planned", "plan": plan}
            code = 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code
    except (ValueError, OSError, RuntimeError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
