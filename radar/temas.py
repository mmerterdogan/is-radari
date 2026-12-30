"""LinkedIn connection requests worth sending: whom and why. Never a message, mail, draft or reminder (user decision, 2026-12-27).

    python -m radar temas                               # this week's suggestions
    python -m radar temas --ice-aktar Connections.csv    # LinkedIn's own data export: people already connected are skipped
    python -m radar temas --yazdim KİŞİ | --istemedi KİŞİ   # request sent | do not suggest again

KİŞİ is the code in the list or a part of the name. The user sends every request, without a note; nothing here can.
Private file cv/ozel/temas.json. Public contacts come from site/isealimci.json. E-mail addresses in the LinkedIn
export are not stored. LinkedIn itself is never opened.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, unquote

import yaml

from . import defter
from .models import Job, _norm

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "cv" / "ozel" / "temas.json"
PUBLIC = ROOT / "site" / "isealimci.json"
WEEKLY = 5              # new connection requests a week
COMPANY_GAP = 14        # days between two people of one employer
STEPS = {"ilk": "Bağlantı isteği"}       # the only step: no message, mail, reminder or referral request (user decision)
# first words shared by unrelated employers: these need the second word as well
SHARED = {"anadolu", "turk", "turkiye", "turkish", "istanbul", "ankara", "general", "ara", "the", "makine", "yeni", "ozel", "universal"}


def employer(name: str) -> str:
    words = [w for w in _norm(name).split() if w != "the"]
    return " ".join(words[:2]) if words and words[0] in SHARED else defter.company_key(" ".join(words))


def slug(url: str, name: str = "", company: str = "") -> str:
    m = re.search(r"/in/([^/?#]+)", url or "")
    return unquote(m[1]).lower() if m else _norm(f"{name} {company}").replace(" ", "-")


def load(path: Path | None = None) -> dict:
    path = path or PATH
    return {"kisiler": {}, **(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})}


def save(book: dict, path: Path | None = None) -> None:
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def people(book: dict, public: dict) -> dict[str, dict]:
    """Public list and private file together; what the private file says wins."""
    out = {}
    for c in public.get("companies", []):
        for p in c.get("kisiler") or []:
            out[slug(p["linkedin"])] = {"ad": p["ad"], "unvan": p.get("unvan", ""), "sirket": c["sirket"], "eslesme": c.get("match", ""),
                                        "rol": p["rol"], "derece": p.get("derece", ""), "linkedin": p["linkedin"],
                                        "dogrulandi": p.get("dogrulandi", True), "uyari": c.get("not", "")}
    for k, p in book["kisiler"].items():
        out[k] = {**out.get(k, {"rol": "", "derece": "", "dogrulandi": True}), **p}
    return out


def works_at(p: dict, company: str) -> bool:
    if p.get("eslesme") and re.search(p["eslesme"], company, re.I):
        return True
    return bool(employer(company)) and employer(p.get("sirket", "")) == employer(company)


def rank(p: dict) -> float:
    return {"İşe alım": 2, "Yönetici": 4}.get(p.get("rol"), 3) + (0 if p.get("dogrulandi", True) else 0.5)


def step(p: dict) -> str | None:
    """"ilk" if a connection request makes sense. Not for people the user already knows or is connected to."""
    if p.get("gecmis") or p.get("bag") or p.get("derece") == "1" or p.get("ayrildi") or not p.get("linkedin"):
        return None
    return "ilk"


def code(key: str, what: str) -> str:
    return hashlib.sha256(f"{key}|{what}".encode()).hexdigest()[:10]


def suggest(everyone: dict[str, dict], ads: list[tuple[Job, str]], apps: list[dict], today: date, limit: int = WEEKLY) -> list[dict]:
    """At most one person per employer: the employers of the best ads first.
    `ads` are (ad, class) pairs, `apps` the ledger's open applications."""
    sent = [(p, date.fromisoformat(e["tarih"])) for p in everyone.values() for e in p.get("gecmis", []) if e["tur"] in STEPS]
    left = limit - sum((today - d).days < 7 for _, d in sent)
    places = []                                    # (weight, company, title, reason, url)
    for a in sorted(apps, key=lambda a: a["basvuru"], reverse=True):
        if defter.submitted(a) and not defter.closed(a) and a["basvuru"] and (defter.age(a, today) or 0) <= 45 and a["kanal"] != "LinkedIn":
            places.append((1 if any(defter.reached(a, s) for s in ("test", "video", "gorusme")) else 1.5, a["sirket"], a["pozisyon"], f"başvurun açık ({a['basvuru']})", ""))
    for j, c in ads:
        places.append((0 if c == "A" else 2, j.company, j.title, f"{c} sınıfı ilan", j.url))
    out, used = [], set()

    def offer(key: str, p: dict, title: str, why: str, url: str, weight: float) -> None:
        what = step(p)
        firm = employer(p.get("sirket", "")) or key
        busy = any(q is not p and employer(q.get("sirket", "")) == firm and (today - d).days < COMPANY_GAP for q, d in sent)
        if what and firm not in used and not busy:
            used.add(firm)
            out.append({"kisi": key, "kod": code(key, what), "adim": what, "ad": p["ad"], "unvan": p.get("unvan", ""), "sirket": p.get("sirket", ""),
                        "pozisyon": title, "neden": why, "ilan": url, "linkedin": p.get("linkedin", ""),
                        "dogrulandi": p.get("dogrulandi", True), "_": weight})

    for weight, company, title, why, url in sorted(places, key=lambda x: x[0]):
        here = sorted(((k, p) for k, p in everyone.items() if works_at(p, company) and step(p)), key=lambda kp: rank(kp[1]))
        if here:
            k, p = here[0]
            offer(k, p, title, why, url, weight)
    out.sort(key=lambda s: s["_"])
    return [{k: v for k, v in s.items() if k != "_"} for s in out[:max(0, left)]]


def uncovered(everyone: dict[str, dict], ads: list[tuple[Job, str]]) -> list[tuple[str, str]]:
    """Employers of class A ads without a known person, with a people search the user can open."""
    out = {}
    for j, c in ads:
        if c == "A" and not any(works_at(p, j.company) for p in everyone.values()):
            out[j.company] = "https://www.linkedin.com/search/results/people/?keywords=" + quote(f'{j.company} "İstanbul Üniversitesi-Cerrahpaşa"')
    return list(out.items())


def note(book: dict, everyone: dict[str, dict], key: str, what: str, day: str, text: str = "") -> None:
    p = book["kisiler"].setdefault(key, {k: everyone[key].get(k, "") for k in ("ad", "sirket")})
    p.setdefault("gecmis", []).append({"tarih": day, "tur": what, **({"not": text} if text else {})})


def take(book: dict, everyone: dict[str, dict], pressed: dict) -> int:
    """"İstek attım" presses from Telegram. A code names one person and one step, so a repeat changes nothing."""
    by_code = {code(k, s): (k, s) for k in everyone for s in STEPS}
    n = 0
    for kod, r in (pressed or {}).items():
        key, what = by_code.get(kod, (None, None))
        if key is None or any(e["tur"] == what for e in book["kisiler"].get(key, {}).get("gecmis", [])):
            continue
        try:
            day = date.fromisoformat(str(r["zaman"])[:10]).isoformat()
        except (KeyError, TypeError, ValueError):
            continue
        note(book, everyone, key, what, day)
        n += 1
    return n


def import_connections(book: dict, text: str) -> int:
    """LinkedIn's Connections.csv. Name, company, position, profile and date only; the e-mail column is dropped."""
    lines = text.lstrip("\ufeff").splitlines()
    start = next((i for i, x in enumerate(lines) if x.startswith("First Name,")), None)
    if start is None:
        raise ValueError("Connections.csv başlığı bulunamadı")
    n = 0
    for r in csv.DictReader(io.StringIO("\n".join(lines[start:]))):
        name, company = f"{r.get('First Name') or ''} {r.get('Last Name') or ''}".strip(), (r.get("Company") or "").strip()
        if not name:
            continue
        key = slug(r.get("URL") or "", name, company)
        p = book["kisiler"].setdefault(key, {})
        p.update(ad=name, sirket=company, unvan=(r.get("Position") or "").strip(), linkedin=(r.get("URL") or "").strip(), derece="1", dogrulandi=True)
        p.setdefault("bag", f"LinkedIn bağlantın ({(r.get('Connected On') or '').strip()})")
        n += 1
    return n


def import_backup(book: dict, everyone: dict[str, dict], entries: dict) -> int:
    """Contact states kept in the browser ("kisi:<slug>"), from the site's own backup file."""
    n = 0
    for k, e in entries.items():
        key = unquote(k[5:]).lower() if k.startswith("kisi:") else ""
        what = {"istek": "ilk", "baglandi": "ilk", "yazistik": "cevap", "gizli": "istemedi"}.get(e.get("stage"))
        if key in everyone and e.get("check") == "yok":
            book["kisiler"].setdefault(key, {k: everyone[key].get(k, "") for k in ("ad", "sirket")})["ayrildi"] = True
        if key in everyone and what and not everyone[key].get("gecmis"):
            note(book, everyone, key, what, (e.get("updated") or datetime.now().isoformat())[:10])
            n += 1
    return n


def current(limit: int = WEEKLY) -> tuple[list[dict], list[tuple[str, str]], dict, dict]:
    """(suggestions, employers without a contact, book, everyone) for today's ads."""
    from . import oto
    jobs, state = oto.all_jobs(), oto.read_json(oto.STATE_DIR / "durum.json", {})
    queue, fit = oto.todays_queue(jobs, state, 40)
    ads = [(j, fit[j.id]["sinif"]) for j in [*queue, *(h[0] for h in oto.by_hand(jobs, fit, state, 40))]]
    book = load()
    everyone = people(book, json.loads(PUBLIC.read_text(encoding="utf-8")))
    return suggest(everyone, ads, defter.build(defter.load())[0], datetime.now().date(), limit), uncovered(everyone, ads), book, everyone


def find(everyone: dict[str, dict], text: str) -> list[str]:
    hits = [k for k in everyone if text in {code(k, s) for s in STEPS} or text == k]
    return hits or [k for k, p in everyone.items() if _norm(text) and _norm(text) in _norm(p["ad"])]


def enabled() -> bool:
    """Off unless the user asks for it: config.yaml > basvuru.temas."""
    path = Path(__file__).resolve().parents[1] / "config.yaml"
    return bool((yaml.safe_load(path.read_text(encoding="utf-8")).get("basvuru") or {}).get("temas"))


def run_cli(args) -> int:
    if not enabled():
        print("Bağlantı isteği önerileri kapalı (config.yaml > basvuru.temas).")
        return 0
    book = load()
    everyone = people(book, json.loads(PUBLIC.read_text(encoding="utf-8")))
    if args.ice_aktar:
        text = Path(args.ice_aktar).read_text(encoding="utf-8-sig")
        try:
            n = import_backup(book, everyone, json.loads(text).get("entries", {})) if args.ice_aktar.lower().endswith(".json") else import_connections(book, text)
        except ValueError as error:
            print(f"Dosya okunamadı: {error}")
            return 1
        save(book)
        print(f"{n} kişi aktarıldı.")
        return 0
    for what, who in (("ilk", args.yazdim), ("istemedi", args.istemedi)):
        if not who:
            continue
        hits = find(everyone, who)
        if len(hits) != 1:
            print("Kişi bulunamadı." if not hits else "Birden çok kişi var: " + ", ".join(everyone[k]["ad"] for k in hits[:8]))
            return 1
        note(book, everyone, hits[0], what, datetime.now().date().isoformat(), getattr(args, "not") or "")
        save(book)
        print(f"Kaydedildi: {everyone[hits[0]]['ad']}, {STEPS.get(what, what)}")
        return 0
    rows, missing, _, _ = current()
    for s in rows:
        print(f"\n[{s['kod']}] {s['ad']} - {s['sirket']}{', ' + s['unvan'] if s['unvan'] else ''}{'' if s['dogrulandi'] else ' (doğrulanmadı, önce profile bak)'}\n"
              f"  {STEPS[s['adim']]}: {s['neden']}{', ' + s['pozisyon'] if s['pozisyon'] else ''}\n  {s['linkedin']}")
    if not rows:
        print("Bu hafta bağlantı isteği önerisi yok.")
    if missing:
        print("\nListede kimsesi olmayan A sınıfı şirketler (aramayı sen aç, okulundan mezun var mı bak):")
        for company, url in missing:
            print(f"  {company}: {url}")
    return 0
