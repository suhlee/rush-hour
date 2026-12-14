#!/usr/bin/env python3
"""Build the shipped page.

    python3 build.py            # template + data + three.js -> mini-app + repo copy

``src/rush-hour.template.html`` is the page; two things are inlined into it so
the mini-app never has to fetch anything at runtime (a mini-app cannot read
files next to it):

  * the level ladder from ``data/puzzles.json``
  * three.js from ``src/vendor/three.min.js`` (r149 UMD build, MIT) — the 3D
    board is rendered with WebGL, and a CDN import is not available inside the
    app, so the library travels with the page.

The result is written both to the mini-app folder the app packages
(``mini-apps/rush-hour``) and to this repository's root.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent.parent
MINI_APP = WORKSPACE / "mini-apps" / "rush-hour"
TEMPLATE = ROOT / "src" / "rush-hour.template.html"
DATA = ROOT / "data" / "puzzles.json"
VENDOR = ROOT / "src" / "vendor" / "three.min.js"
PLACEHOLDER = "/*__PUZZLES__*/"
THREE_PLACEHOLDER = "/*__THREE__*/"


def render() -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise SystemExit(f"template must contain {PLACEHOLDER} exactly once")
    if template.count(THREE_PLACEHOLDER) != 1:
        raise SystemExit(f"template must contain {THREE_PLACEHOLDER} exactly once")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    three = VENDOR.read_text(encoding="utf-8")
    if "</script" in three.lower():
        raise SystemExit("three.min.js contains a closing script tag; HTML-escape it first")
    return template.replace(THREE_PLACEHOLDER, three).replace(PLACEHOLDER, payload)


def main(argv: list[str]) -> int:
    html = render()
    targets = [ROOT / "index.html", MINI_APP / "index.html"]
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    sounds_src = ROOT / "sounds"
    sounds_dst = MINI_APP / "sounds"
    if sounds_src.is_dir():
        sounds_dst.mkdir(parents=True, exist_ok=True)
        for mp3 in sorted(sounds_src.glob("*.mp3")):
            shutil.copy2(mp3, sounds_dst / mp3.name)
    levels = len(json.loads(DATA.read_text(encoding="utf-8"))["levels"])
    print(f"built {len(html) / 1024:.1f} KB page · {levels} levels · three.js {len(VENDOR.read_text(encoding='utf-8')) / 1024:.0f} KB inlined")
    for target in targets:
        print("  ->", target.relative_to(WORKSPACE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
