"""site/akademik.json: schema check and merging of new opportunity records.

The file is public. Nothing about the candidate (grades, scores, contact details) may be written into it.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

PATH = Path(__file__).resolve().parents[1] / "site" / "akademik.json"

CATEGORIES = ("Yüksek lisans programı", "Doktora", "Burs ve program", "Araştırma ve bursiyer",
              "Eğitim ve sertifika", "Etkinlik ve yarışma", "Yayın ve bildiri", "Öğrenci avantajı")
GROUPS = ("Genel burs ve programlar", "Modelleme, simülasyon ve yapay zekâ", "Hesaplamalı mekanik, tasarım ve optimizasyon",
          "Havacılık, uzay ve motor", "Robotik, mekatronik ve kontrol", "Üretim, malzeme ve akışkan")
OLD_GROUPS = {"Üretim, malzeme, enerji ve akışkan": "Üretim, malzeme ve akışkan"}
GOALS = ("simdi", "yl2027", "doktora")
FUNDING = ("tam", "kismi", "maasli", "ucretli", "ucretsiz", "bilinmiyor")
KINDS = ("zorunlu", "tercih", "kosullu", "muaf", "bilinmiyor")
FIELDS = ("gno_lisans", "gno_yl", "ales", "ielts", "toefl", "yds", "ingilizce", "almanca", "gre", "derece",
          "uyruk", "yas", "deneyim_yil", "yayin", "diger")
DATE_FIELDS = ("acilis", "son_basvuru", "burs_son_basvuru", "kontrol", "eklendi")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# own grades and scores must never end up in a public record
PRIVATE = re.compile(r"\b2[.,]95\b|\bALES(?:'?in|'?niz)?\s*(?:puanın\s*)?76\b|@gmail\.com", re.I)


def problems(item: dict) -> list[str]:
    """Why this record must not be published. Empty list means it is fine."""
    out = []
    if not str(item.get("baslik", "")).strip():
        out.append("başlık yok")
    if not str(item.get("link", "")).startswith("https://"):
        out.append("link https değil")
    if item.get("kategori") not in CATEGORIES:
        out.append(f"kategori: {item.get('kategori')}")
    if item.get("alan_grubu") not in GROUPS:
        out.append(f"alan_grubu: {item.get('alan_grubu')}")
    if item.get("hedef", "simdi") not in GOALS:
        out.append(f"hedef: {item.get('hedef')}")
    for name in DATE_FIELDS:
        value = item.get(name, "")
        if value and not (isinstance(value, str) and DATE.fullmatch(value) and _real_date(value)):
            out.append(f"{name}: {value}")
    funding = item.get("finansman")
    if funding is not None and (not isinstance(funding, dict) or funding.get("durum") not in FUNDING):
        out.append(f"finansman: {funding}")
    for req in item.get("sartlar_liste") or []:
        if req.get("tur") not in KINDS or req.get("alan") not in FIELDS:
            out.append(f"şart: {req.get('tur')}/{req.get('alan')}")
    if not isinstance(item.get("resmi", False), bool):
        out.append("resmi true/false olmalı")
    if PRIVATE.search(json.dumps(item, ensure_ascii=False)):
        out.append("kişisel veri")
    return out


def _real_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def clean(value: Any) -> Any:
    """House style for published text: no long dashes, no semicolons."""
    if isinstance(value, str):
        value = value.replace("–", "-").replace("—", "-")
        return value if value.startswith("http") else re.sub(r"\s*;\s*", ", ", value).strip()
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    return value


def _fold(text: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text).casefold())


def make_id(item: dict) -> str:
    return hashlib.sha1(f"{item.get('link')}|{_fold(item.get('baslik'))}".encode()).hexdigest()[:12]


def merge(current: list[dict], incoming: list[dict], today: str) -> tuple[list[dict], list[tuple[str, list[str]]]]:
    """Add or update records. A record matches by id, else by link and title, else by title and institution.

    Returns the new list and the rejected records with their reasons. The first `eklendi` date is kept and
    a record read from an official page is not overwritten by one that was not.
    """
    items = [dict(x) for x in current]
    rejected = []
    index: dict[object, int] = {}

    def keys(x):
        return [x.get("id"), (x.get("link"), _fold(x.get("baslik"))), (_fold(x.get("baslik")), _fold(x.get("kurum")))]

    for n, x in enumerate(items):
        x["alan_grubu"] = OLD_GROUPS.get(x.get("alan_grubu"), x.get("alan_grubu"))
        for k in keys(x):
            if k:
                index[k] = n
    for raw in incoming:
        new = clean(raw)
        new["alan_grubu"] = OLD_GROUPS.get(new.get("alan_grubu"), new.get("alan_grubu"))
        bad = problems(new)
        if bad:
            rejected.append((str(new.get("baslik", "?")), bad))
            continue
        at = next((index[k] for k in keys(new) if k and k in index), None)
        if at is None:
            new["id"] = new.get("id") or make_id(new)
            new["eklendi"] = new.get("eklendi") or today
            at = len(items)
            items.append(new)
        else:
            old = items[at]
            if old.get("resmi") is True and new.get("resmi") is not True:
                continue
            items[at] = {**old, **new, "id": old["id"], "eklendi": old.get("eklendi") or today}
        for k in keys(items[at]):
            if k:
                index[k] = at
    return items, rejected


def add_files(paths: list[Path], today: str, target: Path = PATH) -> tuple[int, int, list[tuple[str, list[str]]]]:
    """Merge `{"items": [...]}` files into the published file. Returns (added, total, rejected)."""
    data = json.loads(target.read_text(encoding="utf-8"))
    incoming = [x for p in paths for x in json.loads(Path(p).read_text(encoding="utf-8"))["items"]]
    items, rejected = merge(data["items"], incoming, today)
    added = len(items) - len(data["items"])
    target.write_text(json.dumps({"updated": today, "items": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return added, len(items), rejected


def upcoming(items: list[dict], today: date, days: int = 21, limit: int = 8) -> list[tuple[str, dict]]:
    """Application and scholarship dates that fall due soon, only for things one applies to."""
    until, start = (today + timedelta(days=days)).isoformat(), today.isoformat()
    apply = ("Yüksek lisans programı", "Doktora", "Burs ve program", "Araştırma ve bursiyer")
    out = []
    for x in items:
        dates = sorted(d for d in (x.get("son_basvuru"), x.get("burs_son_basvuru")) if d and start <= d <= until)
        if dates and x.get("kategori") in apply and x.get("uygunluk") in ("Çok uygun", "Uygun"):
            out.append((dates[0], x))
    # best field fit first when there is no room for all, then by date
    out.sort(key=lambda r: (r[1]["uygunluk"] != "Çok uygun", r[0]))
    return sorted(out[:limit], key=lambda r: r[0])


def run_cli(args) -> int:
    today = date.today().isoformat()
    if args.islem == "paket":
        items = json.loads(PATH.read_text(encoding="utf-8"))["items"]
        text = " ".join(args.dosyalar)
        hits = [x for x in items if x["id"] == text] or [x for x in items if text and _fold(text) in _fold(x.get("baslik"))]
        if len(hits) != 1:
            print("Kayıt bulunamadı." if not hits else "Birden çok kayıt: " + " | ".join(f"{x['id']} {x['baslik'][:50]}" for x in hits[:10]))
            return 1
        folder = PATH.parents[1] / "cv" / "ozel" / "akademik" / hits[0]["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "kontrol_listesi.md").write_text(checklist(hits[0]), encoding="utf-8")
        print(folder / "kontrol_listesi.md")
        return 0
    if args.islem == "ekle":
        added, total, rejected = add_files(args.dosyalar, today)
        print(f"{added} yeni, toplam {total}, {len(rejected)} reddedildi")
        for title, why in rejected:
            print(f"  - {title}: {', '.join(why)}")
        return 0
    items = json.loads(PATH.read_text(encoding="utf-8"))["items"]
    bad = [(x.get("baslik"), problems(x)) for x in items if problems(x)]
    for title, why in bad:
        print(f"{title}: {', '.join(why)}")
    official = sum(x.get("resmi") is True for x in items)
    print(f"{len(items)} kayıt, {official} resmî sayfadan doğrulanmış, {len(bad)} sorunlu")
    return 1 if bad else 0


def checklist(item: dict) -> str:
    """What to prepare for one application, from the record only. Nothing is sent and no text is written for the user."""
    lines = [f"# {item.get('baslik')}", "", f"- Kurum: {item.get('kurum', '')} ({item.get('ulke', '')})", f"- Sayfa: {item.get('link')}"]
    for label, key in (("Son başvuru", "son_basvuru"), ("Saat", "son_basvuru_saat"), ("Saat dilimi", "saat_dilimi"), ("Burs son başvuru", "burs_son_basvuru"),
                       ("Tarih notu", "son_basvuru_metin"), ("Başvuru ücreti", "basvuru_ucreti"), ("Mecburi hizmet / geri ödeme", "zorunlu_hizmet")):
        if item.get(key):
            lines.append(f"- {label}: {item[key]}")
    funding = (item.get("finansman") or {}).get("metin")
    if funding:
        lines.append(f"- Finansman: {funding}")
    if item.get("tarih_tahmini"):
        lines.append("- DİKKAT: tarihin yılı sayfada yazmıyor, teyit et")
    if item.get("resmi") is not True:
        lines.append("- DİKKAT: resmî sayfadan doğrulanmadı")
    lines += ["", "## Şartlar"] + [f"- [ ] {r.get('metin') or r.get('alan')} ({r.get('tur')})" for r in item.get("sartlar_liste") or []]
    if item.get("sartlar"):
        lines += ["", item["sartlar"]]
    lines += ["", "## Belgeler (sayfadaki listeyle karşılaştır)", "- [ ] Akademik CV", "- [ ] Niyet mektubu (kendi sözlerinle)", "- [ ] Transkript ve diploma (gerekiyorsa tercümeli)",
              "- [ ] Dil belgesi", "- [ ] Referans mektupları (hocaların kendisi yazar ve gönderir)", "- [ ] Pasaport", "",
              "## Göndermeden önce", "- [ ] Kurumun yapay zekâ kullanım kuralını oku", "- [ ] Beyan ve onay kutularını kendin doldur", "- [ ] Aynı programa daha önce başvurmadığını kontrol et"]
    return "\n".join(lines) + "\n"
