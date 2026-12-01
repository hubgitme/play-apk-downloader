#!/usr/bin/env python3
"""Extract an Android package id from a Google Play link or a bare package name.

Accepts:
  https://play.google.com/store/apps/details?id=com.facebook.aura
  https://play.google.com/store/apps/details?id=com.facebook.aura&hl=fa
  com.facebook.aura
Rejects anything that is not a plausible package id.
"""
import argparse
import re
import sys
from urllib.parse import parse_qs, urlparse

PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
# NOTE: uppercase letters are allowed — some real Play ids use them
# (e.g. com.MahsaNet.MahsaNG). The id is used exactly as given.


def extract(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("empty input")
    if "://" in raw or raw.startswith("play.google.com"):
        url = raw if "://" in raw else "https://" + raw
        qs = parse_qs(urlparse(url).query)
        ids = qs.get("id") or []
        if not ids:
            raise ValueError(f"no ?id= in Play link: {raw}")
        pkg = ids[0].strip()
    else:
        pkg = raw
    if not PACKAGE_RE.match(pkg):
        raise ValueError(f"not a valid package id: {pkg!r}")
    return pkg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Play URL or package id")
    ap.add_argument("--out", help="file to write the package id into")
    args = ap.parse_args()
    try:
        pkg = extract(args.input)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(pkg)
    print(pkg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
