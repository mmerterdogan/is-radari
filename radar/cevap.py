"""Source and date of the form answers that would be a false statement if they were wrong or old.

    python -m radar cevaplar                      # what is confirmed, by whom, when
    python -m radar cevaplar --onayla <alan ...>   # the user confirms the value as it stands today

The answers stay in cv/ozel/hazir_cevaplar.yaml. A confirmation belongs to one exact value: editing the answer
cancels it. An unconfirmed critical answer is not typed into a form; the form stops and the user is asked.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "cv" / "ozel" / "hazir_cevaplar.yaml"
SOURCES = ROOT / "cv" / "ozel" / "cevap_kaynak.json"
# field -> days a confirmation lasts
CRITICAL = {"kisisel.askerlik": 180, "diller.ingilizce": 365, "ek.not_ortalamasi": 365, "ek.sponsorluk_gerekli": 180,
            "ek.uk_calisma_izni": 180, "tercihler.calisma_izni": 180, "tercihler.toplam_deneyim": 120,
            "tercihler.baslama_tarihi": 90, "tercihler.tasinma": 180, "cevaplar.yuksek_lisans_ve_is": 180}


def value(answers: dict, field: str):
    for part in field.split("."):
        answers = answers.get(part) if isinstance(answers, dict) else None
    return answers


def mark(v) -> str:
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def problems(answers: dict, sources: dict, today: date) -> dict[str, str]:
    """{field: why it must not be used without asking}"""
    out = {}
    for field, days in CRITICAL.items():
        v, s = value(answers, field), sources.get(field)
        if v in (None, ""):
            out[field] = "boş"
        elif not s:
            out[field] = "hiç onaylanmadı"
        elif s.get("deger") != mark(v):
            out[field] = "onaydan sonra değişti"
        elif (today - date.fromisoformat(s["tarih"])).days > days:
            out[field] = f"onayı eski ({s['tarih']})"
    return out


def load() -> tuple[dict, dict]:
    answers = yaml.safe_load(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}
    return answers or {}, json.loads(SOURCES.read_text(encoding="utf-8")) if SOURCES.exists() else {}


def confirm(fields: list[str], source: str, day: str) -> None:
    answers, sources = load()
    for f in fields:
        sources[f] = {"kaynak": source, "tarih": day, "deger": mark(value(answers, f))}
    SOURCES.write_text(json.dumps(sources, ensure_ascii=False, indent=1), encoding="utf-8")


def stamp() -> float:
    """Changes when an answer is edited or confirmed, so ads that waited for an answer are tried again."""
    return max((p.stat().st_mtime for p in (ANSWERS, SOURCES) if p.exists()), default=0.0)


def run_cli(args) -> int:
    today = datetime.now().date()
    if args.onayla:
        bad = [f for f in args.onayla if f not in CRITICAL]
        if bad:
            print("Böyle bir kritik alan yok: " + ", ".join(bad))
            return 1
        confirm(args.onayla, "kullanıcı onayı", today.isoformat())
    answers, sources = load()
    wrong = problems(answers, sources, today)
    for f in CRITICAL:
        v = value(answers, f)
        s = sources.get(f, {})
        print(f"{'✗' if f in wrong else '✓'} {f}: {str(v.get('tr') if isinstance(v, dict) else v)[:110]}\n"
              f"    {wrong.get(f) or s['kaynak'] + ', ' + s['tarih']}")
    if wrong:
        print("\nDoğruysa: python -m radar cevaplar --onayla " + " ".join(wrong)
              + "\nOnaylanana kadar bu soruları zorunlu soran formda durulur.")
    return 0
