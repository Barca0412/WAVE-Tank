"""Batch simulation harness.

Usage:
    python sim.py                         # default sweep vs all 3 training bots
    python sim.py --map classic --bot azure-hunter --count 3
    python sim.py --set stunManhattan=7 dodgeRange=12
    python sim.py --map classic public-map-1 --bot nova-scout azure-hunter

Reads tank.js from the working directory. `--set K=V` mutates the PARAMS block
in-memory before submitting, without editing the file on disk.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import agentank

DEFAULT_MAPS = ["classic"]
DEFAULT_BOTS = ["nova-scout", "azure-hunter", "crimson-bastion"]

PARAMS_BLOCK_RE = re.compile(r"var PARAMS = \{([^}]+)\};", re.DOTALL)


def override_params(code: str, overrides: dict[str, str]) -> str:
    """Substitute individual PARAMS keys inside the source. Values are literals
    (numbers or strings) — we don't parse JS, just replace `key: <old>` with
    `key: <new>` line-by-line."""
    match = PARAMS_BLOCK_RE.search(code)
    if not match:
        raise RuntimeError("Could not locate `var PARAMS = { ... };` in tank.js.")
    block = match.group(1)
    for key, value in overrides.items():
        # Match `key: <numeric literal>` — stops before comma, newline, comment,
        # or whitespace so inline `// ...` doesn't get slurped into the value.
        pattern = re.compile(rf"(\b{re.escape(key)}\s*:\s*)(-?\d+(?:\.\d+)?)")
        if not pattern.search(block):
            raise KeyError(f"PARAMS.{key} not found or non-numeric in tank.js.")
        block = pattern.sub(rf"\g<1>{value}", block, count=1)
    return code[: match.start(1)] + block + code[match.end(1) :]


def parse_overrides(pairs: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            sys.exit(f"--set expects KEY=VALUE, got: {pair!r}")
        key, _, value = pair.partition("=")
        out[key.strip()] = value.strip()
    return out


def summarize_replay(replay: dict) -> dict:
    """Extract the metrics we care about from a raw simulation response."""
    rd = replay["replayData"]
    records = rd["replay"]["records"]
    counter: Counter = Counter()
    for tick in records:
        for ev in tick:
            counter[f"{ev.get('action')}:{ev.get('type', '')}"] += 1
    my_runtime = rd["replay"]["meta"]["players"][0].get("runTime")
    return {
        "winner": replay["winner"],
        "won": replay["winner"] == "me",
        "reason": replay["resultReason"],
        "ticks": len(records),
        "excitement": rd.get("excitementScore", 0),
        "bullets": counter.get("created:bullet", 0),
        "bombs": counter.get("placed:bomb", 0),
        "skills": counter.get("cast:skill", 0),
        "stars": counter.get("collected:star", 0),
        "runtime_ms": my_runtime,
    }


def run_matrix(code: str, maps: list[str], bots: list[str], count: int) -> list[dict]:
    rows: list[dict] = []
    for map_id in maps:
        for bot in bots:
            for i in range(count):
                res = agentank.simulate(code, opponent_id=bot, map_id=map_id)
                row = summarize_replay(res)
                row["map"] = map_id
                row["bot"] = bot
                row["seed"] = i
                rows.append(row)
                mark = "OK" if row["won"] else "!!"
                print(
                    f"  [{mark}] {map_id:<15} vs {bot:<18} "
                    f"ticks={row['ticks']:>3} bul={row['bullets']:>2} "
                    f"skl={row['skills']:>2} bmb={row['bombs']:>2} "
                    f"star={row['stars']:>2} reason={row['reason']}"
                )
    return rows


def print_summary(rows: list[dict]) -> None:
    wins = sum(1 for r in rows if r["won"])
    total = len(rows)
    per_bot: dict[str, list[dict]] = defaultdict(list)
    per_map: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        per_bot[r["bot"]].append(r)
        per_map[r["map"]].append(r)

    def rate(rs: list[dict]) -> str:
        w = sum(1 for r in rs if r["won"])
        return f"{w}/{len(rs)} ({100 * w / len(rs):.0f}%)"

    print("\n--- summary ---")
    print(f"overall: {rate(rows)}  ({wins} wins / {total} matches)")
    for bot, rs in per_bot.items():
        print(f"  vs {bot:<18} {rate(rs)}")
    for m, rs in per_map.items():
        print(f"  on {m:<18} {rate(rs)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tank", default="tank.js", help="Path to tank source file.")
    ap.add_argument("--map", nargs="+", default=DEFAULT_MAPS)
    ap.add_argument("--bot", nargs="+", default=DEFAULT_BOTS)
    ap.add_argument("--count", type=int, default=1, help="Sims per matchup.")
    ap.add_argument(
        "--set",
        nargs="*",
        default=[],
        metavar="KEY=VALUE",
        help="Override PARAMS entries before simulating.",
    )
    ap.add_argument("--json", help="Optional output JSON path for the raw rows.")
    args = ap.parse_args()

    code = Path(args.tank).read_text()
    overrides = parse_overrides(args.set)
    if overrides:
        code = override_params(code, overrides)
        print(f"applied overrides: {overrides}")

    rows = run_matrix(code, args.map, args.bot, args.count)
    print_summary(rows)

    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=2))
        print(f"wrote {args.json}")

    # Non-zero exit if any match lost — useful for CI gating.
    return 0 if all(r["won"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
