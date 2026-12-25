#!/usr/bin/env python3
"""Optionally extract browser cookies for music platforms (macOS Chrome etc.)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract cookies from Chrome (optional, for VIP quality)"
    )
    parser.add_argument(
        "--domain",
        default="qq.com",
        help="Domain filter, e.g. qq.com or 163.com",
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=Path("qq-cookies.txt"),
        help="Output cookie header file (chmod 600)",
    )
    parser.add_argument(
        "--browser",
        default="chrome",
        choices=["chrome", "chromium", "edge", "brave"],
    )
    args = parser.parse_args()

    try:
        import browser_cookie3
    except ImportError:
        print("Install browser-cookie3 in the skill venv: pip install browser-cookie3")
        return 1

    loaders = {
        "chrome": browser_cookie3.chrome,
        "chromium": browser_cookie3.chromium,
        "edge": browser_cookie3.edge,
        "brave": browser_cookie3.brave,
    }
    loader = loaders[args.browser]

    try:
        # domain_name accepts leading-dot style in browser_cookie3
        cj = loader(domain_name=f".{args.domain.lstrip('.')}")
    except Exception as exc:  # noqa: BLE001
        print(f"failed to read {args.browser} cookies: {type(exc).__name__}: {exc}")
        print("Allow Keychain access, or paste Cookie manually into the out file.")
        return 1

    merged: dict[str, str] = {}
    for c in cj:
        if args.domain.lstrip(".") in (c.domain or ""):
            merged[c.name] = c.value

    if not merged:
        print(f"no cookies for domain {args.domain}")
        return 2

    header = "; ".join(f"{k}={v}" for k, v in merged.items())
    out: Path = args.out.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + "\n", encoding="utf-8")
    out.chmod(0o600)

    names = list(merged.keys())
    print(f"saved {len(names)} cookies to {out} (values not printed)")
    print("names:", ", ".join(names[:30]), ("..." if len(names) > 30 else ""))
    # soft signals without leaking values
    loginish = any(
        n in names
        for n in (
            "uin",
            "wxuin",
            "luin",
            "qm_keyst",
            "qqmusic_key",
            "MUSIC_U",
            "skey",
            "p_skey",
        )
    )
    print("looks_logged_in:", loginish)
    return 0


if __name__ == "__main__":
    sys.exit(main())
