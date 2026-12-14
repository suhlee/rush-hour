#!/usr/bin/env python3
"""ASCII layout helpers for Rush Hour boards.

Reading a board is only 6 lines of text, which makes hand-designing levels and
writing tests pleasant::

    .AA.T.
    .B..T.
    XX.CT.
    .B.CDD
    ...E..
    ...E..

Every letter is one vehicle, repeated over each cell it occupies, and ``X`` is
the red hero car (horizontal, two cells, on the exit row).  ``.`` is asphalt.

    python3 tools/layout.py board.txt        # verify + print the exact par
    python3 tools/layout.py --stdin < board.txt
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from solver import SIZE, Board, Solution, Vehicle, ascii_board, validate  # noqa: E402

HERO = "X"


def _vehicle_from_cells(cells: Sequence[Tuple[int, int]]) -> Vehicle:
    rows = {r for r, _ in cells}
    cols = {c for _, c in cells}
    if len(rows) == 1:
        return Vehicle(min(rows), min(cols), len(cells), True)
    if len(cols) == 1:
        return Vehicle(min(rows), min(cols), len(cells), False)
    raise ValueError(f"cells {cells} are not in one row or one column")


def from_ascii(text: str) -> Tuple[Vehicle, ...]:
    lines = [line.strip() for line in textwrap.dedent(text).strip("\n").splitlines() if line.strip()]
    if len(lines) != SIZE:
        raise ValueError(f"need {SIZE} rows, got {len(lines)}")
    groups: Dict[str, List[Tuple[int, int]]] = {}
    for r, line in enumerate(lines):
        line = line.replace(" ", ".")
        if len(line) != SIZE:
            raise ValueError(f"row {r} has {len(line)} cells, need {SIZE}: {line!r}")
        for c, ch in enumerate(line):
            if ch != ".":
                groups.setdefault(ch, []).append((r, c))
    if HERO not in groups:
        raise ValueError("no hero car 'X' on the board")
    hero = _vehicle_from_cells(groups.pop(HERO))
    vehicles = [hero] + [_vehicle_from_cells(cells) for _, cells in sorted(groups.items())]
    problems = validate(vehicles)
    if problems:
        raise ValueError("; ".join(problems))
    return tuple(vehicles)


def to_ascii(vehicles: Sequence[Vehicle], state: Sequence[int] | None = None) -> str:
    return ascii_board(vehicles, state)


def solve_text(text: str, max_nodes: int = 2_000_000) -> Solution:
    return Board(from_ascii(text)).solve(max_nodes=max_nodes)


def main(argv: Sequence[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    text = sys.stdin.read() if argv[0] == "--stdin" else Path(argv[0]).read_text()
    vehicles = from_ascii(text)
    board = Board(vehicles)
    sol = board.solve()
    print(to_ascii(vehicles))
    print(f"vehicles: {len(vehicles)}  par: {sol.par}  states searched: {sol.states_visited}")
    if sol.moves:
        print("optimal line:")
        state = board.start
        for n, move in enumerate(sol.moves, 1):
            state = board.apply(state, move.index, move.delta)
            print(f"  {n:2d}. {board.describe(move)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
