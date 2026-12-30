"""Newly funded US research projects in the candidate's fields (NSF Awards API) -> site/fonlar.json.

A funded project is a hint that a group may hire, not an open position. CORDIS is not read here:
its robots.txt closes the search and data paths.

    python -m radar fon [--zorla]    # at most once a week unless forced
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

from . import politika
from .akademik import clean
from .http import Fetcher

log = logging.getLogger(__name__)
PATH = Path(__file__).resolve().parents[1] / "site" / "fonlar.json"
API = "https://api.nsf.gov/services/v1/awards.json"
PAGE = "https://www.nsf.gov/awardsearch/showAward?AWD_ID="
TOPICS = ("topology optimization", "design for additive manufacturing", "computational solid mechanics",
          "finite element machine learning", "digital twin manufacturing", "generative design")
FIELDS = "id,title,piFirstName,piLastName,awardeeName,startDate,expDate,abstractText"
MONTHS_BACK = 180
PER_TOPIC = 15


def _day(text: str) -> str:
    try:
        return datetime.strptime(text, "%m/%d/%Y").date().isoformat()
    except (TypeError, ValueError):
        return ""


def parse(topic: str, payload: dict, today: date) -> list[dict]:
    """Running awards whose title or abstract really contains the topic words."""
    words = topic.split()
    out = []
    for a in (payload.get("response") or {}).get("award") or []:
        text = f"{a.get('title', '')} {a.get('abstractText', '')}".lower()
        end = _day(a.get("expDate"))
        if not a.get("id") or not all(w[:6] in text for w in words) or (end and end < today.isoformat()):
            continue
        out.append(clean({"id": str(a["id"]), "baslik": a.get("title", ""), "yurutucu": f"{a.get('piFirstName', '')} {a.get('piLastName', '')}".strip(),
                          "kurum": a.get("awardeeName", ""), "konu": topic, "baslangic": _day(a.get("startDate")), "bitis": end,
                          "link": PAGE + str(a["id"])}))
    return out


def collect(fetcher: Fetcher, today: date) -> list[dict]:
    since = (today - timedelta(days=MONTHS_BACK)).strftime("%m/%d/%Y")
    found: dict[str, dict] = {}
    for topic in TOPICS:
        r = fetcher.get(API, params={"keyword": f'"{topic}"', "dateStart": since, "printFields": FIELDS, "rpp": PER_TOPIC})
        if r is None:
            continue
        try:
            rows = parse(topic, r.json(), today)
        except ValueError:
            log.warning("NSF answer for %s is not JSON", topic)
            continue
        for row in rows:
            found.setdefault(row["id"], row)
    return sorted(found.values(), key=lambda x: x["baslangic"], reverse=True)


def due(path: Path, today: date) -> bool:
    try:
        last = date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["updated"])
    except (OSError, ValueError, KeyError):
        return True
    return (today - last).days >= 7


def run_cli(args) -> int:
    today = date.today()
    if not politika.allowed("nsf", "ilan_okuma"):
        print("NSF okuma izni platformlar.yaml'da yok.")
        return 1
    if not args.zorla and not due(PATH, today):
        print("Fon listesi bu hafta güncel.")
        return 0
    rows = collect(Fetcher(delay=2, retries=2), today)
    if not rows:                              # a failed round must not wipe the last good list
        print("NSF'ten kayıt gelmedi, liste değiştirilmedi.")
        return 1
    PATH.write_text(json.dumps({"updated": today.isoformat(), "items": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} proje yazıldı.")
    return 0
