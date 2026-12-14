"""Every level is legal, solvable, and its par is the exact optimum.

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from solver import Board, Vehicle, validate  # noqa: E402
from layout import from_ascii, to_ascii  # noqa: E402

DATA = json.loads((ROOT / "data" / "puzzles.json").read_text(encoding="utf-8"))
LEVELS = DATA["levels"]
SIZE = DATA["boardSize"]
EXIT_ROW = DATA["exitRow"]

# What each tier promises the player.
TIER_PAR_RANGE = {
    "beginner": (4, 8),
    "intermediate": (9, 15),
    "advanced": (16, 24),
    "expert": (25, 64),
}


def vehicles(level):
    return tuple(
        Vehicle(int(v["row"]), int(v["col"]), int(v["len"]), v["dir"] == "H")
        for v in level["vehicles"]
    )


class LadderTests(unittest.TestCase):
    def test_ladder_size(self):
        self.assertGreaterEqual(len(LEVELS), 30, "the ladder should hold 30~40 levels")
        self.assertLessEqual(len(LEVELS), 40)

    def test_ids_are_sequential(self):
        self.assertEqual([lv["id"] for lv in LEVELS], list(range(1, len(LEVELS) + 1)))

    def test_names_are_unique(self):
        names = [lv["name"] for lv in LEVELS]
        self.assertEqual(len(names), len(set(names)))

    def test_tiers_follow_the_difficulty_contract(self):
        for level in LEVELS:
            key = level["tier"]
            self.assertIn(key, TIER_PAR_RANGE)
            low, high = TIER_PAR_RANGE[key]
            with self.subTest(level=level["id"], tier=key, par=level["par"]):
                self.assertGreaterEqual(level["par"], low)
                self.assertLessEqual(level["par"], high)

    def test_numbers_only_go_up(self):
        pars = [lv["par"] for lv in LEVELS]
        self.assertEqual(pars, sorted(pars), "levels should get harder, never easier")
        tiers = [lv["tier"] for lv in LEVELS]
        order = ["beginner", "intermediate", "advanced", "expert"]
        self.assertEqual(tiers, sorted(tiers, key=order.index), "tiers should not interleave")

    def test_every_tier_is_represented(self):
        counts = {}
        for level in LEVELS:
            counts[level["tier"]] = counts.get(level["tier"], 0) + 1
        for key in TIER_PAR_RANGE:
            self.assertGreaterEqual(counts.get(key, 0), 6, f"{key} needs a real ladder")


class LayoutTests(unittest.TestCase):
    def test_every_board_is_legal(self):
        for level in LEVELS:
            with self.subTest(level=level["id"], name=level["name"]):
                self.assertEqual(validate(vehicles(level)), [])

    def test_hero_is_first_and_sits_on_the_exit_row(self):
        for level in LEVELS:
            hero = level["vehicles"][0]
            self.assertEqual(hero["id"], "X")
            self.assertEqual(hero["dir"], "H")
            self.assertEqual(hero["len"], 2)
            self.assertEqual(hero["row"], EXIT_ROW)

    def test_vehicle_ids_are_unique(self):
        for level in LEVELS:
            ids = [v["id"] for v in level["vehicles"]]
            self.assertEqual(len(ids), len(set(ids)), f"level {level['id']}")

    def test_no_two_levels_share_a_layout(self):
        seen = {}
        for level in LEVELS:
            signature = tuple(sorted(
                (v.row, v.col, v.length, v.horizontal) for v in vehicles(level)[1:]
            ))
            self.assertNotIn(signature, seen, f"level {level['id']} repeats level {seen.get(signature)}")
            seen[signature] = level["id"]

    def test_layouts_are_varied(self):
        """"No near-copies": consecutive levels must differ in more than one car."""
        sigs = [
            {(v.row, v.col, v.length, v.horizontal) for v in vehicles(lv)[1:]}
            for lv in LEVELS
        ]
        for i in range(1, len(sigs)):
            overlap = len(sigs[i] & sigs[i - 1]) / max(len(sigs[i] | sigs[i - 1]), 1)
            self.assertLess(overlap, 0.75, f"levels {i} and {i + 1} look almost the same")


class SolverTests(unittest.TestCase):
    def test_par_is_the_exact_optimum(self):
        """Breadth-first search must reproduce every stored par."""
        for level in LEVELS:
            board = Board(vehicles(level))
            sol = board.solve()
            with self.subTest(level=level["id"], name=level["name"], par=level["par"]):
                self.assertTrue(sol.complete)
                self.assertEqual(sol.par, level["par"])
                self.assertEqual(len(sol.moves), level["par"])
                self.assertTrue(board.escaped(self._replay(board, sol.moves)))

    @staticmethod
    def _replay(board, moves):
        state = board.start
        for move in moves:
            state = board.apply(state, move.index, move.delta)
        return state

    def test_solution_line_is_legal(self):
        for level in LEVELS:
            board = Board(vehicles(level))
            sol = board.solve()
            state = board.start
            for move in sol.moves:
                legal = {(i, d) for i, d in board.moves(state)}
                with self.subTest(level=level["id"], move=board.describe(move)):
                    self.assertIn((move.index, move.delta), legal)
                state = board.apply(state, move.index, move.delta)

    def test_gate_par_convention(self):
        """One car in the way = one slide plus one slide into the gate."""
        text = """
        ......
        ....B.
        XX..B.
        ......
        ......
        ......
        """
        board = Board(from_ascii(text))
        self.assertEqual(board.solve().par, 2)

    def test_unsolvable_board_is_reported(self):
        # a length-3 truck parked across the exit row with no room to go
        text = """
        ....A.
        ....A.
        XX..A.
        ....B.
        ....B.
        ....B.
        """
        board = Board(from_ascii(text))
        sol = board.solve()
        self.assertEqual(sol.par, -1)
        self.assertTrue(sol.complete)

    def test_lane_clear_is_not_the_goal(self):
        board = Board(from_ascii("""
        ......
        ....B.
        XX..B.
        ......
        ......
        ......
        """))
        sol = board.solve()
        # the optimal line ends with the hero's slide into the gate; one move
        # earlier the lane is already open, but the puzzle is not finished
        outside = board.start
        for move in sol.moves[:-1]:
            outside = board.apply(outside, move.index, move.delta)
        self.assertEqual(sol.moves[-1].index, 0)
        self.assertTrue(board.lane_clear(outside))
        self.assertFalse(board.escaped(outside))


class LayoutRoundTripTests(unittest.TestCase):
    def test_ascii_round_trip(self):
        for level in LEVELS:
            vs = vehicles(level)
            again = from_ascii(to_ascii(vs))
            self.assertEqual(
                sorted((v.row, v.col, v.length, v.horizontal) for v in vs),
                sorted((v.row, v.col, v.length, v.horizontal) for v in again),
                f"level {level['id']}",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
