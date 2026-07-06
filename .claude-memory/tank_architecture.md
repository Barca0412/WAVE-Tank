---
name: tank_architecture
description: How tank.js is structured, decision-stack ordering (matters!), state variables, failure patterns already fixed
type: project
---

## File layout

Every tank file has three sections in order:
1. **`var PARAMS = { ... }`** — numeric tunables. `sim.py --set` and `evolve.py` target this block only.
2. **Cross-tick state vars** — module-level, the sandbox preserves these between frames but resets each match.
3. **`function onIdle(me, enemy, game)`** — decision stack (order matters).
4. **Helpers** — canShoot, BFS, sidestep, directionTo, etc.

## Decision stack order (main branch, current)

Order is deliberate. Do not reorder without an ablation.

1. `updateState(...)` — advance memory counters.
2. Early-out on `canActThisFrame === false` (frozen/stunned).
3. **Dodge visible enemy bullet** with `shouldDodgeBullet` + `sidestep`.
4. **Threat memory** — if we saw a bullet on our axis in past `threatMemoryFrames` frames, keep sidestepping.
5. **Escape bomb** in `game.bombs`.
6. **Blind fire** — enemy invisible ≥2 consecutive frames, we're aligned with last-known position, fire.
7. **Ambush sidestep** — enemy invisible on our last-seen axis and Manhattan close.
8. **Debuffed enemy pursuit** — fire → bomb (if safe) → chase, skipping star seek.
9. **Stun skill** — enemy visible, close, not already debuffed.
10. **Turn-then-fire** — canShoot aligned. If Manhattan ≤ `closeQuartersSidestepDist` AND we'd need to turn, sidestep first.
11. **Sidestep after fire** — if we have a bullet in flight AND enemy aligned, get off the reply lane.
12. **Goal-seek** — star (with race-hopelessness check), else enemy position. BFS.
    - Skip step if it re-enters bomb blast (own bomb).
    - Skip step if it re-enters recent threat axis (V8 fix).
13. **Mound break** — if BFS fails, allow mounds and fire to break them.
14. **Patrol** — turn right and try to go forward.

## Cross-tick state (module-level vars)

| Var | Purpose |
|-----|---------|
| `_ownBombPos`, `_ownBombExpiresAt` | Track our own bomb to keep BFS out of self-blast. |
| `_lastEnemyPos`, `_lastEnemyFrame` | Enable ambush sidestep + blind fire when enemy vanishes. |
| `_oppInvisibleFrames` | Consecutive-invisible streak. Used by `dynamicDodgeRange()` and blind fire trigger. |
| `_oppShotsSeen`, `_oppLastBulletFrame`, `_oppSkillsSeen` | Passive opponent modeling counters (not yet feeding decisions except dodge boost). |
| `_lastThreatPos`, `_lastThreatFrame` | Threat memory + BFS-axis avoidance. V5 introduced, V8 extended TTL beyond off-axis moment. |

## Failure patterns already caught (with fix commit)

| Pattern | Root cause | Fix version |
|---------|-----------|-------------|
| `two_turns_then_crash` | sidestep picking perp direction requiring 2 turns instead of 0 | V6 (`turnCost` sort) |
| `high_turn_ratio` / oscillation | dodge and fire alternately fighting for the frame; bullet exits 90° cone briefly | V5 threat memory |
| `star_race_hopeless` | BFS blindly races star even when enemy is 8+ tiles closer | V7 (`starRaceGiveUpMargin`) |
| Close-range mutual fire | Fire block turns to face enemy at Manhattan 1-2, enemy fires first | V7 (`closeQuartersSidestepDist`) |
| Returning to bullet lane | Threat memory cleared when off-axis, BFS immediately routed us back | V8 (persist TTL, block goal step) |

## Raid-specific extensions

Raid tank adds four helpers at the top of onIdle:

- `pickPrimaryEnemy(me, enemy, game, myPos)` — closest visible enemy from `game.enemies[]` (fallback: engine's `enemy` param).
- `pickThreatBullet(myPos, visibleBullets, myBullet)` — closest same-axis bullet, filtering our own by position.
- `pickShotTarget(myPos, enemies, map)` — closest enemy we can `canShoot`; may be a non-primary — raid-specific offense edge.
- `pickInstantShotTarget(myPos, myDir, enemies, map)` — 0-turn shot. Used in an "instant fire" block right after `canActThisFrame`.

Otherwise the decision stack mirrors main. Same PARAMS keys with a few raid extras (`blindFireMemoryFrames`).

## Anti-patterns to avoid

- **Don't rename `onIdle` or `PARAMS`**. External tools (`sim.py`, `evolve.py`) grep for these exact names.
- **Don't inline PARAMS values in helpers**. Reference `PARAMS.foo` so overrides propagate.
- **Don't add trailing commas** inside PARAMS — the regex in `override_params` matches numeric literals only; a trailing comma is fine, but syntax errors kill silently in the sandbox.
- **Don't put comments containing `,` on the same line as a PARAMS entry** — this used to break the override regex. Fixed in current version but still fragile.
