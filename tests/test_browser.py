"""Drive the real page in a headless browser.

The board comes in two renderers: the WebGL tray (three.js) and the 2.5D
canvas the page falls back to when a device will not give it a WebGL context.
Both are checked here, because both are what somebody's phone will show:

* the WebGL board draws a live scene, pieces can be picked and dragged along
  their lane with the mouse, the hint solver's answer can be played out to a
  win, and the three board styles really redraw the picture;
* a device that refuses WebGL — or only refuses it for the fast settings —
  still gets a board: no error screen, the same drag, the same three styles,
  the same win.

It is skipped when Playwright or a usable browser is not available (this
machine's sandbox has to launch it with --single-process; set
RUSHHOUR_CHROME_ARGS to pass extra flags and RUSHHOUR_EXTRA_LIBS to a folder
of shared libraries), so the repository's core tests stay dependency-free.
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
EXTRA_ARGS = os.environ.get("RUSHHOUR_CHROME_ARGS", "").split()

# What the page is told it may have, before it runs a single line:
#   full    — a normal browser
#   slow    — WebGL, but not with antialiasing or "high-performance": the shape
#             an iPhone WebView takes when its GPU is under memory pressure
#   none    — no WebGL at all, the way a locked-down WKWebView answers
REFUSE_SLOW = """
const orig = HTMLCanvasElement.prototype.getContext;
HTMLCanvasElement.prototype.getContext = function (type, opts) {
  if (typeof type === 'string' && /webgl/i.test(type) && opts &&
      (opts.antialias === true || opts.powerPreference === 'high-performance')) return null;
  return orig.call(this, type, opts);
};
"""

REFUSE_ALL = """
const orig = HTMLCanvasElement.prototype.getContext;
HTMLCanvasElement.prototype.getContext = function (type, opts) {
  if (typeof type === 'string' && /webgl/i.test(type)) return null;
  return orig.call(this, type, opts);
};
"""

# the page as it would be if three.js itself had not survived the trip: the
# board still has to appear, because the flat painter draws it without THREE
NO_THREE = """
Object.defineProperty(window, 'THREE', {
  configurable: true,
  get: function () { return undefined; },
  set: function () {}
});
"""

POLICIES = {"full": None, "slow": REFUSE_SLOW, "none": REFUSE_ALL, "nothree": NO_THREE}


def launch(playwright):
    env = dict(os.environ)
    if EXTRA_LIBS:
        env["LD_LIBRARY_PATH"] = EXTRA_LIBS + ":" + env.get("LD_LIBRARY_PATH", "")
    return playwright.chromium.launch(env=env, args=EXTRA_ARGS)


class BoardCase(unittest.TestCase):
    """One open page per class, with a policy for what WebGL it may have."""

    POLICY = "full"

    @classmethod
    def setUpClass(cls):
        cls.pw = None
        cls.browser = None
        try:
            cls.pw = sync_playwright().start()
            cls.browser = launch(cls.pw)
            cls.page = cls.browser.new_page(viewport={"width": 390, "height": 844})
            cls.errors = []
            cls.page.on("pageerror", lambda e: cls.errors.append(str(e)))
            script = POLICIES[cls.POLICY]
            if script:
                cls.page.add_init_script(script)
            cls.page.goto(PAGE)
            cls.page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=20000)
            cls.page.wait_for_timeout(350)
        except Exception as exc:  # pragma: no cover - depends on the machine
            if cls.browser:
                cls.browser.close()
                cls.browser = None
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

    # ---------------------------------------------------------------- helpers
    def fresh(self, index=0):
        page = self.page
        page.evaluate(
            "() => { try { localStorage.clear(); } catch (e) {} __rushhour.setLevel(%d, {fresh: true}); }" % index
        )
        page.wait_for_timeout(250)

    def drag(self, index, cells):
        """Drag a piece by `cells` along its own lane, with the mouse."""
        page = self.page
        spot = page.evaluate(
            """(i) => { const c = __rushhour.state.cars[i];
                 const fx = c.fx === undefined ? null : c.fx, fz = c.fz === undefined ? null : c.fz;
                 if (fx !== null) {
                   const a = __rushhour.project(fx, 0.3, fz);
                   const b = __rushhour.project(fx + (c.dir === 'H' ? %d : 0), 0.3,
                                                fz + (c.dir === 'V' ? %d : 0));
                   return { a: a, b: b };
                 }
                 const g = c.group;
                 const a = __rushhour.project(g.position.x, 0.3, g.position.z);
                 const b = __rushhour.project(g.position.x + (c.dir === 'H' ? %d : 0), 0.3,
                                              g.position.z + (c.dir === 'V' ? %d : 0));
                 return { a: a, b: b }; }""" % (cells, cells, cells, cells),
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

    def movables(self):
        return self.page.evaluate(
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

    def themes(self):
        page = self.page
        seen = {}
        for key in ("plastic", "wood", "city"):
            page.evaluate("(k) => __rushhour.setTheme(k)", key)
            page.wait_for_timeout(260)
            page.evaluate("() => __rushhour.renderNow()")
            seen[key] = page.evaluate("() => __rushhour.canvasAverage()")
            self.assertEqual(page.evaluate("() => __rushhour.theme()"), key)
        return seen

    def car_tones(self):
        """The colour of the pixels around one piece in each style."""
        page = self.page
        page.evaluate("() => __rushhour.renderNow()")
        seen = {}
        for key in ("plastic", "wood", "city"):
            page.evaluate("(k) => __rushhour.setTheme(k)", key)
            page.wait_for_timeout(320)
            page.evaluate("() => __rushhour.renderNow()")
            page.wait_for_timeout(60)
            seen[key] = page.evaluate("() => __rushhour.carAverage(0)")
        return seen

    def assertHighView(self):
        view = self.page.evaluate("() => __rushhour.view()")
        self.assertAlmostEqual(view["el"], 1.24, places=3, msg="the board is looked at from 71 degrees")
        self.assertAlmostEqual(view["homeEl"], 1.24, places=3, msg="and a tap returns to that angle")
        self.assertAlmostEqual(view["az"], 0.0, places=3, msg="the exit stays at three o'clock")

    def assertGlossy(self, floor=215, spread=90):
        """Every style paints a piece with a bright clearcoat and a shaded flank."""
        for key in ("plastic", "wood", "city"):
            self.page.evaluate("(k) => __rushhour.setTheme(k)", key)
            self.page.wait_for_timeout(260)
            self.page.evaluate("() => __rushhour.renderNow()")
            self.page.wait_for_timeout(60)
            for index in (0, 1, 2):
                gloss = self.page.evaluate("(i) => __rushhour.carGloss(i)", index)
                self.assertIsNotNone(gloss, f"{key} piece {index} painted nothing")
                self.assertGreaterEqual(gloss["max"], floor,
                                        f"{key} piece {index} has no highlight ({gloss})")
                self.assertGreaterEqual(gloss["spread"], spread,
                                        f"{key} piece {index} has no shaded side ({gloss})")

    def assertPainted(self):
        avg = self.page.evaluate("() => __rushhour.canvasAverage()")
        self.assertIsNotNone(avg)
        self.assertGreater(max(avg[:3]), 8, "the board must not be an empty picture")


class FullWebGLTests(BoardCase):
    POLICY = "full"

    def test_the_board_is_a_live_webgl_scene(self):
        page = self.page
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "gl")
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
        self.assertFalse(page.evaluate("() => document.getElementById('glfail').classList.contains('show')"))
        self.assertEqual(self.errors, [])

    def test_the_tray_fits_the_viewport(self):
        page = self.page
        box = page.evaluate("() => __rushhour.probe()['box']")
        self.assertLessEqual(abs(box[0]), 1.0, "the tray's left edge stays on screen")
        self.assertLessEqual(abs(box[1]), 1.0, "the tray's right edge stays on screen")
        self.assertLessEqual(abs(box[2]), 1.0, "the tray's top edge stays on screen")
        self.assertLessEqual(abs(box[3]), 1.0, "the tray's bottom edge stays on screen")
        self.assertGreater(max(abs(box[0]), abs(box[1])), 0.9, "and the board fills the width")

    def test_a_piece_can_be_picked_and_dragged(self):
        page = self.page
        self.fresh(0)
        target = self.movables()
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
        self.assertTrue(page.evaluate("() => __rushhour.state.hinted.id"))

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
        self.fresh(0)
        seen = self.themes()
        keys = list(seen)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = seen[keys[i]], seen[keys[j]]
                self.assertNotEqual(a[:3], b[:3],
                                    f"{keys[i]} and {keys[j]} must not draw the same picture ({a} vs {b})")

    def test_the_three_styles_build_different_cars(self):
        self.fresh(0)
        tones = self.car_tones()
        for key, tone in tones.items():
            self.assertIsNotNone(tone, f"{key} reported no car")
        keys = list(tones)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = tones[keys[i]], tones[keys[j]]
                diff = max(abs(a[c] - b[c]) for c in range(3))
                self.assertGreater(diff, 6, f"{keys[i]} and {keys[j]} paint the same car ({a} vs {b})")

    def test_the_style_choice_survives_a_reload(self):
        page = self.page
        page.evaluate("() => { localStorage.removeItem('rh_theme'); __rushhour.setTheme('wood'); }")
        self.assertEqual(page.evaluate("() => localStorage.getItem('rh_theme')"), "wood")
        page.reload()
        page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=20000)
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate("() => __rushhour.theme()"), "wood")
        self.assertEqual(page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "wood")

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


class SlowGLTests(BoardCase):
    """WebGL that refuses antialiasing and the fast power profile: the page
    has to step down to the lighter renderer instead of giving up."""

    POLICY = "slow"

    def test_the_page_steps_down_to_a_cheaper_context(self):
        page = self.page
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "gl")
        self.assertGreaterEqual(page.evaluate("() => __rushhour.tier()"), 1)
        self.assertFalse(page.evaluate("() => document.getElementById('glfail').classList.contains('show')"))
        self.assertPainted()
        cars = page.evaluate("() => __rushhour.state.cars.length")
        self.assertGreater(cars, 3)

    def test_the_lighter_board_is_still_playable(self):
        page = self.page
        self.fresh(0)
        target = self.movables()
        before = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row]", target)
        self.drag(target, 1)
        after = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row]", target)
        self.assertNotEqual(before, after)

    def test_the_lighter_board_keeps_the_three_styles(self):
        self.fresh(0)
        seen = self.themes()
        self.assertNotEqual(seen["plastic"][:3], seen["wood"][:3])
        self.assertNotEqual(seen["wood"][:3], seen["city"][:3])


class FlatBoardTests(BoardCase):
    """No WebGL at all: the 2.5D board has to be a board, not an error."""

    POLICY = "none"

    def test_a_device_without_webgl_still_gets_a_board(self):
        page = self.page
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "flat")
        self.assertFalse(page.evaluate("() => document.getElementById('glfail').classList.contains('show')"),
                         "the flat board must never show the error screen")
        self.assertTrue(page.evaluate("() => !!document.querySelector('#gl')"))
        self.assertPainted()
        self.assertEqual(self.errors, [], "the fallback must not throw")

    def test_the_flat_board_is_looked_at_from_high_up(self):
        self.assertHighView()

    def test_the_flat_tray_fits_the_viewport(self):
        page = self.page
        corners = page.evaluate(
            """() => {
              const c = document.querySelector('#board canvas');
              const r = c.getBoundingClientRect();
              const corners = [[-0.42,-0.52,-0.42],[7.42,-0.52,-0.42],[-0.42,0.46,-0.42],[7.42,0.46,-0.42],
                               [-0.42,-0.52,6.42],[7.42,-0.52,6.42],[-0.42,0.46,6.42],[7.42,0.46,6.42]];
              return { rect: [r.left, r.top, r.width, r.height],
                       pts: corners.map(q => __rushhour.project(q[0], q[1], q[2])) };
            }"""
        )
        left, top, width, height = corners["rect"]
        for p in corners["pts"]:
            self.assertIsNotNone(p)
            self.assertGreaterEqual(p["x"], left - 1, "the tray's left edge stays on screen")
            self.assertLessEqual(p["x"], left + width + 1, "the tray's right edge stays on screen")
            self.assertGreaterEqual(p["y"], top - 1, "the tray's far edge stays on screen")
            self.assertLessEqual(p["y"], top + height + 1, "the tray's near edge stays on screen")

    def test_the_flat_board_paints_glossy_pieces(self):
        self.fresh(0)
        self.assertGlossy()

    def test_the_flat_board_can_be_picked_and_dragged(self):
        page = self.page
        self.fresh(0)
        target = self.movables()
        self.assertGreater(target, 0)
        spot = page.evaluate("(i) => __rushhour.carScreen(i)", target)
        self.assertEqual(page.evaluate("([x, y]) => __rushhour.hitAt(x, y)", [spot["x"], spot["y"]]), target,
                         "the piece under a finger has to be the piece the finger is on")
        before = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row, __rushhour.state.moves]", target)
        self.drag(target, 1)
        after = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row, __rushhour.state.moves]", target)
        self.assertNotEqual(before[:2], after[:2], "a drag on the flat board moves the piece")
        self.assertEqual(after[2], before[2] + 1)
        self.assertIn("rh_state_1", page.evaluate("() => Object.keys(localStorage)"))

    def test_the_flat_board_has_the_three_styles(self):
        self.fresh(0)
        seen = self.themes()
        keys = list(seen)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = seen[keys[i]], seen[keys[j]]
                self.assertNotEqual(a[:3], b[:3],
                                    f"{keys[i]} and {keys[j]} must not draw the same picture ({a} vs {b})")
        self.assertEqual(self.page.evaluate("() => document.documentElement.getAttribute('data-theme')"), "city")

    def test_the_flat_board_paints_a_different_car_in_each_style(self):
        self.fresh(0)
        tones = self.car_tones()
        for key, tone in tones.items():
            self.assertIsNotNone(tone, f"{key} reported no car")
        keys = list(tones)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = tones[keys[i]], tones[keys[j]]
                diff = max(abs(a[c] - b[c]) for c in range(3))
                self.assertGreater(diff, 6, f"{keys[i]} and {keys[j]} paint the same car ({a} vs {b})")

    def test_the_flat_board_switches_style_without_losing_moves(self):
        page = self.page
        self.fresh(0)
        path = page.evaluate("() => __rushhour.solvePath()")
        self.drag(path[0]["index"], path[0]["cells"])
        moves = page.evaluate("() => __rushhour.state.moves")
        before = page.evaluate("() => __rushhour.state.cars.map(c => [c.col, c.row])")
        self.assertEqual(moves, 1)
        for key in ("wood", "city", "plastic"):
            page.evaluate("(k) => __rushhour.setTheme(k)", key)
            page.wait_for_timeout(220)
            self.assertEqual(page.evaluate("() => __rushhour.state.moves"), moves)
            self.assertEqual(page.evaluate("() => __rushhour.state.cars.map(c => [c.col, c.row])"), before)

    def test_the_flat_board_hints(self):
        page = self.page
        self.fresh(0)
        page.evaluate("() => __rushhour.hint()")
        page.wait_for_function("() => __rushhour.state.hinted !== null", timeout=5000)
        self.assertTrue(page.evaluate("() => __rushhour.state.hinted.id"))
        self.assertIn("칸", page.evaluate("() => document.getElementById('toast').textContent"))

    def test_a_win_on_the_flat_board_is_saved(self):
        page = self.page
        self.fresh(0)
        path = page.evaluate("() => __rushhour.solvePath()")
        self.assertTrue(path)
        for step in path:
            self.drag(step["index"], step["cells"])
        page.wait_for_timeout(900)
        self.assertTrue(page.evaluate("() => __rushhour.state.won"), "the red car has to reach the slot")
        self.assertIn('"best"', page.evaluate("() => localStorage.getItem('rh_lvl_1')") or "")
        self.assertTrue(page.evaluate("() => document.getElementById('sheet').classList.contains('show')"))

    def test_a_pinned_car_still_honks_on_the_flat_board(self):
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
        self.assertTrue(blocked)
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
        page.wait_for_timeout(400)
        self.assertIn("horn.mp3", page.evaluate("() => window.__played"))
        self.assertEqual(page.evaluate("() => __rushhour.state.moves"), 0)

    def test_the_flat_board_survives_a_reload(self):
        page = self.page
        page.evaluate("() => { localStorage.clear(); __rushhour.setTheme('wood'); }")
        page.reload()
        page.wait_for_function("() => window.__rushhour && __rushhour.ready()", timeout=20000)
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "flat")
        self.assertEqual(page.evaluate("() => __rushhour.theme()"), "wood")
        self.assertPainted()


class NoLibraryTests(BoardCase):
    """three.js missing entirely: the flat board carries the game alone."""

    POLICY = "nothree"

    def test_the_board_appears_without_the_3d_library(self):
        page = self.page
        self.assertEqual(page.evaluate("() => typeof THREE"), "undefined")
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "flat")
        self.assertFalse(page.evaluate("() => document.getElementById('glfail').classList.contains('show')"))
        self.assertPainted()
        target = self.movables()
        before = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row]", target)
        self.drag(target, 1)
        after = page.evaluate("(i) => [__rushhour.state.cars[i].col, __rushhour.state.cars[i].row]", target)
        self.assertNotEqual(before, after, "the game still plays without three.js")


class LostContextTests(BoardCase):
    """A phone that hands the context over and then takes it back — which is
    what iOS does on backgrounding — keeps the game on the flat board."""

    POLICY = "full"

    def test_a_lost_context_continues_on_the_flat_board(self):
        page = self.page
        self.assertEqual(page.evaluate("() => __rushhour.mode()"), "gl")
        self.fresh(0)
        path = page.evaluate("() => __rushhour.solvePath()")
        self.drag(path[0]["index"], path[0]["cells"])
        moves = page.evaluate("() => __rushhour.state.moves")
        page.evaluate("""() => {
            const c = document.querySelector('#gl');
            const e = new Event('webglcontextlost', { cancelable: true });
            c.dispatchEvent(e);
        }""")
        page.wait_for_function("() => __rushhour.mode() === 'flat'", timeout=8000)
        page.wait_for_timeout(400)
        self.assertEqual(page.evaluate("() => __rushhour.state.moves"), moves, "the board keeps its moves")
        self.assertPainted()
        self.assertFalse(page.evaluate("() => document.getElementById('glfail').classList.contains('show')"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
