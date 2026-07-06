"""Detect known failure patterns in an archived loss replay.

Reads a raw replay JSON (as produced by watch.py under matches/) and returns
a list of pattern signatures the loss matches. Signatures let the evolver
recognise recurring bugs across many matches without re-reading each replay.

Usage:
    python analyze_loss.py matches/mat_xxx.json
    python analyze_loss.py --all               # scan every file in matches/

Also invokable as a module by watch.py to append INSIGHTS.md automatically.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Signature:
    key: str
    reason: str        # human-readable one-liner explaining what we found
    severity: str      # "high" (definite bug) or "medium" (heuristic hint)


# ---------- detectors ------------------------------------------------------

def _extract(replay: dict) -> dict:
    """Pull the fields we need out of a raw replay bundle."""
    rd = replay.get("replayData", {}) or replay.get("summary", {}).get("replayData", {})
    rep = rd.get("replay", {}) if isinstance(rd, dict) else {}
    meta = rep.get("meta", {})
    players = meta.get("players", [])
    my_pid = players[0]["tank"]["id"] if players else None
    opp_pid = players[1]["tank"]["id"] if len(players) > 1 else None
    return {
        "records": rep.get("records", []),
        "meta": meta,
        "my_pid": my_pid,
        "opp_pid": opp_pid,
        "my_start": players[0]["tank"]["position"] if players else None,
        "opp_start": players[1]["tank"]["position"] if len(players) > 1 else None,
        "star_pos": _first_star(rep.get("records", [])),
        "reason": meta.get("result", {}).get("reason", ""),
        "map_size": _map_size(rd),
    }


def _first_star(records: list) -> list[int] | None:
    if not records:
        return None
    for ev in records[0]:
        if ev.get("type") == "star" and ev.get("action") == "created":
            return ev.get("position")
    return None


def _map_size(rd: dict) -> tuple[int, int] | None:
    m = rd.get("map", {}).get("map")
    if not m:
        return None
    return (len(m), len(m[0]) if m else 0)


def _my_actions(records: list, my_pid: str) -> list:
    out = []
    for i, tick in enumerate(records):
        for ev in tick:
            if ev.get("objectId") == my_pid and ev.get("type") == "tank":
                out.append((i, ev.get("action"), ev.get("direction", "") or ev.get("position")))
    return out


def detect_high_turn_ratio(ctx: dict) -> Signature | None:
    """Turns >> goes in a short match = sidestep/fire oscillation."""
    actions = _my_actions(ctx["records"], ctx["my_pid"])
    turns = sum(1 for a in actions if a[1] == "turn")
    goes = sum(1 for a in actions if a[1] == "go")
    if len(ctx["records"]) <= 30 and turns >= 5 and turns > goes:
        return Signature(
            key="high_turn_ratio",
            reason=f"turns={turns} > goes={goes} in {len(ctx['records'])} frames (probable sidestep/fire oscillation)",
            severity="high",
        )
    return None


def detect_two_consecutive_turns_before_death(ctx: dict) -> Signature | None:
    """The specific pattern behind Tank-B9A2K7 losses: 2 turns in a row, no go,
    then crash. Should be fully covered by V6 sidestep turn-cost ordering."""
    actions = _my_actions(ctx["records"], ctx["my_pid"])
    if len(actions) < 3:
        return None
    tail = actions[-6:]
    # look for pattern: (turn, turn, crashed) at the end
    kinds = [a[1] for a in tail]
    if len(kinds) >= 3 and kinds[-1] == "crashed" and kinds[-2] == "turn" and kinds[-3] == "turn":
        return Signature(
            key="two_turns_then_crash",
            reason="2 consecutive turns immediately before death — V6 turn-cost fix may not have applied here",
            severity="high",
        )
    return None


def detect_star_race_hopeless(ctx: dict) -> Signature | None:
    """We chased a star the enemy could reach much faster."""
    if not (ctx["star_pos"] and ctx["my_start"] and ctx["opp_start"]):
        return None
    def md(a, b): return abs(a[0]-b[0]) + abs(a[1]-b[1])
    my_dist = md(ctx["my_start"], ctx["star_pos"])
    opp_dist = md(ctx["opp_start"], ctx["star_pos"])
    if opp_dist + 3 <= my_dist and ctx["reason"] in ("crashed", "star"):
        return Signature(
            key="star_race_hopeless",
            reason=f"star at {ctx['star_pos']}: me={my_dist} tiles, enemy={opp_dist} tiles — should have abandoned (V7 starRaceGiveUpMargin should cover)",
            severity="medium",
        )
    return None


def detect_close_kill(ctx: dict) -> Signature | None:
    """Died to a bullet fired at Manhattan <= 2. Suggests we should have
    sidestepped instead of turning to fire (V7 closeQuartersSidestepDist)."""
    records = ctx["records"]
    if not records:
        return None
    # find last position for us and the bullet that killed us
    last_pos = ctx["my_start"]
    for tick in records:
        for ev in tick:
            if ev.get("objectId") == ctx["my_pid"] and ev.get("action") == "go":
                last_pos = ev.get("position", last_pos)
    # look at the last few ticks for a bullet crash on us
    for tick in records[-3:]:
        for ev in tick:
            if ev.get("type") == "bullet" and ev.get("action") == "crashed":
                bp = ev.get("position") or []
                if len(bp) == 2 and last_pos and (bp[0] == last_pos[0] or bp[1] == last_pos[1]):
                    return Signature(
                        key="close_range_kill",
                        reason=f"bullet crashed at {bp}, we were at {last_pos} — close-range fire we couldn't dodge",
                        severity="medium",
                    )
    return None


DETECTORS = [
    detect_high_turn_ratio,
    detect_two_consecutive_turns_before_death,
    detect_star_race_hopeless,
    detect_close_kill,
]


def analyze(replay: dict) -> list[Signature]:
    ctx = _extract(replay)
    hits = []
    for det in DETECTORS:
        try:
            sig = det(ctx)
        except Exception as exc:  # noqa: BLE001
            print(f"  detector {det.__name__} raised {exc}", file=sys.stderr)
            continue
        if sig:
            hits.append(sig)
    return hits


# ---------- INSIGHTS.md writer --------------------------------------------

INSIGHTS_MD = Path("INSIGHTS.md")


def append_insights(url_id: str, opponent: str, hits: list[Signature]) -> None:
    if not hits:
        return
    header_needed = not INSIGHTS_MD.exists()
    with INSIGHTS_MD.open("a") as f:
        if header_needed:
            f.write("# Loss pattern insights\n\n")
            f.write("Auto-generated by analyze_loss.py. One row per detected signature.\n\n")
            f.write("| match | opp | signature | severity | detail |\n")
            f.write("|-------|-----|-----------|----------|--------|\n")
        for sig in hits:
            f.write(
                f"| [{url_id[:12]}](https://agentank.ai/history/{url_id}) | "
                f"{opponent} | `{sig.key}` | {sig.severity} | {sig.reason} |\n"
            )


# ---------- CLI ------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--all", action="store_true", help="Scan every file under matches/.")
    args = ap.parse_args()

    paths: list[Path] = []
    if args.all:
        paths = sorted(Path("matches").glob("*.json"))
    else:
        paths = [Path(f) for f in args.files]

    if not paths:
        sys.exit("Give at least one replay path, or use --all.")

    aggregate: Counter = Counter()
    for path in paths:
        try:
            replay = json.loads(path.read_text())
        except Exception as exc:  # noqa: BLE001
            print(f"{path}: parse error: {exc}")
            continue
        hits = analyze(replay)
        opp = ""
        # try to pull opponent from match record
        m = replay.get("match", {}) or {}
        opp = m.get("winnerTankName") or m.get("defenderTankName") or "?"
        url_id = m.get("urlId") or path.stem
        print(f"\n{path.name}: {len(hits)} signature(s)")
        for h in hits:
            print(f"  [{h.severity}] {h.key}: {h.reason}")
            aggregate[h.key] += 1
        if hits:
            append_insights(url_id, opp, hits)

    if aggregate:
        print("\n=== aggregate signature counts ===")
        for k, n in aggregate.most_common():
            print(f"  {k:<32} {n}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
