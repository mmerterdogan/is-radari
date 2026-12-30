"""Weekly report: what was sent, what came back, which source and channel is worth it, what needs a look.

    python -m radar rapor [--gonder]     # --gonder: also to Telegram

The daily run sends it once a week, on Monday or the first day after it. Numbers come from the private ledger and the run
state. A comparison is only called when the data can carry it (SMALLEST, separate intervals).
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import akademik, defter, politika, takvim, uygunluk
from .models import Job

SALARIES = Path(__file__).resolve().parents[1] / "site" / "maaslar.json"
SMALLEST = 30            # finished applications a channel needs before it is compared
RULES_DAYS, SALARY_DAYS = 30, 90
ANSWERS = ("ret", "test", "video", "gorusme", "belge", "yanit", "teklif")
RUN = {"gonderildi": "gönderildi", "teyitsiz": "gönderildi, teyit yok", "sende": "sana kaldı", "eksik": "cevap eksik", "belirsiz": "belirsiz",
       "hata": "hata", "atlandi": "atlandı", "kapali": "ilan kapanmış"}


def monday(day: date) -> str:
    return (day - timedelta(days=day.weekday())).isoformat()


def due(state: dict, day: date) -> bool:
    return state.get("haftalik") != monday(day)


def channels(apps: list[dict], today: date) -> tuple[list[tuple], str]:
    """Interview rate per channel, and one sentence on whether the difference means anything."""
    groups: dict[str, list] = {}
    for a in apps:
        groups.setdefault(a["kanal"] or "bilinmiyor", []).append(a)
    rows = [(k, defter.kpi(v, today)) for k, v in groups.items() if k != "bilinmiyor"]
    rows = sorted(((k, x) for k, x in rows if x["olgun"]), key=lambda r: -r[1]["olgun"])
    ready = sorted((r for r in rows if r[1]["olgun"] >= SMALLEST), key=lambda r: -r[1]["oran"])
    if len(ready) < 2:
        return rows, f"Karşılaştırma için en az iki kanalda {SMALLEST} sonuçlanmış başvuru gerekiyor, henüz yok."
    best, worst = ready[0], ready[-1]
    if best[1]["alt"] > worst[1]["ust"]:
        return rows, f"{best[0]} belirgin biçimde daha iyi, {worst[0]} yerine ona ağırlık ver."
    return rows, "Kanallar arasındaki fark şansla açıklanabilir, buna göre karar verme."


def sources(jobs: list[Job], since: str) -> Counter:
    """New A/B ads of the week by source."""
    return Counter(j.source for j in jobs if (j.first_seen or "") >= since and not j.closed and uygunluk.assess(j)["sinif"] in uygunluk.QUEUE)


def monthly(counts: dict, jobs: list[Job], today: date) -> dict:
    """Open and A/B ads first seen this month. Stored ads get dropped over time, so each month is written down
    while it lasts; a season can only be read after a year of these."""
    month = today.isoformat()[:7]
    new = [j for j in jobs if (j.first_seen or "").startswith(month)]
    old = counts.get(month, {})
    ids = set(old.get("ilanlar", [])) | {j.id for j in new}
    ab = set(old.get("ab_ilanlar", [])) | {j.id for j in new if uygunluk.assess(j)["sinif"] in uygunluk.QUEUE}
    return {**counts, month: {"yeni": len(ids), "ab": len(ab), "son": today.isoformat(),
                              "ilanlar": sorted(ids), "ab_ilanlar": sorted(ab)}}


def old_rules(today: date) -> list[str]:
    """Facts with a date that should be read again."""
    old = [k for k, v in politika.table().items() if (today - date.fromisoformat(str(v["tarih"]))).days >= RULES_DAYS]
    out = [f"Platform kuralları {RULES_DAYS} günden eski: {', '.join(old)}"] if old else []
    checked = date.fromisoformat(json.loads(SALARIES.read_text(encoding="utf-8"))["guncel"])
    return out + ([f"Maaş ve vize tutarları {checked.isoformat()} tarihli"] if (today - checked).days >= SALARY_DAYS or checked.year < today.year else [])


def report(events: list[dict], state: dict, jobs: list[Job], today: date) -> str:
    since = (today - timedelta(days=7)).isoformat()
    apps, _ = defter.build(events)
    sent = [a for a in apps if defter.submitted(a)]
    new = [a for a in sent if a["basvuru"] >= since]
    came = Counter(e["tur"] for e in events if e["tarih"][:10] >= since and e["tur"] in ANSWERS)
    run = Counter(t["durum"] for t in state.get("ilanlar", {}).values() if t.get("tarih", "") >= since)
    k = defter.kpi(apps, today)
    out = [f"<b>Haftalık rapor</b> · {today.isoformat()}", "",
           f"Bu hafta {len(new)} başvuru. Gelen: " + (", ".join(f"{defter.STAGES[t].lower()} {n}" for t, n in came.most_common()) or "yanıt yok") + "."]
    if run:
        out.append("Otomatik koşu: " + ", ".join(f"{RUN.get(s, s)} {n}" for s, n in run.most_common()) + ".")
    out.append(f"Sonuçlanan {k['olgun']} başvurudan {k['gorusme']} görüşme, {k['bekleyen']} başvuru için henüz erken.")
    ahead = sorted((takvim.when(h), a) for a in sent if not defter.closed(a) for h in a["gecmis"]
                   if takvim.when(h) and today <= takvim.when(h).date() <= today + timedelta(days=14))
    if ahead:
        out += ["", "<b>Yaklaşanlar</b>"] + [f"• {t:%d.%m %H:%M} {escape(a['sirket'][:40])}" for t, a in ahead]
    rows, verdict = channels(sent, today)
    if rows:
        out += ["", "<b>Kanallar</b>"] + [f"• {escape(c)}: {x['olgun']} başvuruda {x['gorusme']} görüşme" for c, x in rows[:4]] + [verdict]
    found = sources(jobs, since)
    out += ["", "<b>Yeni A/B ilanlar</b>", ", ".join(f"{escape(s)} {n}" for s, n in found.most_common()) or "Bu hafta yok."]
    soon = akademik.upcoming(json.loads(akademik.PATH.read_text(encoding="utf-8"))["items"], today)
    if soon:
        out += ["", "<b>Akademik son tarihler (3 hafta)</b>"] + [f"• {d[8:]}.{d[5:7]} {escape(x['baslik'][:70])}" for d, x in soon]
    check = old_rules(today)
    return "\n".join(out + (["", "<b>Yenilenmesi gereken</b>"] + [f"• {c}" for c in check] if check else []))


def weekly(state: dict, jobs: list[Job], today: date) -> bool:
    """Called by the daily run; the week is marked only when the message went out."""
    from . import notify, oto
    path = oto.STATE_DIR.parent / "aylik.json"
    if path.parent.is_dir():
        path.write_text(json.dumps(monthly(oto.read_json(path, {}), jobs, today), indent=1), encoding="utf-8")
    if not due(state, today) or not notify.send(report(defter.load(), state, jobs, today)):
        return False
    state["haftalik"] = monday(today)
    return True


def run_cli(args) -> int:
    import re
    from . import notify, oto
    from .__main__ import load_env
    text = report(defter.load(), oto.read_json(oto.STATE_DIR / "durum.json", {}), oto.all_jobs(), date.today())
    print(re.sub(r"</?b>", "", text))
    if args.gonder:
        load_env(Path.home() / ".claude" / "bulten" / ".env")
        return 0 if notify.send(text) else 1
    return 0
