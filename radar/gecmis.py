"""What was applied to: the ad behind every application, kept for good, and what the history says.

    python -m radar gecmis              # analysis of the applications in the ledger
    python -m radar gecmis --topla      # recover ad texts from the git history of data/jobs.json
    python -m radar gecmis --mail 2026-01-01 2026-03-31   # add application mails of a period to the ledger

The store (data/jobs.json) drops old ads, so the text of an applied ad is copied to the private
cv/ozel/basvuru_ilanlari.json on every submission and every daily run. Unknown stays empty. Classes are
computed with TODAY's rules, some of which were written after reading this history: a consistency check,
not a prediction test.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from . import defter, match, uygunluk
from .models import Job

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "cv" / "ozel"
ADS = PRIVATE / "basvuru_ilanlari.json"
GRADUATION = "2026-07-01"
MIN_TEXT = 200
log = logging.getLogger("radar")

BUCKETS = ("Deneyim istemiyor", "Yeni mezun", "0-1 yıl", "0-2 yıl", "0-3 yıl", "1-3 yıl", "2-4 yıl", "3-5 yıl", "5+ yıl",
           "Belirtilmemiş")
# how binding the experience wish is, read from the sentences that mention experience
NATURE = (
    ("Staj sayılıyor", r"(intern|staj)\w*[^.\n]{0,40}(count|accept|consider|sayil|dahil|kabul)|including (intern|co-?op)|(intern\w*|co-?op) experience"),
    ("Akademik deneyim sayılıyor", r"(academic|university|student|formula|tez|akademik)\w*[^.\n]{0,30}(experience|project|deneyim|proje)"),
    ("Eşdeğeri kabul", r"or equivalent (practical )?experience|equivalent (experience|combination)|veya (esdeger|benzeri) (deneyim|tecrube)"),
    ("Tercih", uygunluk.OPTIONAL),
    ("Zorunlu", uygunluk.REQUIRED + r"|at least|en az"),
)
WORDS = r"experience|deneyim|tecrube"


def load(path: Path | None = None) -> dict:
    path = path or ADS
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(items: dict, path: Path | None = None) -> None:
    path = path or ADS
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def key(a: dict) -> str:
    return a["ilan"][0] if a["ilan"] else f"{defter.company_key(a['sirket'])}|{a['pozisyon']}|{a['basvuru']}"


def snapshot(job: Job | dict) -> dict:
    d = job.to_dict() if isinstance(job, Job) else dict(job)
    required = {k: str(d.get(k) or "") for k in ("source", "native_id", "title", "company", "location", "url")}
    return required | {k: d[k] for k in ("posted", "description", "extra") if d.get(k)} \
        | {"ilan_no": d.get("id") or f"{d.get('source')}:{d.get('native_id')}"}


def find_ad(a: dict, ads: dict[str, dict]) -> tuple[dict | None, str]:
    """(ad, how it was matched). The ad number is certain; the same company and title is only probable."""
    for i in a["ilan"]:
        if i in ads:
            return ads[i], "numara"
    if a["pozisyon"]:
        own = defter.company_key(a["sirket"])
        for ad in ads.values():
            if defter.company_key(ad.get("company", "")) == own and defter.same_title(ad.get("title", ""), a["pozisyon"]):
                return ad, "baslik"
    return None, ""


def keep(apps: list[dict], jobs, source: str, items: dict | None = None) -> int:
    """Copy the ads of applications that have no copy yet. Returns how many were added."""
    stored = load() if items is None else items
    ads = {}
    for j in jobs:
        d = snapshot(j)
        if len(d.get("description") or "") >= MIN_TEXT:
            ads[d["ilan_no"]] = d
    added = 0
    for a in apps:
        if key(a) in stored:
            continue
        ad, how = find_ad(a, ads)
        if ad:
            stored[key(a)] = {**ad, "eslesme": how, "guven": "yüksek" if how == "numara" else "orta", "kaynak": source,
                              "alindi": date.today().isoformat()}
            added += 1
    if added and items is None:
        save(stored)
    return added


def keep_current(jobs) -> int:
    apps, _ = defter.build(defter.load())
    return keep([a for a in apps if defter.submitted(a)], jobs, "güncel tarama")


def keep_sent(job: Job, pdf: Path | None, day: str) -> None:
    """At the moment of submission: the ad as it was, its class and the CV that went with it."""
    stored = load()
    fit = uygunluk.assess(job)
    copy = None
    if pdf and pdf.exists():
        copy = PRIVATE / "basvuru_cv" / f"{day}-{re.sub(r'[^A-Za-z0-9-]+', '_', job.id)}.pdf"
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, copy)
    stored[job.id] = {**snapshot(job), "eslesme": "numara", "guven": "yüksek", "kaynak": "gönderim", "alindi": day,
                      "sinif_o_gun": fit["sinif"], "cv_kopyasi": copy.name if copy else ""}
    save(stored)


def from_history(apps: list[dict]) -> int:
    """Every version of data/jobs.json that git knows, newest text of an ad wins."""
    def git(*args) -> bytes:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout

    keys = {defter.company_key(a["sirket"]) for a in apps}
    ids = {i for a in apps for i in a["ilan"]}

    def read(commit: str) -> list[dict]:
        data = json.loads(git("show", f"{commit}:data/jobs.json"))
        rows = data if isinstance(data, list) else list(data.values())
        return [x for x in rows if x.get("id") in ids or defter.company_key(x.get("company", "")) in keys]

    commits = git("log", "--format=%h", "--reverse", "--", "data/jobs.json").decode().split()
    best: dict[str, dict] = {}
    with ThreadPoolExecutor(4) as pool:
        for rows in pool.map(read, commits):
            for x in rows:
                d = snapshot(x)
                if len(d.get("description") or "") >= MIN_TEXT:
                    best[d["ilan_no"]] = d
    stored = load()
    added = keep(apps, best.values(), "git geçmişi", stored)
    save(stored)
    return added


# ---- reading the history
def bucket(exp: dict, text: str) -> str:
    low, high = exp.get("min"), exp.get("max")
    if exp.get("level") in ("yeni_mezun", "staj") or (low is None and re.search(uygunluk.NEW_GRAD, text)):
        return "Yeni mezun"
    if low is None:
        if re.search(r"(no|without) (prior |previous )?experience|deneyim sarti (yok|aranm)|tecrubesiz", text):
            return "Deneyim istemiyor"
        return "Belirtilmemiş"
    if low >= 5:
        return "5+ yıl"
    if low >= 3:
        return "3-5 yıl"
    if low >= 2:
        return "2-4 yıl"
    if low >= 1:
        return "1-3 yıl"
    top = high if high is not None else 3
    return "0-1 yıl" if top <= 1 else "0-2 yıl" if top <= 2 else "0-3 yıl"


def nature(text: str) -> str:
    parts = [p for p in re.split(r"[.;\n•·*]", text) if re.search(WORDS, p)]
    for label, rx in NATURE[:3]:                       # something besides full-time work counts
        if any(re.search(rx, p) for p in parts):
            return label
    wish = dict(NATURE)
    if any(re.search(wish["Zorunlu"], p) and not re.search(wish["Tercih"], p) for p in parts):
        return "Zorunlu"                               # one binding sentence outweighs a nice-to-have
    return "Tercih" if any(re.search(wish["Tercih"], p) for p in parts) else "Belirtilmemiş"


def assess_ad(ad: dict, own=None) -> dict:
    job = match.analyze(Job(**{k: v for k, v in ad.items() if k in Job.__dataclass_fields__}))
    fit = uygunluk.assess(job, own)
    text = match._lite(f"{job.title}\n{job.description}")
    return {"sinif": fit["sinif"], "engel": fit["engel"], "deneyim": bucket(job.experience or {}, text), "nitelik": nature(text),
            "eksik": [r["sart"] for r in fit["sartlar"] if r["onem"] == "zorunlu" and r["durum"] == "yok"],
            "egitim": (job.education or {}).get("level", ""), "izin": job.permit, "sektor": job.sectors,
            "gpa": bool(re.search(r"\b(c?gpa|gno|agno|not ortalama\w*|grade point|2:1)\b", text))}


def analyse(events: list[dict], stored: dict, today: date, own=None) -> dict:
    apps = [a for a in defter.build(events)[0] if defter.submitted(a)]
    rows = []
    for a in apps:
        ad = stored.get(key(a))
        rows.append({"a": a, "ilan": assess_ad(ad, own) if ad else None, "eslesme": ad["eslesme"] if ad else "",
                     "donem": "mezuniyet öncesi" if a["basvuru"] and a["basvuru"] < GRADUATION else "mezuniyet sonrası"})
    return {"satirlar": rows, "bugun": today.isoformat()}


def outcomes(rows: list[dict], label) -> list[tuple]:
    """(group, applications, with ad, rejections, tests or videos, human interviews)"""
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(label(r), []).append(r)
    return sorted([(g, len(v), sum(bool(r["ilan"]) for r in v), sum(defter.reached(r["a"], "ret") for r in v),
                    sum(defter.reached(r["a"], "test") or defter.reached(r["a"], "video") for r in v),
                    sum(defter.reached(r["a"], "gorusme") for r in v)) for g, v in groups.items()], key=lambda x: -x[1])


TABLES = (
    ("Dönem", lambda r: r["donem"]),
    ("Kanal", lambda r: r["a"]["kanal"] or "bilinmiyor"),
    ("Bugünkü sınıf", lambda r: r["ilan"]["sinif"] if r["ilan"] else "ilan yok"),
    ("Deneyim aralığı", lambda r: r["ilan"]["deneyim"] if r["ilan"] else "ilan yok"),
    ("Deneyim şartının niteliği", lambda r: r["ilan"]["nitelik"] if r["ilan"] else "ilan yok"),
    ("Başvuru ayı", lambda r: r["a"]["basvuru"][:7] or "bilinmiyor"),
)


def report(data: dict) -> str:
    rows = data["satirlar"]
    with_ad = [r for r in rows if r["ilan"]]
    n = len(with_ad)
    share = lambda k: f"{k} (%{round(100 * k / n)})" if n else "0"      # noqa: E731
    out = [f"Benzersiz başvuru: {len(rows)}  |  ilan metni olan: {n} (numarayla {sum(r['eslesme'] == 'numara' for r in rows)}, "
           f"başlıkla {sum(r['eslesme'] == 'baslik' for r in rows)})  |  metni olmayan: {len(rows) - n}",
           "Sınıflar bugünkü kuralla hesaplanır. Metni olmayan başvurular için hiçbir şey varsayılmaz.", ""]
    if n:
        engel = Counter(e.split(":")[0] for r in with_ad for e in r["ilan"]["engel"])
        missing = Counter(s for r in with_ad for s in r["ilan"]["eksik"])
        out += [f"Metni olanlarda: başvur sınıfı (A/B) {share(sum(r['ilan']['sinif'] in uygunluk.QUEUE for r in with_ad))}, "
                f"kesin engelli {share(sum(bool(r['ilan']['engel']) for r in with_ad))}, "
                f"zorunlu becerisi eksik {share(sum(bool(r['ilan']['eksik']) for r in with_ad))}, "
                f"çalışma izni gereken {share(sum(r['ilan']['izin'] == 'gerekli' for r in with_ad))}, "
                f"not ortalaması anan {share(sum(r['ilan']['gpa'] for r in with_ad))}",
                "Engeller: " + (", ".join(f"{k} {v}" for k, v in engel.most_common()) or "yok"),
                "En sık eksik zorunlu: " + (", ".join(f"{k} {v}" for k, v in missing.most_common(6)) or "yok"), ""]
    for title, label in TABLES:
        out.append(f"{title:<28} başvuru  metin  ret  test/video  görüşme")
        table = outcomes(rows, label)
        if title == "Başvuru ayı":
            table = sorted(table)
        out += [f"  {g[:26]:<26}{a:>8}{b:>7}{c:>5}{d:>12}{e:>9}" for g, a, b, c, d, e in table]
        out.append("")
    silent = [r["a"] for r in rows if not defter.closed(r["a"])]
    old = sum(1 for a in silent if a["basvuru"] and (date.fromisoformat(data["bugun"]) - date.fromisoformat(a["basvuru"])).days > 60)
    out.append(f"Sonuçlanmamış: {len(silent)} ({old} tanesi 60 günden eski, büyük olasılıkla sessiz eleme ama ret sayılmıyor).")
    return "\n".join(out)


# ---- older mails
def read_mails(since: str, until: str) -> int:
    from . import oto
    folder = oto.STATE_DIR / "gecmis"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"mail-{since}.json"
    (folder / name).unlink(missing_ok=True)
    prompt = oto.mail_prompt(since, f"cv/ozel/oto/gecmis/{name}").replace(
        "tarihinden bugüne gelen", f"ile {until} tarihleri arasında gelen (Gmail: after ve before kullan, bütün sayfaları gez)")
    oto.run_claude(prompt, folder / f"mail-{since}.log", oto.writes(oto.MAIL_ONLY, f"cv/ozel/oto/gecmis/{name}"), timeout=25 * 60)
    found = oto.read_json(folder / name, None)
    if not isinstance(found, list):
        return -1
    return len(found)


def merge_mails(events: list[dict]) -> int:
    """Add what the period runs found (no Telegram messages for old mail)."""
    from . import oto
    added = 0
    for f in sorted((oto.STATE_DIR / "gecmis").glob("mail-*.json")):
        added += defter.add(events, [e for e in oto.read_json(f, []) if isinstance(e, dict)])
    return added


def run_cli(args) -> int:
    events = defter.load()
    if args.mail:
        n = read_mails(*args.mail)
        print("Mailler okunamadı." if n < 0 else f"{args.mail[0]} - {args.mail[1]}: {n} kayıt bulundu (deftere eklemek için --ekle).")
        return 1 if n < 0 else 0
    if args.ekle:
        backup = PRIVATE / "yedek" / f"defter-{datetime.now():%Y-%m-%d-%H%M}.json"
        defter.save(events, backup)
        n = merge_mails(events)
        defter.save(events)
        print(f"Deftere {n} yeni olay eklendi. Yedek: {backup.name}")
        return 0
    if args.topla:
        apps = [a for a in defter.build(events)[0] if defter.submitted(a)]
        print(f"{from_history(apps)} ilan metni eklendi, toplam {len(load())}.")
        return 0
    print(report(analyse(events, load(), date.today())))
    return 0
