"""Who decides about a submission: four modes.

    elle       the platform does not allow it, the user applies
    tekil      class A or a priority target: approved one by one
    toplu      the other queued ads: may be approved together
    on_yetki   the user's written criteria in cv/ozel/on_yetki.yaml approve it. Off while the file is missing,
               incomplete, inactive or expired. Never covers an ad that needs a single approval.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from . import defter, kariyer, politika
from .models import Job

RULE_FILE = Path(__file__).resolve().parents[1] / "cv" / "ozel" / "on_yetki.yaml"
KEYS = {"aktif", "platformlar", "sirketler", "haric", "kollar", "ulkeler", "siniflar", "gunluk", "bitis"}
MAX_DAYS = 31          # an authorisation has to be renewed at least monthly
LABEL = {"elle": "Elle", "tekil": "Tek tek onay", "toplu": "Toplu onay"}


def mode(job: Job, fit_class: str) -> str:
    if job.easy_apply or not politika.can_apply(job.url, approved=True):
        return "elle"
    return "tekil" if fit_class == "A" or job.target else "toplu"


def load_rule(today: date, path: Path | None = None) -> tuple[dict | None, str]:
    """(rule, why it is off)"""
    path = path or RULE_FILE
    if not path.exists():
        return None, "tanımlı değil"
    try:
        rule = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return None, "dosya okunamadı"
    if not isinstance(rule, dict) or KEYS - set(rule):
        return None, "eksik kriter: " + ", ".join(sorted(KEYS - set(rule or {})))
    if rule["aktif"] is not True:
        return None, "kapalı"
    lists = [k for k in ("platformlar", "sirketler", "haric", "kollar", "ulkeler", "siniflar") if not isinstance(rule[k], list)]
    if lists or type(rule["gunluk"]) is not int or type(rule["bitis"]) is not date:
        return None, "biçim hatası"
    if not today <= rule["bitis"]:
        return None, "süresi doldu"
    if (rule["bitis"] - today).days > MAX_DAYS:
        return None, f"süre en çok {MAX_DAYS} gün olabilir"
    return rule, ""


def covered(job: Job, fit_class: str, rule: dict) -> bool:
    """Every criterion must match. An empty list matches nothing."""
    key, names = defter.company_key(job.company), lambda k: {defter.company_key(str(x)) for x in rule[k]}
    return (mode(job, fit_class) == "toplu" and fit_class in rule["siniflar"] and kariyer.arm(job) in rule["kollar"]
            and (politika.platform(job.url) or "sirket_sitesi") in rule["platformlar"]
            and key in names("sirketler") and key not in names("haric")
            and ("Türkiye" if job.loc_tier <= 3 else job.loc_label) in rule["ulkeler"])
