"""Parameter search over PARAMS entries in tank.js.

Reads a search space from search_space.json (a dict of {param: [values]}) or
inline via --search KEY=v1,v2,v3. Runs N simulations per combo across the
configured map/opponent matrix, scores each combo, writes the best to
best_params.json plus a CSV log.

Two search modes:
  --mode grid    (default) Cartesian product of all listed values.
  --mode random  Uniform sample from the same lists.

Simulation cost note: N combos × M matchups × K sims × ~2s cooldown. Estimate
before you run: `--dry-run` prints the plan without touching the API.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sim as sim_module


@dataclass
class Score:
    win_rate: float
    avg_ticks_wins: float   # fewer ticks-to-win is better; 999 if no wins
    avg_runtime_ms: float

    def as_tuple(self) -> tuple[float, float, float]:
        # Sort key: maximise wins, then minimise ticks-to-win, then runtime.
        return (self.win_rate, -self.avg_ticks_wins, -self.avg_runtime_ms)


def load_search_space(inline: list[str], path: Path | None) -> dict[str, list[Any]]:
    if inline:
        space: dict[str, list[Any]] = {}
        for entry in inline:
            key, _, values = entry.partition("=")
            if not values:
                sys.exit(f"--search expects KEY=v1,v2,..., got: {entry!r}")
            space[key.strip()] = [v.strip() for v in values.split(",")]
        return space
    if path and path.exists():
        return json.loads(path.read_text())
    sys.exit(
        "No search space. Provide --search KEY=v1,v2 or create search_space.json."
    )


def generate_combos(
    space: dict[str, list[Any]], mode: str, samples: int
) -> list[dict[str, Any]]:
    keys = list(space.keys())
    lists = [space[k] for k in keys]
    if mode == "grid":
        return [dict(zip(keys, combo)) for combo in itertools.product(*lists)]
    # random sampling with replacement, deduplicated
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for _ in range(samples * 3):  # over-sample to hit `samples` unique
        pick = tuple(random.choice(lst) for lst in lists)
        if pick in seen:
            continue
        seen.add(pick)
        out.append(dict(zip(keys, pick)))
        if len(out) >= samples:
            break
    return out


def score_rows(rows: list[dict]) -> Score:
    wins = [r for r in rows if r["won"]]
    win_rate = len(wins) / max(1, len(rows))
    avg_ticks = sum(r["ticks"] for r in wins) / len(wins) if wins else 999.0
    runtimes = [r["runtime_ms"] for r in rows if r.get("runtime_ms") is not None]
    avg_rt = sum(runtimes) / len(runtimes) if runtimes else 0.0
    return Score(win_rate, avg_ticks, avg_rt)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tank", default="tank.js")
    ap.add_argument("--mode", choices=("grid", "random"), default="grid")
    ap.add_argument("--samples", type=int, default=8, help="random-mode sample count.")
    ap.add_argument(
        "--search",
        nargs="*",
        default=[],
        metavar="KEY=v1,v2,...",
        help="Inline search space. Overrides search_space.json.",
    )
    ap.add_argument(
        "--space-file", default="search_space.json", help="JSON file with search space."
    )
    ap.add_argument("--map", nargs="+", default=["classic"])
    ap.add_argument("--bot", nargs="+", default=sim_module.DEFAULT_BOTS)
    ap.add_argument("--count", type=int, default=1, help="Sims per matchup.")
    ap.add_argument("--csv", default="evolve_log.csv")
    ap.add_argument("--best", default="best_params.json")
    ap.add_argument("--dry-run", action="store_true", help="Print plan, no API calls.")
    args = ap.parse_args()

    space = load_search_space(args.search, Path(args.space_file))
    combos = generate_combos(space, args.mode, args.samples)
    sims_per_combo = len(args.map) * len(args.bot) * args.count
    total = len(combos) * sims_per_combo
    est_seconds = total * 2.5  # includes cooldown
    print(f"search space keys : {list(space.keys())}")
    print(f"combos            : {len(combos)}  (mode={args.mode})")
    print(f"sims per combo    : {sims_per_combo}")
    print(f"total sims        : {total}")
    print(f"eta (with cool)   : ~{est_seconds/60:.1f} min")

    if args.dry_run:
        print("\ncombos:")
        for c in combos:
            print(f"  {c}")
        return 0

    code_base = Path(args.tank).read_text()
    with open(args.csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["combo_id", "params", "win_rate", "avg_ticks_wins", "avg_runtime_ms"])

        results: list[tuple[Score, dict[str, Any]]] = []
        started = time.time()
        for i, combo in enumerate(combos):
            print(f"\n[{i+1}/{len(combos)}] {combo}")
            overrides = {k: str(v) for k, v in combo.items()}
            code = sim_module.override_params(code_base, overrides)
            rows = sim_module.run_matrix(code, args.map, args.bot, args.count)
            score = score_rows(rows)
            print(
                f"  score: win={score.win_rate:.2f}  "
                f"ticks_to_win={score.avg_ticks_wins:.1f}  "
                f"rt={score.avg_runtime_ms:.0f}ms"
            )
            writer.writerow(
                [i, json.dumps(combo), score.win_rate, score.avg_ticks_wins, score.avg_runtime_ms]
            )
            f.flush()
            results.append((score, combo))

        elapsed = time.time() - started
        print(f"\ndone in {elapsed/60:.1f} min")

    results.sort(key=lambda pair: pair[0].as_tuple(), reverse=True)
    best_score, best_combo = results[0]
    print(f"\nbest: {best_combo}")
    print(
        f"  win_rate={best_score.win_rate:.2f}  "
        f"ticks_to_win={best_score.avg_ticks_wins:.1f}  "
        f"runtime={best_score.avg_runtime_ms:.0f}ms"
    )
    Path(args.best).write_text(
        json.dumps(
            {
                "params": best_combo,
                "score": {
                    "win_rate": best_score.win_rate,
                    "avg_ticks_wins": best_score.avg_ticks_wins,
                    "avg_runtime_ms": best_score.avg_runtime_ms,
                },
            },
            indent=2,
        )
    )
    print(f"wrote {args.best} and {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
