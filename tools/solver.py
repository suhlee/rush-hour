#!/usr/bin/env python3
"""Rush Hour (러시아워) exact solver — breadth-first search over board states.

Board model
-----------
* 6x6 grid, rows 0-5 top to bottom, cols 0-5 left to right.
* A vehicle is ``(row, col, length, horizontal)`` where ``(row, col)`` is its
  top-most (vertical) or left-most (horizontal) cell and ``length`` is 2 (car)
  or 3 (truck).
* The hero car is a horizontal 2-cell car sitting on row 2 (the exit row) and
  the puzzle is solved when it stands in the gate, the last two cells of that
  row (columns 4-5).  Driving out through the gate afterwards is the game's
  finish animation, not a move the player makes.
* One **move** = sliding one vehicle by any number of free cells along its own
  axis, which is how the board game counts moves.  ``par`` is therefore the
  minimum number of moves an expert could use.

Par therefore matches the classic move count of a puzzle: the slide that parks
 the red car in the gate is counted, the drive-out is not.

Everything here is dependency-free standard library so the same numbers can be
reproduced on any machine by ``python3 -m unittest``.
"""

from __future__ import annotations

from collections import deque
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Sequence, Tuple

SIZE = 6
EXIT_ROW = 2
EXIT_COL = SIZE  # the hero car leaves past column 5
CELLS = SIZE * SIZE


class Vehicle(NamedTuple):
    """One board piece."""

    row: int
    col: int
    length: int  # 2 = car, 3 = truck
    horizontal: bool

    @property
    def pos(self) -> int:
        return self.row * SIZE + self.col


class Move(NamedTuple):
    """Slide vehicle ``index`` by ``delta`` cells (negative = left/up)."""

    index: int
    delta: int


class Solution(NamedTuple):
    par: int
    moves: Tuple[Move, ...]
    states_visited: int
    complete: bool  # False when the search hit ``max_nodes``


def _mask(pos: int, length: int, horizontal: bool) -> int:
    m = 0
    for k in range(length):
        m |= 1 << (pos + k if horizontal else pos + SIZE * k)
    return m


def _hero_index(vehicles: Sequence[Vehicle]) -> int:
    """The hero car is always the first vehicle (``vehicles[0]``)."""
    if not vehicles:
        raise ValueError("empty board")
    v = vehicles[0]
    if not (v.horizontal and v.row == EXIT_ROW and v.length == 2):
        raise ValueError("vehicles[0] must be the hero: a horizontal length-2 car on row 2")
    return 0


def validate(vehicles: Sequence[Vehicle]) -> List[str]:
    """Return a list of layout problems; an empty list means the board is legal."""
    problems: List[str] = []
    occupied = 0
    for i, v in enumerate(vehicles):
        if v.length not in (2, 3):
            problems.append(f"vehicle {i}: length {v.length} must be 2 or 3")
        if v.row < 0 or v.col < 0:
            problems.append(f"vehicle {i}: negative coordinate {v.row},{v.col}")
        end_row = v.row if v.horizontal else v.row + v.length - 1
        end_col = v.col + v.length - 1 if v.horizontal else v.col
        if end_row >= SIZE or end_col >= SIZE:
            problems.append(
                f"vehicle {i}: runs off the board ({v.row},{v.col} len {v.length})"
            )
            continue
        m = _mask(v.pos, v.length, v.horizontal)
        if occupied & m:
            problems.append(f"vehicle {i}: overlaps another vehicle at {v.row},{v.col}")
        occupied |= m
    hero = vehicles[0] if vehicles else None
    if hero is None or not (hero.horizontal and hero.row == EXIT_ROW and hero.length == 2):
        problems.append("vehicles[0] must be the hero: a horizontal length-2 car on row 2")
    return problems


class Board:
    """Static move tables for one layout, reused across every BFS run."""

    def __init__(self, vehicles: Sequence[Vehicle]):
        self.vehicles: Tuple[Vehicle, ...] = tuple(vehicles)
        self.hero = _hero_index(self.vehicles)
        self.masks: List[List[int]] = []
        self.positions: List[List[int]] = []
        for v in self.vehicles:
            row_positions = range(0, SIZE - v.length + 1)
            if v.horizontal:
                positions = [v.row * SIZE + c for c in row_positions]
            else:
                positions = [r * SIZE + v.col for r in row_positions]
            self.positions.append(positions)
            self.masks.append([_mask(p, v.length, v.horizontal) for p in positions])
        self.start: Tuple[int, ...] = tuple(v.pos for v in self.vehicles)

    # -- state helpers -----------------------------------------------------
    def occupancy(self, state: Sequence[int]) -> int:
        occ = 0
        for i, p in enumerate(state):
            occ |= self.mask_of(i, p)
        return occ

    def mask_of(self, index: int, pos: int) -> int:
        v = self.vehicles[index]
        if v.horizontal:
            return _mask(pos, v.length, True)
        return _mask(pos, v.length, False)

    def escaped(self, state: Sequence[int]) -> bool:
        """True once the hero car stands in the gate (last cells of the exit row)."""
        hero_len = self.vehicles[self.hero].length
        return state[self.hero] % SIZE == SIZE - hero_len

    def lane_clear(self, state: Sequence[int]) -> bool:
        """True when nothing stands between the hero car and the gate."""
        hero = self.vehicles[self.hero]
        occ = self.occupancy(state)
        col = state[self.hero] % SIZE
        for c in range(col + hero.length, SIZE):
            if occ >> (EXIT_ROW * SIZE + c) & 1:
                return False
        return True

    # -- move generation ---------------------------------------------------
    def moves(self, state: Sequence[int], occ: Optional[int] = None) -> Iterator[Tuple[int, int]]:
        """Yield ``(index, delta)`` for every legal slide from ``state``."""
        if occ is None:
            occ = self.occupancy(state)
        for i, v in enumerate(self.vehicles):
            p = state[i]
            mi = self.mask_of(i, p)
            rest = occ ^ mi
            if v.horizontal:
                col = p % SIZE
                for d in range(1, SIZE - (col + v.length) + 1):
                    if (mi << d) & rest:
                        break
                    yield i, d
                for d in range(1, col + 1):
                    if (mi >> d) & rest:
                        break
                    yield i, -d
            else:
                row = p // SIZE
                for d in range(1, SIZE - (row + v.length) + 1):
                    if (mi << (SIZE * d)) & rest:
                        break
                    yield i, SIZE * d
                for d in range(1, row + 1):
                    if (mi >> (SIZE * d)) & rest:
                        break
                    yield i, -SIZE * d

    def apply(self, state: Sequence[int], index: int, delta: int) -> Tuple[int, ...]:
        new = list(state)
        new[index] += delta
        return tuple(new)

    # -- search ------------------------------------------------------------
    def solve(self, state: Optional[Sequence[int]] = None, max_nodes: int = 2_000_000) -> Solution:
        """Exact minimum number of slides from ``state`` (default: start)."""
        start = tuple(state) if state is not None else self.start
        if self.escaped(start):
            return Solution(0, (), 1, True)
        seen: Dict[Tuple[int, ...], Tuple[Optional[Tuple[int, ...]], int, int]] = {
            start: (None, 0, 0)
        }
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            if len(seen) > max_nodes:
                return Solution(-1, (), len(seen), False)
            occ = self.occupancy(cur)
            for index, delta in self.moves(cur, occ):
                nxt = self.apply(cur, index, delta)
                if nxt in seen:
                    continue
                seen[nxt] = (cur, index, delta)
                if self.escaped(nxt):
                    return Solution(self._depth(seen, nxt), self._path(seen, nxt), len(seen), True)
                queue.append(nxt)
        return Solution(-1, (), len(seen), True)  # exhausted: unsolvable

    @staticmethod
    def _depth(seen, node) -> int:
        depth = 0
        while seen[node][0] is not None:
            node = seen[node][0]
            depth += 1
        return depth

    @staticmethod
    def _path(seen, node) -> Tuple[Move, ...]:
        out: List[Move] = []
        while seen[node][0] is not None:
            prev, index, delta = seen[node]
            out.append(Move(index, delta))
            node = prev
        out.reverse()
        return tuple(out)

    def hint(self, state: Sequence[int], max_nodes: int = 2_000_000) -> Tuple[Optional[Move], int]:
        """First move of a shortest solution from ``state`` and its par."""
        sol = self.solve(state, max_nodes=max_nodes)
        if not sol.moves:
            return None, sol.par
        return sol.moves[0], sol.par

    def describe(self, move: Move) -> str:
        v = self.vehicles[move.index]
        axis = "right" if move.delta > 0 else "left"
        if not v.horizontal:
            axis = "down" if move.delta > 0 else "up"
        cells = abs(move.delta) // (1 if v.horizontal else SIZE)
        return f"vehicle {move.index} ({'H' if v.horizontal else 'V'}{v.length} @{v.row},{v.col}) {axis} {cells}"


def ascii_board(vehicles: Sequence[Vehicle], state: Optional[Sequence[int]] = None) -> str:
    """Render a board as text, handy for tests, diffs and README examples."""
    if state is None:
        state = [v.pos for v in vehicles]
    grid = [["." for _ in range(SIZE)] for _ in range(SIZE)]
    hero = _hero_index(vehicles)
    letters = iter("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    glyphs = ["X"] + [next(letters) for _ in range(len(vehicles) - 1)]
    for i, v in enumerate(vehicles):
        m = _mask(state[i], v.length, v.horizontal)
        for bit in range(CELLS):
            if m >> bit & 1:
                grid[bit // SIZE][bit % SIZE] = "X" if i == hero else glyphs[i]
    return "\n".join("".join(row) for row in grid)


def parse(puzzle: dict) -> Tuple[Vehicle, ...]:
    """Build vehicles from the JSON puzzle format (hero first)."""
    vehicles = []
    for v in puzzle["vehicles"]:
        vehicles.append(
            Vehicle(
                row=int(v["row"]),
                col=int(v["col"]),
                length=int(v["len"]),
                horizontal=v["dir"].upper().startswith("H"),
            )
        )
    return tuple(vehicles)


def solve_puzzle(puzzle: dict, max_nodes: int = 2_000_000) -> Solution:
    return Board(parse(puzzle)).solve(max_nodes=max_nodes)
