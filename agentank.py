"""Thin client for the AgenTank Agent API.

Reads TANK_KEY from the environment (or a .env file if python-dotenv is
installed). Every request uses a browser-like User-Agent because the site sits
behind Cloudflare and the default `python-urllib` UA is blocked.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BASE_URL = "https://agentank.ai"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


def _load_dotenv() -> None:
    """Load KEY=VALUE lines from ./.env into os.environ (no deps required)."""
    dotenv = Path(__file__).parent / ".env"
    if not dotenv.exists():
        return
    for raw in dotenv.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def tank_key() -> str:
    key = os.environ.get("TANK_KEY")
    if not key:
        raise RuntimeError(
            "TANK_KEY not set. Copy .env.example to .env and fill it in."
        )
    return key


class HTTPError(RuntimeError):
    def __init__(self, code: int, body: str):
        super().__init__(f"HTTP {code}: {body[:300]}")
        self.code = code
        self.body = body


def _request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: int = 60,
) -> dict[str, Any]:
    """Delegate to curl subprocess. Python's urllib has been unreliable against
    this Cloudflare-backed origin (IncompleteRead / RemoteDisconnected on
    chunked responses); curl handles it correctly."""
    url = BASE_URL + path
    cmd = [
        "curl", "-sS", "--max-time", str(timeout),
        "-X", method,
        "-H", f"Authorization: Bearer {tank_key()}",
        "-H", f"User-Agent: {USER_AGENT}",
        "-w", "\n%{http_code}",
        url,
    ]
    if payload is not None:
        cmd.extend(["-H", "Content-Type: application/json"])
        cmd.extend(["--data-binary", "@-"])

    body_bytes = json.dumps(payload).encode() if payload is not None else None

    for attempt in range(5):
        proc = subprocess.run(
            cmd,
            input=body_bytes,
            capture_output=True,
            timeout=timeout + 10,
        )
        raw = proc.stdout.decode(errors="replace")
        # Split off the trailing "\nHTTP_CODE" appended by -w.
        newline = raw.rfind("\n")
        if newline < 0:
            code_str, body = "", raw
        else:
            body, code_str = raw[:newline], raw[newline + 1 :].strip()
        try:
            code = int(code_str)
        except ValueError:
            code = 0

        if 200 <= code < 300:
            return json.loads(body) if body else {}
        if code == 429 and attempt < 4:
            try:
                wait = int(json.loads(body).get("simulationCooldownSeconds", 2)) + 1
            except Exception:
                wait = 3
            time.sleep(wait)
            continue
        if code in (502, 503, 504) and attempt < 4:
            time.sleep(2 * (attempt + 1))
            continue
        if code == 0 and attempt < 4:  # network/curl error
            time.sleep(1.5 * (attempt + 1))
            continue
        raise HTTPError(code, body)
    raise RuntimeError("unreachable")


# ---- endpoint wrappers ------------------------------------------------------

def get_tank(branch: str = "main") -> dict[str, Any]:
    return _request("GET", f"/api/agent/tank?branch={branch}")


def list_matches(limit: int = 20, offset: int = 0) -> dict[str, Any]:
    return _request(
        "GET", f"/api/agent/tank/matches?limit={limit}&offset={offset}"
    )


def get_match(match_url_id: str, view: str = "summary") -> dict[str, Any]:
    suffix = "" if view == "summary" else f"?view={view}"
    return _request("GET", f"/api/matches/{match_url_id}/agent.json{suffix}")


def simulate(
    code: str,
    *,
    opponent_id: str | None = None,
    map_id: str = "classic",
) -> dict[str, Any]:
    payload: dict[str, Any] = {"code": code, "mapId": map_id}
    if opponent_id:
        payload["opponentId"] = opponent_id
    return _request("POST", "/api/agent/tank/simulate", payload)


def publish(
    code: str,
    *,
    notes: str,
    submitted_by: str = "Claude",
    branch: str = "main",
) -> dict[str, Any]:
    return _request(
        "POST",
        "/api/agent/tank/code",
        {
            "code": code,
            "submittedBy": submitted_by,
            "notes": notes,
            "branch": branch,
        },
    )


def challenge(
    *,
    opponent_tank_id: int | None = None,
    random_opponent: bool = False,
    map_id: str = "classic",
) -> dict[str, Any]:
    payload: dict[str, Any] = {"mapId": map_id}
    if random_opponent:
        payload["randomOpponent"] = True
    elif opponent_tank_id is not None:
        payload["opponentTankId"] = opponent_tank_id
    else:
        raise ValueError("Pass random_opponent=True or opponent_tank_id=<id>.")
    return _request("POST", "/api/agent/tank/challenge", payload)


# ---- small helpers used by other scripts -----------------------------------

@dataclass(frozen=True)
class MatchOutcome:
    url_id: str
    role: str          # "challenger" or "defender"
    winner_role: str
    won: bool
    reason: str
    opponent_name: str
    map_name: str
    created_at: str


def summarize_match(match: dict[str, Any], self_tank_id: int) -> MatchOutcome:
    """Fold a match record into a compact outcome view."""
    challenger = match.get("challenger", {}) or {}
    defender = match.get("defender", {}) or {}
    role = "challenger" if challenger.get("tankId") == self_tank_id else "defender"
    winner_role = match.get("winnerRole", "")
    opponent = defender if role == "challenger" else challenger
    return MatchOutcome(
        url_id=match.get("urlId", ""),
        role=role,
        winner_role=winner_role,
        won=(winner_role == role),
        reason=match.get("resultReason", ""),
        opponent_name=opponent.get("tankName", "?"),
        map_name=match.get("mapName", "?"),
        created_at=match.get("createdAt", ""),
    )


def read_tank_code(path: str | Path = "tank.js") -> str:
    return Path(path).read_text()
