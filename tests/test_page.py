"""The shipped page stays in sync with the data and the rules of a mini-app.

A mini-app runs cut off from the network, cannot show alert/confirm/prompt, and
must carry everything it needs. These checks fail the build if the page drifts
from `data/puzzles.json`, starts reaching outside, or loses the pieces that make
it work on an iPhone screen.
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


class MiniAppRuleTests(unittest.TestCase):
    def test_no_external_requests(self):
        urls = re.findall(r'(?:src|href)\s*=\s*"([^"]+)"', PAGE)
        remote = [u for u in urls if u.startswith(("http:", "https:", "//"))]
        self.assertEqual(remote, [], "a mini-app must not load anything from the network")
        self.assertNotIn("fetch(", PAGE)
        self.assertNotIn("@import", PAGE)

    def test_no_blocking_dialogs(self):
        for call in ("alert(", "confirm(", "prompt("):
            self.assertNotIn(call, PAGE, f"{call} shows nothing in a mini-app")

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
        self.assertNotIn("AudioContext", PAGE, "the iPhone screen has no AudioContext; files play")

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

if __name__ == "__main__":
    unittest.main(verbosity=2)
