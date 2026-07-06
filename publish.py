"""Publish tank.js after a pre-flight simulation sweep.

Refuses to publish if any of the gating simulations lose. Bypass with --force.

    python publish.py --notes "V5: opponent modeling tweaks"
    python publish.py --force --notes "hotfix"

The default gate is: one match vs each training bot on `classic`. Override with
--map / --bot for a wider or narrower gate.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import agentank
import sim as sim_module


def preflight(code: str, maps: list[str], bots: list[str], count: int) -> bool:
    print("running pre-flight sweep...")
    rows = sim_module.run_matrix(code, maps, bots, count)
    sim_module.print_summary(rows)
    return all(r["won"] for r in rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tank", default="tank.js")
    ap.add_argument("--notes", required=False, default="")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--submitted-by", default="Claude")
    ap.add_argument("--force", action="store_true", help="Skip the pre-flight gate.")
    ap.add_argument("--map", nargs="+", default=["classic"])
    ap.add_argument("--bot", nargs="+", default=sim_module.DEFAULT_BOTS)
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Run the pre-flight but don't POST to the server.",
    )
    args = ap.parse_args()

    if not args.notes and not args.dry_run:
        sys.exit("--notes is required (describe the change).")

    code = Path(args.tank).read_text()

    if not args.force:
        ok = preflight(code, args.map, args.bot, args.count)
        if not ok:
            print("\nPre-flight failed. Use --force to override.")
            return 2
    else:
        print("--force set: skipping pre-flight.")

    if args.dry_run:
        print("--dry-run set: not publishing.")
        return 0

    print("publishing...")
    resp = agentank.publish(
        code,
        notes=args.notes,
        submitted_by=args.submitted_by,
        branch=args.branch,
    )
    tank = resp.get("tank", {})
    print(
        f"published v{tank.get('codeVersion')} — codeHash={tank.get('codeHash', '')[:16]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
