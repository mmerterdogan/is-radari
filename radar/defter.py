"""Application ledger: what was sent, what came back, and how often a real person invited the user.

    python -m radar defter              # counts, KPI, follow-up windows, open items
    python -m radar defter --sil <no>   # delete one application's events (--sil hepsi: everything)
    python -m radar defter --csv dosya  # export

The private file cv/ozel/defter.json holds dated events, each with its source (mail id, LinkedIn job id). The
applications are derived from the events on every read, so adding an event twice changes nothing and a wrong
event can simply be removed. Fields that are not known stay empty.
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from .models import _norm

PATH = Path(__file__).resolve().parents[1] / "cv" / "ozel" / "defter.json"
# An automatic receipt is "basvuru", never a positive answer. "video" (recorded questions, no person) and
# "gorusme" (invitation from a real person) are separate on purpose: only the second one counts for the KPI.
STAGES = {"taslak": "Taslak, gönderilmedi", "basvuru": "Başvuruldu", "goruntulendi": "Şirket görüntüledi",
          "bilgi": "Bilgi/ek adım", "supheli": "Şüpheli mail", "belge": "Ek belge istendi", "yanit": "İnsandan mesaj",
          "test": "Test", "video": "Kayıtlı video mülakat", "gorusme": "İnsanla görüşme",
          "teklif": "Teklif", "ret": "Ret", "vazgecti": "Vazgeçtin"}
CLOSING = {"ret", "teklif", "vazgecti"}
WINDOWS = (7, 14, 30, 60, 90)
ALIAS = {"teitech": "tei"}      # TEI Teknoloji A.Ş. is TEI's own subsidiary
GENERIC = {"muhendisi", "muhendis", "engineer", "engineering", "the", "and", "ve", "of", "in"}


@lru_cache(maxsize=4096)      # the ledger compares every event with every application
def company_key(name: str) -> str:
    """"TEI - TUSAŞ Motor Sanayii A.Ş." and "TEI - TUSAŞ Engine Industries" are one employer."""
    words = _norm(name).split()
    if not words:
        return ""
    key = " ".join(words[:2]) if len(words[0]) < 3 and len(words) > 1 else words[0]
    return ALIAS.get(key, key)


@lru_cache(maxsize=8192)
def _words(title: str) -> frozenset:
    return frozenset(_norm(title).split()) - GENERIC


def same_title(a: str, b: str) -> bool:
    """Same position? Word sets must be nearly equal, so "Türbin Dönen" and "Türbin Sabit" stay apart."""
    x, y = _words(a), _words(b)
    if not x or not y:
        return _norm(a) == _norm(b)
    return len(x & y) / len(x | y) >= 0.8


def load(path: Path | None = None) -> list[dict]:
    path = path or PATH
    return json.loads(path.read_text(encoding="utf-8"))["olaylar"] if path.exists() else []


def save(events: list[dict], path: Path | None = None) -> None:
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"olaylar": events}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def valid(e: dict) -> bool:
    try:
        date.fromisoformat(str(e.get("tarih", ""))[:10])
    except ValueError:
        return False
    return e.get("tur") in STAGES and bool(str(e.get("sirket") or "").strip())


def add(events: list[dict], new: list[dict]) -> int:
    """Append the valid events that are not there yet (same source and kind = same event)."""
    have = {(e.get("kaynak"), e["tur"]) for e in events if e.get("kaynak")}
    n = 0
    for e in new:
        if not valid(e) or (e.get("kaynak") and (e["kaynak"], e["tur"]) in have):
            continue
        events.append({k: v for k, v in e.items() if v not in (None, "", [])})
        have.add((e.get("kaynak"), e["tur"]))
        n += 1
    return n


def _receipt(a: dict, e: dict) -> bool:
    """Is this mail the receipt of a submission Radar logged itself? One application, not a second one."""
    logged = [h for h in a["gecmis"] if h["tur"] == "basvuru"]
    return (len(logged) == 1 and str(logged[0].get("kaynak", "")).startswith("radar:")
            and not str(e.get("kaynak", "")).startswith("radar:")
            and 0 <= (date.fromisoformat(e["tarih"][:10]) - date.fromisoformat(logged[0]["tarih"][:10])).days <= 3)


def _find(apps: list[dict], e: dict) -> dict | None:
    """The application an event belongs to."""
    if e.get("ilan"):
        for a in apps:
            if e["ilan"] in a["ilan"]:
                return a
    own = [a for a in apps if company_key(a["sirket"]) == company_key(e["sirket"])]
    if e.get("pozisyon"):
        hits = [a for a in own if a["pozisyon"] and same_title(a["pozisyon"], e["pozisyon"])]
        if e["tur"] == "basvuru" and e.get("ilan"):      # another LinkedIn ad id is another application
            hits = [a for a in hits if not any(i.startswith("linkedin:") for i in a["ilan"])
                    or not e["ilan"].startswith("linkedin:")]
        return hits[-1] if hits else None
    # no position in the mail: only safe when there is exactly one candidate
    if e["tur"] != "basvuru":
        return own[0] if len(own) == 1 else None
    pending = [a for a in own if _receipt(a, e)]
    return pending[0] if len(pending) == 1 else None


def build(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(applications, events that could not be tied to one application)."""
    apps: list[dict] = []
    loose: list[dict] = []
    order = lambda e: (e["tarih"][:10], list(STAGES).index(e["tur"]), not str(e.get("kaynak", "")).startswith("radar:"))   # noqa: E731
    for e in sorted(events, key=order):
        a = None if e["tur"] == "supheli" else _find(apps, e)          # never part of a real application
        if a is None:
            if e["tur"] in ("goruntulendi", "bilgi", "belge", "yanit", "supheli") or (e["tur"] != "basvuru" and not e.get("pozisyon")):
                loose.append(e)
                continue
            a = {"no": len(apps) + 1, "sirket": e["sirket"], "pozisyon": e.get("pozisyon", ""), "ulke": e.get("ulke", ""),
                 "kanal": e.get("kanal", ""), "ats": e.get("ats", ""), "ilan": [], "basvuru": "", "cv": "", "sinif": "",
                 "gecmis": [], "tekrar": 0}
            apps.append(a)
        if e["tur"] == "basvuru":
            a["tekrar"] += bool(a["basvuru"]) and not _receipt(a, e)
            a["basvuru"] = a["basvuru"] or e["tarih"][:10]
        for k in ("pozisyon", "ulke", "kanal", "ats", "cv", "sinif"):
            a[k] = a[k] or e.get(k, "")
        if e.get("ilan") and e["ilan"] not in a["ilan"]:
            a["ilan"].append(e["ilan"])
        a["gecmis"].append({k: e[k] for k in ("tarih", "tur", "kaynak", "not", "zaman") if e.get(k)})
    return apps, loose


def reached(a: dict, stage: str) -> bool:
    return any(h["tur"] == stage for h in a["gecmis"])


def submitted(a: dict) -> bool:
    """A draft is not an application; an answer proves there was one even if the receipt was lost."""
    return any(h["tur"] != "taslak" for h in a["gecmis"])


def closed(a: dict) -> bool:
    return any(h["tur"] in CLOSING for h in a["gecmis"])


def age(a: dict, today: date) -> int | None:
    return (today - date.fromisoformat(a["basvuru"])).days if a["basvuru"] else None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a proportion; usable with small counts."""
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def kpi(apps: list[dict], today: date, window: int = 30) -> dict:
    """Human Interview Invitation Rate over unique applications whose follow-up window is over.
    An application that already has a final answer is mature whatever its age; an open young one is "waiting"."""
    sent = [a for a in apps if submitted(a) and not (reached(a, "vazgecti") and not reached(a, "gorusme"))]    # the user left, not the company
    mature = [a for a in sent if closed(a) or reached(a, "gorusme") or age(a, today) is None or age(a, today) >= window]
    hit = sum(reached(a, "gorusme") for a in mature)
    low, high = wilson(hit, len(mature))
    return {"pencere": window, "toplam": len(sent), "olgun": len(mature), "bekleyen": len(sent) - len(mature),
            "gorusme": hit, "oran": hit / len(mature) if mature else None, "alt": low, "ust": high}


def breakdown(apps: list[dict], today: date, field: str, window: int = 30) -> list[tuple]:
    groups: dict[str, list] = {}
    for a in apps:
        if submitted(a):
            groups.setdefault(company_key(a["sirket"]) if field == "sirket" else a[field] or "bilinmiyor", []).append(a)
    rows = [(g, len(v), kpi(v, today, window)["olgun"], sum(reached(a, "ret") for a in v),
             sum(reached(a, "test") or reached(a, "video") for a in v), sum(reached(a, "gorusme") for a in v))
            for g, v in groups.items()]
    return sorted(rows, key=lambda r: -r[1])


def open_count(apps: list[dict], company: str, today: date, days: int = 60) -> int:
    """Applications at one employer that are still undecided and recent."""
    return sum(1 for a in apps if company_key(a["sirket"]) == company_key(company) and submitted(a) and not closed(a)
               and (age(a, today) or 0) <= days and a["basvuru"])


def already(apps: list[dict], company: str, title: str, today: date, days: int = 180) -> bool:
    """Was this position (from any platform) applied to in the last `days`?"""
    return any(company_key(a["sirket"]) == company_key(company) and submitted(a) and same_title(a["pozisyon"], title)
               and (age(a, today) is None or age(a, today) <= days) for a in apps)


def report(events: list[dict], today: date) -> str:
    apps, loose = build(events)
    sent = [a for a in apps if submitted(a)]
    pct = lambda x: f"%{100 * x:.1f}".replace(".", ",")   # noqa: E731
    out = [f"Benzersiz başvuru: {len(sent)}  (mükerrer gönderim: {sum(a['tekrar'] for a in sent)}, "
           f"yarım kalan taslak: {len(apps) - len(sent)})", ""]
    count = Counter(t for a in sent for t in {h["tur"] for h in a["gecmis"]})
    out += [f"  {STAGES[s]:<24}{count.get(s, 0):>4}" for s in STAGES if s not in ("taslak", "basvuru", "bilgi")]
    out.append(f"  {'Hiç yanıt yok':<24}{sum(not any(h['tur'] not in ('basvuru', 'bilgi', 'goruntulendi') for h in a['gecmis']) for a in sent):>4}")
    out += ["", "İnsanla görüşme daveti oranı (süresi dolan başvurular içinde, %95 güven aralığı):"]
    for w in WINDOWS:
        k = kpi(apps, today, w)
        rate = "-" if k["oran"] is None else f"{pct(k['oran'])} ({pct(k['alt'])} - {pct(k['ust'])})"
        out.append(f"  {w:>2} gün: {k['gorusme']}/{k['olgun']}  {rate}   bekleyen {k['bekleyen']}")
    for f, title in (("kanal", "Kanal"), ("ulke", "Ülke"), ("sinif", "Uygunluk sınıfı"), ("sirket", "Şirket (en çok 8)")):
        out += ["", f"{title:<22} başvuru  ret  test/video  görüşme"]
        out += [f"  {g[:20]:<20}{n:>8}{r:>5}{t:>12}{i:>9}" for g, n, _, r, t, i in breakdown(apps, today, f)[:8]]
    if loose:
        out += ["", f"Tek bir başvuruya bağlanamayan {len(loose)} olay (şirkete birden çok başvuru var):"]
        out += [f"  {e['tarih'][:10]} {STAGES[e['tur']]}: {e['sirket']}" for e in loose[:12]]
    return "\n".join(out)


def run_cli(args) -> int:
    events, today = load(), datetime.now().date()
    if not events:
        print(f"Defter boş: {PATH}")
        return 0
    apps, _ = build(events)
    if args.sil:
        if args.sil == "hepsi":
            save([])
            print("Defterdeki bütün kayıtlar silindi.")
            return 0
        gone = next((a for a in apps if str(a["no"]) == args.sil), None)
        if not gone:
            print("Bu numarada başvuru yok.")
            return 1
        drop = {(h["tarih"], h["tur"], h.get("kaynak")) for h in gone["gecmis"]}
        save([e for e in events if not (company_key(e["sirket"]) == company_key(gone["sirket"])
                                        and (e["tarih"], e["tur"], e.get("kaynak")) in drop)])
        print(f"Silindi: {gone['sirket']} - {gone['pozisyon']}")
        return 0
    if args.vazgec:
        gone = next((a for a in apps if str(a["no"]) == args.vazgec), None)
        if not gone or closed(gone):
            print("Bu numarada açık başvuru yok.")
            return 1
        add(events, [{"tarih": today.isoformat(), "tur": "vazgecti", "sirket": gone["sirket"], "pozisyon": gone["pozisyon"], "ilan": (gone["ilan"] or [""])[0]}])
        save(events)
        print(f"Vazgeçildi: {gone['sirket']} - {gone['pozisyon']}")
        return 0
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["no", "sirket", "pozisyon", "ulke", "kanal", "ats", "basvuru", "cv", "sinif", "son_asama", "ilan"])
            for a in apps:
                w.writerow([a["no"], a["sirket"], a["pozisyon"], a["ulke"], a["kanal"], a["ats"], a["basvuru"], a["cv"],
                            a["sinif"], STAGES[a["gecmis"][-1]["tur"]], " ".join(a["ilan"])])
        print(f"{len(apps)} kayıt yazıldı: {args.csv}")
        return 0
    if args.liste:
        for a in apps:
            print(f"{a['no']:>3}  {a['basvuru'] or '    ?     '}  {STAGES[a['gecmis'][-1]['tur']]:<22} {a['sirket'][:30]} - {a['pozisyon'][:60]}")
        return 0
    print(report(events, today))
    return 0
