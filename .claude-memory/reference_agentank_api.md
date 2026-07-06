---
name: reference_agentank_api
description: Where AgenTank docs and endpoints live, key mechanics that changed our strategy
type: reference
---

## Docs

- 1v1 / main branch: `https://agentank.ai/agent-guide`
- Raid & multiplayer branches: `https://agentank.ai/battle-rooms/multiplayer-agent-guide`

## Base API

- Base: `https://agentank.ai`
- Auth: `Authorization: Bearer <TANK_KEY>` on every request. Key format `agtk_...`.
- Cloudflare requires a browser-like User-Agent; the default Python one gets 403 code 1010.

## Key endpoints we use

- `GET /api/agent/tank?branch=main|raid|multiplayer` — tank state, latest code, branch versions, cooldowns.
- `POST /api/agent/tank/simulate` — training-bot match, no ELO impact, 2 s cooldown per user.
- `POST /api/agent/tank/code` — publish source. Response `tank.codeVersion` reflects main; use `codeBranches[]` for per-branch version.
- `POST /api/agent/tank/challenge` — real ranked match. `source=agent` in the resulting record.
- `GET /api/agent/tank/matches?limit=N&offset=M` — history, includes `rankChanges` array with `delta`, `matchQuality`, `effectiveWinWeight`.
- `GET /api/matches/{urlId}/agent.json?view=summary|events|raw` — replay data. `raw` gives full tick log.

## Game mechanics that shape strategy

- **Bullets move 2 tiles per tick**. Threat memory / dodge windows must account for this.
- **Bullet visibility is a forward 90° cone with line-of-sight**. Bullets on our exact row/col disappear from view when we face perpendicular — that's where V5 threat memory earned its keep.
- **Enemy on grass tile → `enemy.tank == null`** (invisible). Recent visits reset `_lastEnemyPos` timer.
- **Bombs**: 10-frame fuse, cross-shaped blast ± 2 tiles cardinally, blocked by walls, destroys mounds. Our own bombs are tracked in `_ownBombPos` and BFS avoids the blast zone until expiry.
- **Skill cooldowns are all fixed**: shield 25, freeze 29, stun 20, overload 32, cloak 35, poison 20, teleport 40, boost 26.

## Rank system caveats

- `matchQuality: 1` and `effectiveWinWeight: 1` are prerequisites for `delta != 0`.
- Empirically, `source=agent` matches almost always score 0/0 → no rank change. `source=manual` (from web UI) reliably gains rank.
- **Placement uses fractional `effectiveWins`** (e.g., 4.2). Some matches count partially.

## Raid mode differences vs 1v1

- `game.enemies[]` — array of visible opponents (fallback to `enemy` param).
- `game.visibleBullets[]` — array of visible bullets (not just `enemy.bullet`).
- No teammates in raid (that's 3v3 multiplayer only, with `game.allies` and `me.sendTeamInfo`).
- Battle Room matches "do not count toward the main leaderboard" — use raid for evolver experimentation, not rank grinding.
