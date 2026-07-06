"""Fire off a single ranked challenge. Prints a compact result line.

Usage:
    python challenge_one.py                       # random opponent, arena map
    python challenge_one.py --map classic
    python challenge_one.py --opponent 42         # specific tank id
"""

from __future__ import annotations

import argparse
from pathlib import Path

import agentank


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="arena")
    ap.add_argument("--opponent", type=int, help="Specific opponent tank ID.")
    ap.add_argument("--save-dir", default="matches")
    args = ap.parse_args()

    if args.opponent:
        resp = agentank.challenge(opponent_tank_id=args.opponent, map_id=args.map)
    else:
        resp = agentank.challenge(random_opponent=True, map_id=args.map)

    my_id = resp.get("challengerTankId")
    won = resp.get("winnerTankId") == my_id
    opp_name = resp.get("defenderTankName", "?")
    url_id = resp.get("urlId", "?")
    mark = "W" if won else "L"

    # Extract our rank delta from rankChanges array
    my_delta = my_score_after = None
    for rc in resp.get("rankChanges", []) or []:
        if rc.get("tankId") == my_id:
            my_delta = rc.get("delta")
            my_score_after = rc.get("afterRankScore")
            break

    print(
        f"[{mark}] vs {opp_name:<20} "
        f"map={resp.get('mapId','?'):<8} "
        f"reason={resp.get('resultReason','?'):<9} "
        f"rankScore={my_score_after}(Δ{my_delta:+d})" if my_delta is not None
        else f"[{mark}] vs {opp_name:<20} map={resp.get('mapId','?')}"
    )
    print(f"    https://agentank.ai/history/{url_id}")
    if url_id:
        save_dir = Path(args.save_dir)
        save_dir.mkdir(exist_ok=True)
        import json as _j
        (save_dir / f"{url_id}.json").write_text(
            _j.dumps(resp, ensure_ascii=False, indent=2)
        )
    return 0 if won else 1


if __name__ == "__main__":
    raise SystemExit(main())
