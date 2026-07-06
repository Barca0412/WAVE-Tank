"""Poll recent matches, archive new losses to disk, append summary to LOSSES.md.

Idempotent: safe to run on a cron. Uses a `.watch_state.json` sidecar to track
which matches have already been archived.

Suitable for `python watch.py` on a GH Action or `systemd --user` timer.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import agentank
import analyze_loss

STATE_FILE = Path(".watch_state.json")
LOSSES_DIR = Path("matches")
LOSSES_MD = Path("LOSSES.md")


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"archived_ids": []}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2))


def archive_match(url_id: str) -> dict:
    """Fetch summary + events for a single match and save to matches/."""
    LOSSES_DIR.mkdir(exist_ok=True)
    summary = agentank.get_match(url_id, view="summary")
    events = agentank.get_match(url_id, view="events")
    bundle = {"summary": summary, "events": events.get("events", [])}
    path = LOSSES_DIR / f"{url_id}.json"
    path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False))
    return summary


def append_losses_md(entries: list[dict]) -> None:
    """Append a compact one-line-per-loss digest to LOSSES.md."""
    if not entries:
        return
    header_needed = not LOSSES_MD.exists()
    with LOSSES_MD.open("a") as f:
        if header_needed:
            f.write("# Losses log\n\n")
            f.write("| when | opponent | map | reason | replay |\n")
            f.write("|------|----------|-----|--------|--------|\n")
        for e in entries:
            f.write(
                f"| {e['when']} | {e['opponent']} | {e['map']} | "
                f"{e['reason']} | [{e['url_id']}](https://agentank.ai/history/{e['url_id']}) |\n"
            )


def poll(limit: int) -> tuple[int, int]:
    """Return (new_losses_seen, total_new_matches_scanned)."""
    state = load_state()
    archived = set(state.get("archived_ids", []))
    tank_info = agentank.get_tank()
    self_id = tank_info["tank"]["id"]

    matches_resp = agentank.list_matches(limit=limit)
    matches = matches_resp.get("matches", []) or matches_resp.get("items", [])
    new_entries: list[dict] = []
    scanned = 0

    for match in matches:
        url_id = match.get("urlId")
        if not url_id or url_id in archived:
            continue
        scanned += 1
        outcome = agentank.summarize_match(match, self_id)
        if outcome.won:
            archived.add(url_id)  # remember wins too, so we don't re-scan them
            continue

        print(f"  loss: {outcome.opponent_name} on {outcome.map_name} ({outcome.reason})")
        try:
            archive_match(url_id)
        except Exception as exc:  # noqa: BLE001
            print(f"    failed to archive {url_id}: {exc}")
            continue

        # Auto-detect failure patterns and append to INSIGHTS.md
        try:
            raw = agentank.get_match(url_id, view="raw")
            hits = analyze_loss.analyze(raw)
            for h in hits:
                print(f"    [{h.severity}] {h.key}: {h.reason}")
            if hits:
                analyze_loss.append_insights(url_id, outcome.opponent_name, hits)
        except Exception as exc:  # noqa: BLE001
            print(f"    pattern-detection failed for {url_id}: {exc}")

        archived.add(url_id)
        new_entries.append(
            {
                "url_id": url_id,
                "opponent": outcome.opponent_name,
                "map": outcome.map_name,
                "reason": outcome.reason,
                "when": outcome.created_at[:19],
            }
        )

    if new_entries or scanned:
        state["archived_ids"] = list(archived)
        state["last_poll_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save_state(state)
        append_losses_md(new_entries)

    return len(new_entries), scanned


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=30, help="Match window to poll.")
    args = ap.parse_args()

    losses, scanned = poll(args.limit)
    print(f"scanned {scanned} new matches, archived {losses} new losses")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
