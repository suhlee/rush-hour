#!/usr/bin/env python3
"""Dev helper: screenshot the board, flat or 3D, in each style.

    python3 tools/shot.py out.png [--flat] [--style plastic,wood,city]
                                 [--level 0] [--width 390] [--height 620]
                                 [--wait 500]

The picture is a phone-sized viewport with only the board element, which is
what someone sees between the header and the buttons.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "index.html").resolve().as_uri()

REFUSE_ALL = """
const orig = HTMLCanvasElement.prototype.getContext;
HTMLCanvasElement.prototype.getContext = function (type, opts) {
  if (typeof type === 'string' && /webgl/i.test(type)) return null;
  return orig.call(this, type, opts);
};
"""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--flat", action="store_true")
    ap.add_argument("--style", default="plastic,wood,city")
    ap.add_argument("--level", type=int, default=0)
    ap.add_argument("--width", type=int, default=390)
    ap.add_argument("--height", type=int, default=620)
    ap.add_argument("--wait", type=int, default=600)
    ap.add_argument("--only-board", action="store_true", default=True)
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright

    env = dict(os.environ)
    extra_libs = os.environ.get("RUSHHOUR_EXTRA_LIBS")
    if extra_libs:
        env["LD_LIBRARY_PATH"] = extra_libs + ":" + env.get("LD_LIBRARY_PATH", "")
    flags = os.environ.get("RUSHHOUR_CHROME_ARGS", "").split()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(env=env, args=flags)
        page = browser.new_page(viewport={"width": args.width, "height": args.height}, device_scale_factor=2)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        if args.flat:
            page.add_init_script(REFUSE_ALL)
        page.goto(PAGE)
        page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=30000)
        page.evaluate("(i) => { try { localStorage.clear(); } catch (e) {} __rushhour.setLevel(%d, {fresh: true}); }" % args.level)
        page.wait_for_timeout(args.wait)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        base = out.with_suffix("")
        for key in [k for k in args.style.split(",") if k]:
            page.evaluate("(k) => __rushhour.setTheme(k)", key)
            page.wait_for_timeout(400)
            page.evaluate("() => __rushhour.renderNow()")
            page.wait_for_timeout(120)
            target = out if len([k for k in args.style.split(",") if k]) == 1 else base.with_name(base.name + "-" + key).with_suffix(".png")
            if args.only_board:
                page.locator("#board").screenshot(path=str(target))
            else:
                page.screenshot(path=str(target))
            print("wrote", target)
        print("mode", page.evaluate("() => __rushhour.mode()"))
        if errors:
            print("PAGE ERRORS:", errors)
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
