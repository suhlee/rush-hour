"""Optional: drive the real page in a headless browser.

The page carries its own solver (the hint button). This checks that the
browser's solver agrees with `par` on every level, that a scripted run of the
optimal line actually wins, and that the game saves the result. It is skipped
when Playwright or a browser binary is not available, so the repository's core
tests stay dependency-free.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover - optional dependency
    sync_playwright = None

PAGE = (ROOT / "index.html").resolve().as_uri()
EXTRA_LIBS = os.environ.get("RUSHHOUR_EXTRA_LIBS")


def launch(playwright):
    env = dict(os.environ)
    if EXTRA_LIBS:
        env["LD_LIBRARY_PATH"] = EXTRA_LIBS + ":" + env.get("LD_LIBRARY_PATH", "")
    return playwright.chromium.launch(env=env)


@unittest.skipIf(sync_playwright is None, "playwright is not installed")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = None
        try:
            cls.pw = sync_playwright().start()
            cls.browser = launch(cls.pw)
            cls.page = cls.browser.new_page(viewport={"width": 390, "height": 844})
            cls.page.goto(PAGE)
            cls.page.wait_for_timeout(400)
        except Exception as exc:  # pragma: no cover - depends on the machine
            if cls.pw:
                cls.pw.stop()
                cls.pw = None
            raise unittest.SkipTest(f"no usable browser: {exc}")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None) is not None:
            cls.browser.close()
            cls.browser = None
        if getattr(cls, "pw", None) is not None:
            cls.pw.stop()
            cls.pw = None

    def test_browser_solver_matches_par(self):
        results = self.page.evaluate("() => __rushhour.solveAll()")
        self.assertEqual(len(results), 36)
        for row in results:
            with self.subTest(level=row["id"], par=row["par"]):
                self.assertEqual(row["moves"], row["par"])

    def test_scripted_win_saves_a_record(self):
        page = self.page
        page.evaluate("() => { localStorage.clear(); __rushhour.setLevel(0); }")
        page.wait_for_timeout(250)
        path = page.evaluate("() => __rushhour.solvePath()")
        cell = page.evaluate("() => document.getElementById('lot').clientWidth / 6")
        for step in path:
            box = page.evaluate(
                f"""() => {{ const c = document.querySelectorAll('.car')[{step['index']}];
                     const b = c.getBoundingClientRect();
                     return {{ x: b.x + b.width / 2, y: b.y + b.height / 2, dir: c.dataset.dir }}; }}"""
            )
            dx = step["cells"] * cell if box["dir"] == "H" else 0
            dy = step["cells"] * cell if box["dir"] == "V" else 0
            page.mouse.move(box["x"], box["y"])
            page.mouse.down()
            for k in range(1, 6):
                page.mouse.move(box["x"] + dx * k / 5, box["y"] + dy * k / 5)
            page.mouse.up()
            page.wait_for_timeout(220)
        page.wait_for_timeout(900)
        self.assertTrue(page.evaluate("() => __rushhour.state.won"))
        saved = page.evaluate("() => localStorage.getItem('rh_lvl_1')")
        self.assertIn('"best"', saved or "")

    def test_blocked_car_honks(self):
        """Tapping a car with nowhere to go should answer with 빵빵, not a slide."""
        page = self.page
        page.evaluate("() => { localStorage.clear(); __rushhour.setLevel(0); }")
        page.wait_for_timeout(250)
        blocked = page.evaluate(
            """() => {
              const S = __rushhour.state, SIZE = 6;
              const grid = new Array(SIZE * SIZE).fill(-1);
              S.cars.forEach((c, i) => {
                for (let k = 0; k < c.len; k++) {
                  grid[(c.row + (c.dir === 'V' ? k : 0)) * SIZE + (c.col + (c.dir === 'H' ? k : 0))] = i;
                }
              });
              const out = [];
              S.cars.forEach((c, i) => {
                let free = 0;
                if (c.dir === 'H') {
                  for (let q = c.col + c.len; q < SIZE && grid[c.row * SIZE + q] < 0; q++) free++;
                  for (let q = c.col - 1; q >= 0 && grid[c.row * SIZE + q] < 0; q--) free++;
                } else {
                  for (let r = c.row + c.len; r < SIZE && grid[r * SIZE + c.col] < 0; r++) free++;
                  for (let r = c.row - 1; r >= 0 && grid[r * SIZE + c.col] < 0; r--) free++;
                }
                if (free === 0) out.push(i);
              });
              return out;
            }"""
        )
        self.assertTrue(blocked, "level 1 should have at least one pinned car")
        page.evaluate(
            """() => {
              window.__played = [];
              HTMLMediaElement.prototype.play = function () {
                window.__played.push(this.src.split('/').pop());
                return Promise.resolve();
              };
            }"""
        )
        box = page.evaluate(
            f"""() => {{ const c = document.querySelectorAll('.car')[{blocked[0]}];
                 const b = c.getBoundingClientRect();
                 return {{ x: b.x + b.width / 2, y: b.y + b.height / 2 }}; }}"""
        )
        page.mouse.click(box["x"], box["y"])
        page.wait_for_timeout(300)
        self.assertIn("horn.mp3", page.evaluate("() => window.__played"))
        self.assertTrue(page.evaluate("() => __rushhour.state.moves === 0"), "a pinned car must not move")


if __name__ == "__main__":
    unittest.main(verbosity=2)
