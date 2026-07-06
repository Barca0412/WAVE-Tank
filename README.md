# WAVEMaker — AgenTank development toolkit

This repo holds the tank code (`tank.js`) and a small Python toolkit that
drives the AgenTank Agent API for iteration, evaluation, and (eventually)
autonomous evolution.

Design principle: **每个动作是一个独立 CLI**。You can pipe them, cron them,
or drop them into a systemd unit on a VPS without changing anything.

## Files

| File | What it is |
|------|------------|
| `tank.js` | The tank script uploaded to AgenTank. Starts with a `PARAMS` block that the evolver tunes. |
| `agentank.py` | Thin API client. Reads `TANK_KEY` from `.env` (no deps). |
| `sim.py` | Batch simulation harness. Runs a map × opponent matrix and reports win rate. |
| `watch.py` | Polls recent matches, archives losses under `matches/`, appends `LOSSES.md`. |
| `publish.py` | POSTs `tank.js` to the server, but only after a pre-flight sim sweep passes. |
| `evolve.py` | Grid / random search over PARAMS. Writes `best_params.json` + `evolve_log.csv`. |
| `search_space.json` | The search space `evolve.py` uses by default. |

## Setup (local first, VPS later)

```bash
cp .env.example .env
# edit .env: TANK_KEY=agtk_...
python3 -V           # any 3.10+ works
python3 sim.py --map classic --bot nova-scout   # ~2s per matchup
```

No pip install is required — the client uses only the stdlib.

## Everyday workflow

```bash
# 1) work on tank.js, then sanity check
python3 sim.py                          # 3 sims (one per training bot)

# 2) explore a hypothesis with a param override, no file edit
python3 sim.py --set stunManhattan=7 dodgeRange=12

# 3) publish only if the pre-flight passes
python3 publish.py --notes "V5: relaxed stun radius"

# 4) between sessions, pull recent matches and log losses
python3 watch.py                        # safe to cron every 30-60 min

# 5) once a night, tune parameters
python3 evolve.py --mode grid --map classic --bot nova-scout azure-hunter --count 2
```

Every script supports `-h`.

## Moving to a VPS

The whole toolkit is stdlib-only, so migration is essentially `git clone`.

### On the VPS (minimal Ubuntu / Debian)

```bash
sudo apt install -y python3 git
git clone <your_repo_url> ~/tank
cd ~/tank
cp .env.example .env
$EDITOR .env                            # set TANK_KEY
python3 sim.py --count 1                # smoke test
```

### Cron the watcher (every 30 minutes)

```bash
crontab -e
```
```
*/30 * * * * cd $HOME/tank && /usr/bin/python3 watch.py >> watch.log 2>&1
```

### Optional: systemd service for a nightly evolver

`/etc/systemd/system/tank-evolve.service`:

```ini
[Unit]
Description=Nightly PARAMS search
[Service]
Type=oneshot
User=%i
WorkingDirectory=/home/%i/tank
ExecStart=/usr/bin/python3 /home/%i/tank/evolve.py --mode grid --count 2
```

`/etc/systemd/system/tank-evolve.timer`:

```ini
[Unit]
Description=Run tank-evolve nightly
[Timer]
OnCalendar=*-*-* 03:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

Enable with `systemctl enable --now tank-evolve.timer`.

### Optional: GitHub Actions (works without a VPS)

`.github/workflows/watch.yml` polls hourly using GH's free minutes. Set
`TANK_KEY` as a repository secret first.

## L2 evolution safety rails

The evolver only ever changes numeric values inside the `var PARAMS = { ... };`
block. It does **not** touch decision logic. That keeps regressions bounded to
"we tuned a slider too far" — reversible with one `git revert`.

Before autopublishing anything the evolver finds, always:
1. Diff `best_params.json` against the previous run.
2. Run `sim.py --set ... --count 5` on the diff to confirm signal isn't noise.
3. `publish.py --notes "evolver: <what changed>"` (its pre-flight is a
   safety net, not a substitute for step 2).

## Failure playbook

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `HTTP 401` | wrong / expired `TANK_KEY` | regenerate on agentank.ai, update `.env` |
| `HTTP 403` code 1010 | Cloudflare blocked the UA | `agentank.py` already sets a browser UA — check you're not calling directly |
| `HTTP 429` | 2-second sim cooldown | client already retries; if it still 429s, you're hitting the endpoint from multiple hosts |
| `sim.py` fails to parse PARAMS | someone reformatted `tank.js` | make sure `var PARAMS = { ... };` stays on the top-level, one entry per line |
