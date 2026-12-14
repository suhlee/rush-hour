#!/usr/bin/env python3
"""Regenerate the documentation screenshots: 3D and 2.5D, one per board style.

    python3 tools/docshots.py [--flat-only] [--out DIR]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "index.html").resolve().as_uri()
DOCS = ROOT / "docs"

REFUSE_ALL = """
const orig = HTMLCanvasElement.prototype.getContext;
HTMLCanvasElement.prototype.getContext = function (type, opts) {
  if (typeof type === 'string' && /webgl/i.test(type)) return null;
  return orig.call(this, type, opts);
};
"""


def launch(pw):
    env = dict(os.environ)
    extra = os.environ.get("RUSHHOUR_EXTRA_LIBS")
    if extra:
        env["LD_LIBRARY_PATH"] = extra + ":" + env.get("LD_LIBRARY_PATH", "")
    return pw.chromium.launch(env=env, args=os.environ.get("RUSHHOUR_CHROME_ARGS", "").split())


def shoot(pw, flat, style, level, board_only, out, size=(390, 844), dsf=2):
    browser = launch(pw)
    page = browser.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=dsf)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    if flat:
        page.add_init_script(REFUSE_ALL)
    page.goto(PAGE)
    page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=30000)
    page.evaluate("() => { try { localStorage.clear(); } catch (e) {} }")
    page.evaluate("(i) => __rushhour.setLevel(%d, {fresh: true})" % level)
    page.evaluate("(k) => __rushhour.setTheme(k)", style)
    page.wait_for_timeout(500)
    page.evaluate("() => __rushhour.renderNow()")
    page.wait_for_timeout(150)
    mode = page.evaluate("() => __rushhour.mode()")
    want = "flat" if flat else "gl"
    if mode != want:
        raise SystemExit(f"{out.name}: wanted the {want} board, got {mode}")
    if board_only:
        page.locator("#board").screenshot(path=str(out))
    else:
        page.screenshot(path=str(out))
    page.close()
    browser.close()
    if errors:
        print("  page errors:", errors)


def main(argv):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        for style in ("plastic", "wood", "city"):
            shoot(pw, True, style, 0, True, DOCS / f"flat-{'abc'[('plastic','wood','city').index(style)]}.png")
            print("flat", style)
        for style in ("plastic", "wood", "city"):
            shoot(pw, False, style, 0, False, DOCS / f"theme-{'abc'[('plastic','wood','city').index(style)]}.png")
            print("3d", style)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
