"""The shipped page stays in sync with the data and the rules of a mini-app.

A mini-app runs cut off from the network, cannot show alert/confirm/prompt, and
must carry everything it needs — three.js included, since the board is a WebGL
scene. These checks fail the build if the page drifts from `data/puzzles.json`,
starts reaching outside, or loses the pieces that make it work on a phone.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build  # noqa: E402

PAGE = (ROOT / "index.html").read_text(encoding="utf-8")
DATA = json.loads((ROOT / "data" / "puzzles.json").read_text(encoding="utf-8"))

# The vendored 3D library is someone else's file inside our page: it names
# features (fetch, AudioContext) that our own code must not use, so the checks
# below look at the page with that block taken out.
VENDOR_OPEN = "/* three.js r149"
_vendor_start = PAGE.index(VENDOR_OPEN)
_vendor_body = PAGE.index("/**", _vendor_start)
_vendor_end = PAGE.index("</script>", _vendor_start)
VENDOR = PAGE[_vendor_body:_vendor_end]
APP = PAGE[:_vendor_start] + PAGE[_vendor_end:]


class BuildTests(unittest.TestCase):
    def test_page_is_up_to_date(self):
        self.assertEqual(PAGE, build.render(), "run `python3 build.py` after editing the template or data")

    def test_levels_are_inlined(self):
        self.assertNotIn("/*__PUZZLES__*/", PAGE)
        self.assertIn('const DATA = {"game"', PAGE)

    def test_inlined_levels_match_the_data_file(self):
        match = re.search(r"const DATA = (\{.*?\});\s*\n", PAGE, re.S)
        self.assertIsNotNone(match, "could not find the inlined level data")
        inlined = json.loads(match.group(1))
        self.assertEqual(inlined["levels"], DATA["levels"])
        self.assertEqual(inlined["exitRow"], DATA["exitRow"])

    def test_three_is_inlined_not_imported(self):
        self.assertIn("Copyright 2010-2023 Three.js Authors", VENDOR)
        self.assertIn("THREE.WebGLRenderer", APP)
        self.assertGreater(len(VENDOR), 400_000, "the 3D library should be the real thing")
        self.assertNotIn("import ", APP[:4000], "no module imports: everything travels in the page")


class MiniAppRuleTests(unittest.TestCase):
    def test_no_external_requests(self):
        urls = re.findall(r'(?:src|href)\s*=\s*"([^"]+)"', PAGE)
        remote = [u for u in urls if u.startswith(("http:", "https:", "//"))]
        self.assertEqual(remote, [], "a mini-app must not load anything from the network")
        self.assertNotIn("fetch(", APP, "the page itself must not reach the network")
        self.assertNotIn("@import", APP)

    def test_no_blocking_dialogs(self):
        for call in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(call, APP, f"{call} shows nothing in a mini-app")

    def test_phone_first_but_wide_aware(self):
        self.assertIn("data-wide", PAGE.split(">")[0] + PAGE[:200])
        self.assertIn("viewport-fit=cover", PAGE)
        self.assertIn("env(safe-area-inset-bottom", PAGE)
        self.assertIn("prefers-color-scheme", PAGE)

    def test_fonts_are_named_not_loaded(self):
        self.assertIn("Jua", PAGE)
        self.assertIn("Pretendard", PAGE)
        self.assertNotIn("@font-face", PAGE)

    def test_audio_uses_files_and_loops_the_music(self):
        self.assertIn('new Audio("sounds/', PAGE)
        self.assertIn('"sounds/bgm.mp3"', PAGE)
        self.assertIn('"sounds/" + name + ".mp3"', PAGE)
        self.assertIn('"horn"', PAGE, "the 빵빵 horn has to be loaded with the rest")
        self.assertIn("player.loop = true", PAGE)
        self.assertNotIn("AudioContext", APP, "the iPhone screen has no AudioContext; files play")

    def test_the_board_is_a_webgl_scene(self):
        for mark in ("new THREE.WebGLRenderer", "PerspectiveCamera", "shadowMap.enabled",
                     "Raycaster", "PMREMGenerator", "ACESFilmicToneMapping"):
            self.assertIn(mark, APP, f"the 3D board needs {mark}")
        self.assertIn("preserveDrawingBuffer", APP, "the picture must be readable for checks")
        self.assertIn('id="glfail"', PAGE, "the last-resort message stays in the markup")

    def test_a_device_without_webgl_gets_a_board_not_an_error(self):
        # three contexts, each lighter than the last, before giving up
        self.assertIn("const GL_TIERS", APP)
        self.assertIn("powerPreference", APP)
        self.assertIn("function tryGL(tier, index)", APP)
        for i in (1, 2, 3):
            self.assertIn("/* %d —" % i, APP, "the boot should be written in three named steps")
        # and then a Canvas2D painter with the same three board styles
        self.assertIn("function activateFlat(reason)", APP)
        self.assertIn("const FLAT_STYLE", APP)
        self.assertIn("function flatDraw()", APP)
        self.assertIn("function paintFlatCar", APP)
        self.assertIn("FLAT.pick", APP)
        self.assertIn("getContext(\"2d\")", APP)
        # the 3D path may lose its environment map or its shadows and still draw
        self.assertIn("D.envOK = false", APP)
        self.assertIn("key.castShadow = D.shadows !== false", APP)
        # the fallback must never be the thing that needs three.js
        flat_part = APP[APP.index("const FLAT_STYLE"):APP.index("function showGLFail")]
        self.assertNotIn("THREE.", flat_part, "the 2.5D painter must not depend on the 3D library")

    def test_the_settings_button_is_a_gear(self):
        button = PAGE[PAGE.index('id="btn-settings"') - 200: PAGE.index('id="btn-settings"') + 700]
        self.assertIn("fill-rule=\"evenodd\"", button, "a drawn gear, not a sketch of spokes")
        self.assertIn('aria-label="보드 스타일 설정"', button)
        self.assertNotIn('r="3.1"', button, "the old spoked circle is gone")
        self.assertIn(".gear svg{width:20px; height:20px; display:block; fill:currentColor;}", PAGE)

    def test_three_board_styles_exist_and_are_switchable(self):
        for key in ('"plastic"', '"wood"', '"city"'):
            self.assertIn(key, APP, f"missing the {key} board style")
        for ko in ("사출 플라스틱", "원목", "토이 시티"):
            self.assertIn(ko, PAGE, f"the style picker should name {ko}")
        self.assertIn('data-style="plastic"', PAGE)
        self.assertIn('data-style="wood"', PAGE)
        self.assertIn('data-style="city"', PAGE)
        self.assertIn('localStorage.getItem("rh_theme")', APP, "the chosen style has to survive a reload")
        self.assertIn('savePref("rh_theme"', APP)
        # both renderers read the same three colour tables, so a style switch
        # redraws either board
        flat_part = APP[APP.index("const FLAT_STYLE"):APP.index("function showGLFail")]
        for key in ("plastic:", "wood:", "city:"):
            self.assertIn(key, flat_part, f"the flat board needs its own {key[:-1]} palette")

    def test_each_style_builds_its_own_car(self):
        # the style is not only a tray colour: ABS miniature, die-cast classic
        # and brick toy are drawn by three different painters in both boards
        for name in ("function paintCarAbs(", "function paintCarDiecast(", "function paintCarBrick("):
            self.assertIn(name, APP, f"the flat board needs {name[:-1]}")
        self.assertIn('carKind: "abs"', APP)
        self.assertIn('carKind: "diecast"', APP)
        self.assertIn('carKind: "brick"', APP)
        # chrome trim on the classic, studs on the brick, and both in 3D too
        self.assertIn("function carStud(", APP)
        self.assertIn("function carBox(", APP)
        self.assertIn('kind === "diecast"', APP)
        self.assertIn('kind === "brick"', APP)
        self.assertIn("const kind = t.carKind || \"abs\"", APP)
        # the enamel shelf and the pastel shelf are not the plastic shelf
        pals = re.findall(r"cars: \{(.*?)\}", APP, re.S)
        self.assertGreaterEqual(len(pals), 3)
        self.assertEqual(len(set(pals)), 3, "each style must bring its own car colours")

    def test_a_tilt_is_possible_but_limited(self):
        self.assertIn("S.tilt", APP)
        self.assertIn("view.home.az - 0.34", APP, "the camera may only lean, never spin")

    def test_the_board_is_looked_at_from_high_up(self):
        # 71 degrees above the tray: the 6x6 grid still reads as a grid and the
        # cars stop hiding each other, while the flanks keep some form
        self.assertIn("const view = { az: 0.0, el: 1.24, azT: 0.0, elT: 1.24, home: { az: 0.0, el: 1.24 } };", APP)
        self.assertEqual(round(1.24 * 180 / 3.141592653589793), 71)

    def test_the_paint_has_a_clearcoat(self):
        # the three things that turn flat fills into a glossy moulding: a
        # two-lobe specular, a hard reflection band and a moulded bevel lip
        for name in ("function coatBand(", "function streakQuad(", "function rimLine(",
                     "function metalFill(", "function metalBox(", "function carGloss("):
            self.assertIn(name, APP, f"the flat board needs {name[:-1]}")
        self.assertIn("the moulded lip", APP, "every cap carries a bevel ring")
        self.assertIn("spec = gloss * (sp * sp * sp * 40 + Math.pow(sp, 15) * 235)", APP,
                      "a broad coat and a tight clearcoat, not one highlight")
        self.assertIn("Math.pow(1 - face, 4)", APP, "the rim of a rounding catches the light")

    def test_there_is_a_level_for_the_kid_and_for_the_parent(self):
        pars = [lv["par"] for lv in DATA["levels"]]
        self.assertLessEqual(min(pars), 4)
        self.assertGreaterEqual(max(pars), 30)


class AssetTests(unittest.TestCase):
    def test_sounds_exist(self):
        for name in ("slide", "tap", "undo", "horn", "clear", "bgm"):
            path = ROOT / "sounds" / f"{name}.mp3"
            self.assertTrue(path.is_file(), f"missing {path.name}")
            self.assertGreater(path.stat().st_size, 1000, f"{path.name} looks empty")

    def test_music_is_a_loop_sized_track(self):
        size = (ROOT / "sounds" / "bgm.mp3").stat().st_size
        self.assertGreater(size, 80_000, "the loop should be more than a blip")
        self.assertLess(size, 600_000, "keep the mini-app light")

    def test_vendored_three_is_the_one_that_ships(self):
        vendor = (ROOT / "src" / "vendor" / "three.min.js").read_text(encoding="utf-8")
        self.assertEqual(vendor.strip(), VENDOR.strip())


if __name__ == "__main__":
    unittest.main(verbosity=2)
