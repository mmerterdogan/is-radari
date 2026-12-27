"""Which strategy arm an ad belongs to, and how good it would be for the career. Rules only, no guesses.

Arms (user's strategy, 2026-12-27): ideal 50%, guclu 35%, hizli 15%. Shares are set in config.yaml > basvuru.kollar.
The score uses only what the ad tells us: an unknown dimension (salary, nearly always) is left out instead of
counting as bad, and `bilgi` says how much of the total weight was known. It is not a probability of being hired.
"""
from __future__ import annotations

import re

from .models import Job, _norm

WEIGHTS = {"teknik": 25, "uzun_vade": 25, "maas": 20, "ilgi": 15, "uluslararasi": 10, "yuksek_lisans": 5}
ARMS = {"ideal": "İdeal", "guclu": "Güçlü", "hizli": "Hızlı"}
SHARES = {"ideal": 50, "guclu": 35, "hizli": 15}

IDEAL = {"cae", "eklemeli", "tasarim", "arge", "urun"}
STRONG = {"uretim", "test", "kalite", "sistem", "otomotiv"}
FIELDS = {"Otomotiv", "Havacılık", "Savunma", "Enerji", "Robotik / otomasyon", "Eklemeli imalat", "Ar-Ge / akademi"}
PROGRAM = r"graduate (program|scheme|engineer)|management trainee|\bmt program|yetenek program|early career|rotational"
TECHNICAL = {**dict.fromkeys(IDEAL, 1.0), **dict.fromkeys(("test", "sistem", "makine", "otomotiv"), 0.75), "uretim": 0.65,
             **dict.fromkeys(("kalite", "proje", "bakim"), 0.4), **dict.fromkeys(("destek", "satis", "teknisyen"), 0.15)}


def arm(job: Job) -> str:
    if job.role_family in IDEAL or (job.role_family == "makine" and FIELDS & set(job.sectors)):
        return "ideal"
    if job.role_family in STRONG or re.search(PROGRAM, _norm(job.title)):
        return "guclu"
    return "hizli"


def score(job: Job, priority: bool = False) -> dict:
    """{"puan": 0-100 or None, "bilgi": percent of the weight that is known, "bilinmeyen": [...]}"""
    known = {
        "teknik": TECHNICAL.get(job.role_family),
        "uzun_vade": 1.0 if priority else 0.9 if re.search(PROGRAM, _norm(job.title)) else 0.8 if job.target else None,
        "maas": None,
        "ilgi": 1.0 if job.role_family in IDEAL or FIELDS & set(job.sectors) else 0.5 if job.sectors else None,
        "uluslararasi": 1.0 if job.loc_tier == 5 else None,
        "yuksek_lisans": 1.0 if job.loc_tier in (1, 4) else 0.3 if job.loc_tier in (2, 3) else 0.0,
    }
    have = {k: v for k, v in known.items() if v is not None}
    total = sum(WEIGHTS[k] for k in have)
    return {"puan": round(100 * sum(WEIGHTS[k] * v for k, v in have.items()) / total) if total > WEIGHTS["yuksek_lisans"] else None,
            "bilgi": total, "bilinmeyen": [k for k, v in known.items() if v is None]}


def mix(pool: list[Job], limit: int, shares: dict[str, int] | None = None) -> list[Job]:
    """Take up to `limit` ads so that the arms keep their shares. An arm without ads leaves its place to the others;
    inside an arm the given order is kept."""
    shares = shares or SHARES
    queues = {a: [j for j in pool if arm(j) == a] for a in ARMS}
    taken = dict.fromkeys(ARMS, 0)
    out: list[Job] = []
    while len(out) < limit and any(queues.values()):
        a = max((a for a in ARMS if queues[a]), key=lambda a: shares.get(a, 0) * (len(out) + 1) / 100 - taken[a])
        out.append(queues[a].pop(0))
        taken[a] += 1
    return out
