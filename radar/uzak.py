"""The link between this computer and the Telegram bot: two files in the private repo is-radari-state.

    ozet.json       written here: what waits for approval (each with a one-time code), applications, next steps
    istekler.json   written by the bot: pressed buttons and the pause switch

A code is valid for APPROVAL_HOURS, once, and only for the CV version it was issued for. Anything else is refused here,
so a stale or forged request in the bot's file cannot submit an application. Access goes through the user's own `gh`.
"""
from __future__ import annotations

import base64
import json
import logging
import secrets
import subprocess
from datetime import datetime, timedelta

REPO = "mmerterdogan/is-radari-state"
APPROVAL_HOURS = 72
log = logging.getLogger("radar")


def _gh(*args: str, body: str | None = None) -> dict | None:
    try:
        r = subprocess.run(["gh", "api", *args], input=body, capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout else None


def read(name: str) -> dict | None:
    d = _gh(f"repos/{REPO}/contents/{name}")
    try:
        return json.loads(base64.b64decode(d["content"]).decode("utf-8")) if d else None
    except (KeyError, ValueError):
        return None


def write(name: str, value: dict) -> bool:
    old = _gh(f"repos/{REPO}/contents/{name}")
    body = {"message": "radar", "content": base64.b64encode(json.dumps(value, ensure_ascii=False, indent=1).encode()).decode()}
    if old:
        body["sha"] = old["sha"]
    return _gh("-X", "PUT", f"repos/{REPO}/contents/{name}", "--input", "-", body=json.dumps(body)) is not None


def issue(state: dict, items: list[dict], now: datetime) -> list[dict]:
    """Give each ad a one-time code. Codes that are still valid for the same ad and CV are kept."""
    codes = state.setdefault("kodlar", {})
    for k in [k for k, c in codes.items() if datetime.fromisoformat(c["son"]) < now]:
        del codes[k]
    out = []
    for it in items:
        code = next((k for k, c in codes.items() if (c["id"], c["cv"]) == (it["id"], it["cv"]) and not c.get("bitti")), None)
        if code is None:
            code = secrets.token_hex(5)
            codes[code] = {"id": it["id"], "cv": it["cv"], "son": (now + timedelta(hours=APPROVAL_HOURS)).isoformat(timespec="minutes")}
        out.append({**{k: v for k, v in it.items() if k != "cv"}, "kod": code, "son": codes[code]["son"]})
    return out


def redeem(state: dict, requests: dict | None, version, now: datetime) -> tuple[dict[str, str], list[str], list[str]]:
    """({approved ad id: cv version}, declined ids, ids whose approval no longer counts). `version(id)` = CV version today."""
    codes, yes, no, stale = state.setdefault("kodlar", {}), {}, [], []
    for code, r in ((requests or {}).get("cevaplar") or {}).items():
        c = codes.get(code)
        if not isinstance(r, dict) or not c or c.get("bitti"):
            continue
        c["bitti"] = True
        if r.get("karar") == "gec":
            no.append(c["id"])
        elif r.get("karar") != "onay":
            continue
        elif datetime.fromisoformat(c["son"]) < now or version(c["id"]) != c["cv"]:
            stale.append(c["id"])
        else:
            yes[c["id"]] = c["cv"]
    return yes, no, stale


def paused(requests: dict | None) -> bool:
    return bool((requests or {}).get("dur"))
