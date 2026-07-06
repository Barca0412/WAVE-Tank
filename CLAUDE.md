# WAVE-Tank workspace

Tank strategy code + Python toolkit for the AgenTank platform (https://agentank.ai).

## Where to start

1. **Read `.claude-memory/MEMORY.md`** — it indexes user profile, project state, feedback, references, and tank architecture. Every persistent memory the previous Claude session left is under `.claude-memory/`.
2. **Refresh live state** — `python3 -c "import agentank; print(agentank.get_tank()['tank']['codeVersion'], agentank.get_tank()['tank']['rankTier'])"` (after setting `TANK_KEY`).
3. **Look at `INSIGHTS.md`** — auto-generated failure signatures from `analyze_loss.py`. If any signatures show up more than once, that's the next fix target.

## Setup on a fresh machine

```bash
git clone https://github.com/Barca0412/WAVE-Tank ~/tank
cd ~/tank
cp .env.example .env
$EDITOR .env                     # paste TANK_KEY
python3 -c "import agentank; print(agentank.get_tank()['tank']['name'])"
```

Zero pip deps — everything uses stdlib + curl subprocess.

## Files at a glance

- `tank.js` (main branch code) / `tank_raid.js` (raid branch code)
- `agentank.py` — API client
- `sim.py` — batch simulation with `--set PARAM=VAL` overrides
- `challenge_one.py`, `challenge_batch.py` — real ranked matches
- `watch.py` — poll matches, archive losses, auto-run pattern detectors
- `analyze_loss.py` — 4 detectors (high_turn_ratio / two_turns_then_crash / star_race_hopeless / close_range_kill)
- `publish.py` — publish with pre-flight sim gate
- `evolve.py` + `search_space.json` — parameter grid search scaffold
- `launchd/com.wavemaker.watch.plist` — macOS scheduled task template

## What NOT to do

- Don't rename `onIdle` or `PARAMS` in tank files (toolkit greps them by name).
- Don't publish agent-source matches expecting rank gain — see `.claude-memory/project_state.md`.
- Don't reintroduce urllib for HTTP against agentank.ai — chunked-transfer breaks intermittently. `agentank.py` uses curl subprocess for a reason.
