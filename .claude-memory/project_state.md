---
name: project_state
description: Current published versions, toolkit layout, ranking status, known infra quirks — refresh from server if unsure
type: project
---

Snapshot as of git initial commit. **Re-verify by calling `agentank.get_tank()` before making claims about live state.**

## Published code (last confirmed)

| Branch | Version | Purpose |
|--------|---------|---------|
| main | **v8** | 1v1 arena — includes threat memory persistence + BFS goal-seek avoiding recent threat axis |
| raid | **v6** | Multi-enemy raid mode — same physics as 1v1, adapted target selection |
| multiplayer | v0 (no code) | Falls back to main |

Note: server may lag briefly after publish. Always `curl /api/agent/tank?branch=main` for authoritative state.

## Ranking (as of 2026-07-06)

- Bronze 2 division 3, ELO ~1245, rankScore ~101, still in placement (placementMatches=6)
- **Critical mechanic**: `source=agent` matches (API-triggered via `/challenge`) almost never contribute to rankScore — 24 agent matches, 1 had non-zero delta. Only `source=manual` (web UI) reliably moves rank.
- Evolver design implication: use win rate + ELO delta (per-match signal) as reward, NOT rankScore.

## Toolkit files

Everything under `/Users/barca/Dev/Tank`, stdlib-only (no pip deps).

- `tank.js` — main branch code (PARAMS + onIdle + helpers)
- `tank_raid.js` — raid branch code (adds pickPrimaryEnemy/pickShotTarget/pickThreatBullet on top of main logic)
- `agentank.py` — API client. Uses `curl` subprocess because Python urllib was unreliable against this Cloudflare-backed origin (IncompleteRead / RemoteDisconnected on chunked responses).
- `sim.py` — batch sim harness. `override_params` regex replaces numeric PARAMS entries only, avoiding inline-comment traps.
- `challenge_one.py`, `challenge_batch.py` — real ranked challenges.
- `watch.py` — polls `/matches`, archives losses to `matches/`, appends `LOSSES.md`, and (new) invokes `analyze_loss.py` to append `INSIGHTS.md`.
- `analyze_loss.py` — 4 pattern detectors: high_turn_ratio / two_turns_then_crash / star_race_hopeless / close_range_kill.
- `evolve.py` + `search_space.json` — parameter grid/random search scaffold. Not yet hooked into a scheduled runner.
- `publish.py` — pre-flight sim gate. Rejects publish if ANY sim loses. Bypass with `--force` when you have larger baseline data.
- `launchd/com.wavemaker.watch.plist` — LaunchAgent for hourly `watch.py`. NOT auto-loaded — user has to `launchctl bootstrap gui/$(id -u) launchd/com.wavemaker.watch.plist` once.

## Infrastructure quirks (things that bit us)

1. **Python urllib chunked-transfer against Cloudflare**: use curl subprocess. Baked into agentank.py already.
2. **`/api/agent/tank/matches` endpoint 502s intermittently**: retry with backoff (client does this).
3. **`Content-Type: application/json` required on POST** — enforced in `_request` when payload is not None.
4. **User-Agent must be browser-like** or Cloudflare returns 403 code 1010.
