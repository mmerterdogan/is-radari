"""What may be done automatically, and where: the only reader of platformlar.yaml.

    python -m radar izin                 # the table
    python -m radar izin linkedin --al   # take one LinkedIn page view of today's allowance (waits for the gap)

Anything that is not in the table, or is UNKNOWN, is refused.
"""
from __future__ import annotations

import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml

TABLE = Path(__file__).resolve().parents[1] / "platformlar.yaml"
STATUSES = {"ALLOWED", "OFFICIAL_API_ONLY", "REQUIRES_APPROVAL", "MANUAL_ONLY", "PROHIBITED", "UNKNOWN"}
OFFICIAL_API = {"greenhouse", "lever", "ashby", "smartrecruiters", "nsf"}     # modules that read a documented public API
DEFAULT = "sirket_sitesi"


@lru_cache(maxsize=1)
def table() -> dict:
    return yaml.safe_load(TABLE.read_text(encoding="utf-8"))


def platform(url: str) -> str:
    """The platform whose rules an ad link falls under; any other site is the company's own."""
    host = (urlsplit(url or "").hostname or "").lower().rstrip(".")
    for name, p in table().items():
        site = p.get("site")
        if site and (host == site or host.endswith("." + site)):
            return name
    return DEFAULT


def status(name: str, action: str) -> str:
    return ((table().get(name) or {}).get("islem") or {}).get(action, "UNKNOWN")


def allowed(name: str, action: str, approved: bool = False) -> bool:
    s = status(name, action)
    return s == "ALLOWED" or (s == "REQUIRES_APPROVAL" and approved) or (s == "OFFICIAL_API_ONLY" and name in OFFICIAL_API)


def can_apply(url: str, approved: bool = False) -> bool:
    return allowed(platform(url), "basvuru", approved)


# ---- daily allowance of page views made with the user's own account
def wait_for(name: str, state: dict, now: datetime) -> float | None:
    """Seconds until the next page view is allowed, None when there is none left today."""
    limit = (table().get(name) or {}).get("sinir")
    if not limit:
        return 0.0
    used = state.get("platform", {}).get(name, {})
    today = now.date().isoformat()
    if used.get("dur") == today or (used.get("gun") == today and used.get("sayi", 0) >= limit["gunluk"]):
        return None
    if not used.get("son"):
        return 0.0
    passed = (now - datetime.fromisoformat(used["son"])).total_seconds()
    return max(0.0, limit["ara_saniye"] - max(passed, 0.0))


def take(name: str, state: dict, now: datetime) -> None:
    """Count one page view. Called before the page opens, so a crash cannot reset the count."""
    used = state.setdefault("platform", {}).setdefault(name, {})
    today = now.date().isoformat()
    used.update(sayi=(used.get("sayi", 0) if used.get("gun") == today else 0) + 1, gun=today,
                son=now.isoformat(timespec="seconds"))


def stop(name: str, state: dict, now: datetime) -> None:
    """No more page views today (the platform asked for a login or a security check)."""
    state.setdefault("platform", {}).setdefault(name, {})["dur"] = now.date().isoformat()


def run_cli(args) -> int:
    from . import oto

    if not args.platform:
        for name, p in table().items():
            print(f"{name} ({p['tarih']})")
            for action, s in p["islem"].items():
                print(f"  {action:16s} {s}")
        return 0
    if args.platform not in table():
        print(f"Tabloda yok: {args.platform}")
        return 1
    path = oto.STATE_DIR / "durum.json"
    state = oto.read_json(path, {})
    if args.dur:
        stop(args.platform, state, datetime.now())
        oto.save_state(state)
        print(f"{args.platform}: bugün başka sayfa açılmayacak.")
        return 0
    wait = wait_for(args.platform, state, datetime.now())
    if wait is None:
        print(f"{args.platform}: bugünkü hak bitti ya da durduruldu. Sayfa açma.")
        return 1
    if args.al:
        time.sleep(wait)
        take(args.platform, state, datetime.now())
        oto.save_state(state)
        print(f"{args.platform}: bir sayfa açabilirsin.")
    else:
        print(f"{args.platform}: hak var, bekleme {wait:.0f} sn.")
    return 0
