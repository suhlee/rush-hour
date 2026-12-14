#!/usr/bin/env python3
"""Build ``data/puzzles.json`` — the level ladder shipped with the game.

Candidate layouts come from the CC0 *rush-hour-corpus* (its6ueq), which stores
6x6 boards as ``[row, col, length, "H"|"V"]`` with the target car first and a
proven optimal move count for every board.  We do not trust that number: every
layout that is kept is re-solved here by ``tools/solver.py`` and only accepted
when our own breadth-first search agrees on the par.  Scoring below only
decides *which* verified board looks nicest on a phone screen.

Par convention
--------------
A move is one vehicle sliding any distance along its axis, and the count stops
when the red car stands in the gate; the drive-out animation is not a move.
That is exactly the corpus metric, so ``solver par == corpus par`` must hold for
every puzzle kept - and it is re-checked here, never assumed.

    python3 tools/gen_puzzles.py --corpus ~/rush-hour-corpus/data/6x6
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from solver import Board, Vehicle, validate  # noqa: E402

SIZE = 6
EXIT_ROW = 2

# How many puzzles per tier and which par each one should have.
TIERS: Sequence[Tuple[str, str, Sequence[int]]] = (
    ("beginner", "입문", (4, 4, 5, 5, 6, 6, 7, 7, 8, 8)),
    ("intermediate", "중급", (9, 9, 10, 10, 11, 12, 13, 14, 15, 15)),
    ("advanced", "고급", (16, 17, 18, 19, 20, 21, 22, 24)),
    ("expert", "전문가", (26, 28, 30, 32, 34, 36, 38, 40)),
)

NAMES: Sequence[str] = (
    # 입문
    "첫 번째 골목", "아침 주차장", "빨간 차의 산책", "좁은 틈", "신호등 고장",
    "골목길 대소동", "주차장 탈출", "한 칸만 비켜줘", "막힌 사거리", "문 앞의 트럭",
    # 중급
    "출구는 저쪽", "뒤엉킨 아침", "트럭 세 대", "골목의 비밀", "두 칸 뒤",
    "회전 교차로", "옆자리 손님", "막다른 길", "세 번 접기", "마지막 신호",
    # 고급
    "주차 전쟁", "겹겹의 문", "톱니바퀴", "빗장 풀기", "사슬 반응", "미로의 심장",
    "줄서기", "밤의 골목",
    # 전문가
    "크라켄", "지하 주차장", "맞물린 톱니", "무중력 주차", "십이지 미로", "철의 미궁",
    "끝나지 않는 밤", "러시아워",
)

# Body colours for the non-hero vehicles (the hero is always red).
PALETTE: Sequence[str] = (
    "amber", "sky", "mint", "violet", "orange", "indigo",
    "pink", "lime", "plum", "teal", "olive", "slate",
)


def load_corpus(path: Path) -> Dict[int, List[dict]]:
    boards: Dict[int, List[dict]] = {}
    for file in sorted(path.glob("par-*.json")):
        data = json.loads(file.read_text())
        boards[int(data["par"])] = data["boards"]
    return boards


def vehicles_of(board: dict) -> Tuple[Vehicle, ...]:
    return tuple(Vehicle(r, c, ln, d == "H") for r, c, ln, d in board["cars"])


def signature(vehicles: Sequence[Vehicle]) -> set:
    """Where each non-hero vehicle sits, ignoring letters (for de-duplication)."""
    return {(v.row, v.col, v.length, v.horizontal) for v in vehicles[1:]}


def similarity(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def score(board: dict, vehicles: Sequence[Vehicle], target_vehicles: float) -> float:
    """Aesthetic score: this only picks *which* verified board to show."""
    if board["exit"] != EXIT_ROW:
        return -1e9
    if validate(vehicles):
        return -1e9
    n = len(vehicles)
    trucks = sum(1 for v in vehicles if v.length == 3)
    horiz = sum(1 for v in vehicles if v.horizontal)
    vert = n - horiz
    filled = sum(v.length for v in vehicles)
    s = 0.0
    s -= abs(n - target_vehicles) * 1.3      # 8~12 vehicles read best on a phone
    s += min(trucks, 2) * 1.4                # a couple of trucks make it chunky
    s -= abs(horiz - vert) * 0.35            # mix both directions
    s -= abs(filled - 26) * 0.12             # packed but with room to slide
    hero_col = vehicles[0].col
    s -= abs(hero_col - 1.2) * 0.25          # hero on the left half looks tidiest
    # Prefer cars that leave the middle of the board busy.
    middle = sum(
        1 for v in vehicles for k in range(v.length)
        if 1 <= (v.row + (0 if v.horizontal else k)) <= 4
        and 1 <= (v.col + (k if v.horizontal else 0)) <= 4
    )
    s += middle * 0.08
    return s


def build(corpus_dir: Path, seed: int = 20261214) -> dict:
    corpus = load_corpus(corpus_dir)
    rng = random.Random(seed)
    used: set = set()
    chosen_signatures: List[set] = []
    levels: List[dict] = []
    level_id = 0
    name_i = 0
    for tier_key, tier_name, pars in TIERS:
        target_vehicles = {"beginner": 8.6, "intermediate": 9.2, "advanced": 9.6, "expert": 10.4}[tier_key]
        for par in pars:
            source_par = par  # the corpus metric matches ours: gate counts, drive-out does not
            candidates = [b for b in corpus.get(source_par, []) if b["exit"] == EXIT_ROW]
            if not candidates:
                raise SystemExit(f"corpus has no row-2 boards for par {source_par}")
            rng.shuffle(candidates)
            candidates.sort(key=lambda b: score(b, vehicles_of(b), target_vehicles), reverse=True)
            chosen = None
            for board in candidates:
                key = tuple(tuple(x) for x in board["cars"])
                if key in used:
                    continue
                vehicles = vehicles_of(board)
                if validate(vehicles):
                    continue
                sig = signature(vehicles)
                # Keep the ladder visually varied: no near-copies of earlier levels.
                if any(similarity(sig, other) > 0.34 for other in chosen_signatures):
                    continue
                sol = Board(vehicles).solve()
                if not sol.complete or sol.par != par:
                    # Our own search disagrees with the corpus: never ship it.
                    print(f"  ! skip par {par}: solver said {sol.par}", file=sys.stderr)
                    continue
                chosen = (board, vehicles, key, sig)
                break
            if chosen is None:
                raise SystemExit(f"could not verify a board for par {par}")
            board, vehicles, key, sig = chosen
            used.add(key)
            chosen_signatures.append(sig)
            level_id += 1
            payload = []
            for i, v in enumerate(vehicles):
                payload.append({
                    "id": "X" if i == 0 else chr(ord("A") + i - 1),
                    "row": v.row,
                    "col": v.col,
                    "len": v.length,
                    "dir": "H" if v.horizontal else "V",
                    "color": "red" if i == 0 else PALETTE[(i - 1) % len(PALETTE)],
                })
            levels.append({
                "id": level_id,
                "tier": tier_key,
                "tierName": tier_name,
                "name": NAMES[name_i],
                "par": par,
                "vehicles": payload,
            })
            name_i += 1
    tiers = [
        {"key": key, "name": name, "count": sum(1 for lv in levels if lv["tier"] == key)}
        for key, name, _ in TIERS
    ]
    return {
        "game": "러시아워",
        "boardSize": SIZE,
        "exitRow": EXIT_ROW,
        "parNote": "par = minimum slides, hero reaching the gate; the exit drive is the finish animation",
        "source": "layouts from the CC0 rush-hour-corpus (its6ueq), every par re-verified by tools/solver.py",
        "tiers": tiers,
        "levels": levels,
    }


def ascii_of(level: dict) -> str:
    grid = [["." for _ in range(SIZE)] for _ in range(SIZE)]
    for v in level["vehicles"]:
        for k in range(v["len"]):
            r = v["row"] + (0 if v["dir"] == "H" else k)
            c = v["col"] + (k if v["dir"] == "H" else 0)
            grid[r][c] = v["id"]
    return "\n".join("".join(row) for row in grid)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", type=Path, default=Path.home() / "rush-hour-corpus/data/6x6")
    ap.add_argument("--out", type=Path, default=ROOT / "data/puzzles.json")
    ap.add_argument("--show", action="store_true", help="print every chosen board")
    args = ap.parse_args()
    data = build(args.corpus)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {args.out} with {len(data['levels'])} levels")
    if args.show:
        for lv in data["levels"]:
            print(f"\n#{lv['id']:02d} {lv['tierName']} par {lv['par']} · {lv['name']} · {len(lv['vehicles'])}대")
            print(ascii_of(lv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
