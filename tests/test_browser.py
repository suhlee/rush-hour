"""Optional: drive the real page in a headless browser.

The board is a WebGL scene, so what is checked here is the scene itself: that
the pieces can be picked and dragged along their lane with the mouse, that the
hint solver agrees with `par` on every level, that a scripted run of the optimal
line really wins and is saved, that a pinned car honks instead of sliding, and
that the three board styles actually redraw the picture.

It is skipped when Playwright or a usable browser is not available (this
machine's sandbox has to launch it with --single-process; set
RUSHHOUR_CHROME_ARGS to pass extra flags), so the repository's core tests stay
dependency-free.
"""

from __future__ import annotations

import json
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
EXTRA_ARGS = os.environ.get("RUSHHOUR_CHROME_ARGS", "").split()


def launch(playwright):
    env = dict(os.environ)
    if EXTRA_LIBS:
        env["LD_LIBRARY_PATH"] = EXTRA_LIBS + ":" + env.get("LD_LIBRARY_PATH", "")
    return playwright.chromium.launch(env=env, args=EXTRA_ARGS)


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
            cls.page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=15000)
            cls.page.wait_for_timeout(300)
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

    def fresh(self, index=0):
        page = self.page
        page.evaluate(
            "() => { try { localStorage.clear(); } catch (e) {} __rushhour.setLevel(%d, {fresh: true}); }" % index
        )
        page.wait_for_timeout(250)

    def drag(self, index, cells):
        """Drag a piece by `cells` on its own axis, using the projected board."""
        page = self.page
        spot = page.evaluate(
            """(i) => { const c = __rushhour.state.cars[i], g = c.group;
                 const a = __rushhour.project(g.position.x, 0.3, g.position.z);
                 const b = __rushhour.project(g.position.x + (c.dir === 'H' ? %d : 0), 0.3,
                                              g.position.z + (c.dir === 'V' ? %d : 0));
                 return { a: a, b: b }; }""" % (cells, cells),
            index,
        )
        page.mouse.move(spot["a"]["x"], spot["a"]["y"])
        page.mouse.down()
        for k in range(1, 7):
            page.mouse.move(
                spot["a"]["x"] + (spot["b"]["x"] - spot["a"]["x"]) * k / 6,
                spot["a"]["y"] + (spot["b"]["y"] - spot["a"]["y"]) * k / 6,
            )
            page.wait_for_timeout(16)
        page.mouse.up()
        page.wait_for_timeout(240)

    def test_the_board_is_a_live_webgl_scene(self):
        page = self.page
        self.assertTrue(page.evaluate("() => !!document.querySelector('#gl')"))
        size = page.evaluate("() => { const c = document.querySelector('#gl'); return [c.width, c.height]; }")
        self.assertGreater(size[0], 200)
        self.assertGreater(size[1], 200)
        cars = page.evaluate("() => __rushhour.state.cars.length")
        self.assertGreater(cars, 3)
        meshes = page.evaluate(
            """() => { const g = __rushhour.state.cars[0].group; let n = 0;
                 g.traverse(o => { if (o.isMesh) n++; }); return n; }"""
        )
        self.assertGreaterEqual(meshes, 10, "a piece is built from body, glass, wheels and lamps")

    def test_a_piece_can_be_picked_and_dragged(self):
        page = self.page
        self.fresh(0)
        target = page.evaluate(
            """() => {
              const S = __rushhour.state, SIZE = 6;
              const grid = new Array(SIZE * SIZE).fill(-1);
              S.cars.forEach((c, i) => {
                for (let k = 0; k < c.len; k++) grid[(c.row + (c.dir === 'V' ? k : 0)) * SIZE + (c.col + (c.dir === 'H' ? k : 0))] = i;
              });
              for (let i = 1; i < S.cars.length; i++) {
                const c = S.cars[i];
                if (c.dir === 'H' && grid[c.row * SIZE + c.col + c.len] < 0) return i;
                if (c.dir === 'V' && grid[(c.row + c.len) * SIZE + c.col] < 0) return i;
              }
              return -1;
            }"""
        )
        self.assertGreater(target, 0)
        spot = page.evaluate("(i) => __rushhour.carScreen(i)", target)
        self.assertEqual(page.evaluate("([x, y]) => __rushhour.hitAt(x, y)", [spot["x"], spot["y"]]), target,
                         "a ray through the piece's own pixel should find that piece")
        before = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row, __rushhour.state.moves]", target)
        self.drag(target, 1)
        after = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row, __rushhour.state.moves]", target)
        self.assertNotEqual(before[:2], after[:2], "the piece should have moved one cell")
        self.assertEqual(after[2], before[2] + 1)

    def test_browser_solver_matches_par(self):
        results = self.page.evaluate("() => __rushhour.solveAll()")
        self.assertEqual(len(results), 36)
        for row in results:
            with self.subTest(level=row["id"], par=row["par"]):
                self.assertEqual(row["moves"], row["par"])

    def test_the_hint_marks_a_real_piece(self):
        page = self.page
        self.fresh(0)
        page.evaluate("() => __rushhour.hint()")
        page.wait_for_function("() => __rushhour.state.hinted !== null", timeout=5000)
        hinted = page.evaluate("() => __rushhour.state.hinted.id")
        self.assertTrue(hinted)

    def test_scripted_win_saves_a_record(self):
        page = self.page
        self.fresh(0)
        path = page.evaluate("() => __rushhour.solvePath()")
        self.assertTrue(path)
        for step in path:
            self.drag(step["index"], step["cells"])
        page.wait_for_timeout(700)
        self.assertTrue(page.evaluate("() => __rushhour.state.won"))
        saved = page.evaluate("() => localStorage.getItem('rh_lvl_1')")
        self.assertIn('"best"', saved or "")

    def test_a_pinned_car_honks_instead_of_sliding(self):
        page = self.page
        self.fresh(0)
        blocked = page.evaluate(
            """() => {
              const S = __rushhour.state, SIZE = 6;
              const grid = new Array(SIZE * SIZE).fill(-1);
              S.cars.forEach((c, i) => {
                for (let k = 0; k < c.len; k++) grid[(c.row + (c.dir === 'V' ? k : 0)) * SIZE + (c.col + (c.dir === 'H' ? k : 0))] = i;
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
                if (!free) out.push(i);
              });
              return out;
            }"""
        )
        self.assertTrue(blocked, "level 1 should pin at least one car")
        page.evaluate(
            """() => {
              window.__played = [];
              HTMLMediaElement.prototype.play = function () {
                window.__played.push(this.src.split('/').pop());
                return Promise.resolve();
              };
            }"""
        )
        spot = page.evaluate("(i) => __rushhour.carScreen(i)", blocked[0])
        page.mouse.click(spot["x"], spot["y"])
        page.wait_for_timeout(350)
        self.assertIn("horn.mp3", page.evaluate("() => window.__played"))
        self.assertEqual(page.evaluate("() => __rushhour.state.moves"), 0, "a pinned car must not move")

    def test_the_three_board_styles_redraw_the_scene(self):
        page = self.page
        self.fresh(0)
        seen = {}
        for key in ("plastic", "wood", "city"):
            page.evaluate("(k) => __rushhour.setTheme(k)", key)
            page.wait_for_timeout(250)
            page.evaluate("() => __rushhour.renderNow()")
            seen[key] = page.evaluate("() => __rushhour.canvasAverage()")
            self.assertEqual(page.evaluate("() => __rushhour.theme()"), key)
        keys = list(seen)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = seen[keys[i]], seen[keys[j]]
                self.assertNotEqual(a[:3], b[:3],
                                    f"{keys[i]} and {keys[j]} must not draw the same picture ({a} vs {b})")

    def test_the_style_choice_survives_a_reload(self):
        page = self.page
        page.evaluate("() => { localStorage.removeItem('rh_theme'); __rushhour.setTheme('wood'); }")
        self.assertEqual(page.evaluate("() => localStorage.getItem('rh_theme')"), "wood")
        page.reload()
        page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=15000)
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate("() => __rushhour.theme()"), "wood")
        self.assertEqual(
            page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "wood"
        )

    def test_switching_style_keeps_the_moves(self):
        page = self.page
        self.fresh(0)
        path = page.evaluate("() => __rushhour.solvePath()")
        self.drag(path[0]["index"], path[0]["cells"])
        moves = page.evaluate("() => __rushhour.state.moves")
        self.assertEqual(moves, 1)
        before = page.evaluate("() => __rushhour.state.cars.map(c => [c.col, c.row])")
        page.evaluate("() => __rushhour.setTheme('city')")
        page.wait_for_timeout(250)
        self.assertEqual(page.evaluate("() => __rushhour.state.moves"), moves)
        after = page.evaluate("() => __rushhour.state.cars.map(c => [c.col, c.row])")
        self.assertEqual(before, after, "a new tray must not reset the board")


if __name__ == "__main__":
    unittest.main(verbosity=2)
