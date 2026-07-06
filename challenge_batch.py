"""Run N ranked challenges in a row and aggregate results for post-run analysis.

Usage:
    python challenge_batch.py --count 10 --map arena
    python challenge_batch.py --count 5 --map arena --gap 5

Each challenge is a real ranked match: creates a permanent record and
updates ELO. Handles cooldown, saves replays under matches/, prints a
summary at the end.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import agentank


def summarize_replay(resp: dict, my_tank_id: int) -> dict:
    """Extract the metrics we care about from a challenge response."""
    rd = resp.get("replayData", {})
    replay = rd.get("replay", {}) if isinstance(rd, dict) else {}
    records = replay.get("records", []) if isinstance(replay, dict) else []
    counter: Counter = Counter()
    for tick in records:
        for ev in tick:
            counter[f"{ev.get('action')}:{ev.get('type', '')}"] += 1

    role = "challenger" if resp.get("challengerTankId") == my_tank_id else "defender"
    opp_role = "defender" if role == "challenger" else "challenger"
    opp_name = resp.get(f"{opp_role}TankName", "?")
    won = resp.get("winnerTankId") == my_tank_id

    my_delta = 0
    my_after_score = None
    for rc in resp.get("rankChanges", []) or []:
        if rc.get("tankId") == my_tank_id:
            my_delta = rc.get("delta", 0)
            my_after_score = rc.get("afterRankScore")
            break

    return {
        "won": won,
        "reason": resp.get("resultReason"),
        "opponent_name": opp_name,
        "match_url_id": resp.get("urlId"),
        "human_replay_url": f"https://agentank.ai/history/{resp.get('urlId','')}",
        "map_id": resp.get("mapId"),
        "ticks": len(records),
        "excitement": rd.get("excitementScore", 0) if isinstance(rd, dict) else 0,
        "bullets_fired": counter.get("created:bullet", 0),
        "bombs_placed": counter.get("placed:bomb", 0),
        "skills_cast": counter.get("cast:skill", 0),
        "stars_collected": counter.get("collected:star", 0),
        "rank_delta": my_delta,
        "rank_score_after": my_after_score,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--map", default="arena")
    ap.add_argument("--gap", type=int, default=3, help="Seconds between challenges.")
    ap.add_argument("--save-dir", default="matches")
    args = ap.parse_args()

    save_dir = Path(args.save_dir)
    save_dir.mkdir(exist_ok=True)

    # Snapshot pre-run state.
    tank_info = agentank.get_tank()
    my_tank_id = tank_info["tank"]["id"]
    start_state = {k: tank_info["tank"].get(k) for k in
                   ("elo", "wins", "losses", "rankScore", "rankPoints",
                    "rankTier", "rankDivision", "placementMatches")}
    print(f"pre-run state: {start_state}\n")

    results: list[dict] = []
    print(f"Starting {args.count} ranked challenges on '{args.map}'...\n")

    for i in range(args.count):
        try:
            resp = agentank.challenge(random_opponent=True, map_id=args.map)
        except Exception as exc:  # noqa: BLE001
            print(f"  [{i+1}/{args.count}] ERROR: {exc}")
            time.sleep(args.gap)
            continue

        row = summarize_replay(resp, my_tank_id)
        results.append(row)
        mark = "W" if row["won"] else "L"
        delta_str = f"Δ{row['rank_delta']:+d}" if row["rank_delta"] else "Δ0"
        print(
            f"  [{i+1}/{args.count}] {mark} vs {row['opponent_name']:<20} "
            f"t={row['ticks']:>3} reason={row['reason']:<9} "
            f"bul={row['bullets_fired']:>2} skl={row['skills_cast']} "
            f"bmb={row['bombs_placed']} star={row['stars_collected']} "
            f"{delta_str}"
        )

        # Save full replay for later analysis.
        if row.get("match_url_id"):
            (save_dir / f"{row['match_url_id']}.json").write_text(
                json.dumps(resp, ensure_ascii=False, indent=2)
            )

        if i < args.count - 1:
            time.sleep(args.gap)

    print("\n" + "=" * 66)
    wins = sum(1 for r in results if r["won"])
    total_delta = sum(r["rank_delta"] for r in results)
    effective = sum(1 for r in results if r["rank_delta"] != 0)
    print(f"summary: {wins}/{len(results)} won  |  effective (Δ≠0): {effective}  |  total Δ rankScore: {total_delta:+d}")
    print("=" * 66)

    # Post-run state
    end_info = agentank.get_tank()
    end_state = {k: end_info["tank"].get(k) for k in
                 ("elo", "wins", "losses", "rankScore", "rankPoints",
                  "rankTier", "rankDivision", "placementMatches")}
    print(f"\nstate diff:")
    for k, v0 in start_state.items():
        v1 = end_state.get(k)
        if v0 != v1:
            print(f"  {k}: {v0} -> {v1}")
    for k, v1 in end_state.items():
        if k not in start_state:
            print(f"  {k}: -> {v1}")

    # Loss detail
    losses = [r for r in results if not r["won"]]
    if losses:
        print(f"\nLoss details ({len(losses)}):")
        for r in losses:
            print(f"  vs {r['opponent_name']:<20} t={r['ticks']:>3}  {r['human_replay_url']}")

    # By-opponent aggregation
    from collections import defaultdict
    by_opp: dict = defaultdict(list)
    for r in results:
        by_opp[r["opponent_name"]].append(r)
    if len(by_opp) > 1:
        print("\nPer-opponent breakdown:")
        for opp, rs in sorted(by_opp.items(), key=lambda x: -len(x[1])):
            w = sum(1 for r in rs if r["won"])
            d = sum(r["rank_delta"] for r in rs)
            print(f"  {opp:<20} {w}/{len(rs)}  Δ{d:+d}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
