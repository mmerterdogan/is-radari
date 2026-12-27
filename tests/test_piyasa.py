"""Schema check for site/sinyaller.json (written by the weekly cloud routine) and site/maaslar.json (kept by hand).

A broken or unsourced entry must fail before it reaches the live site. Runs without pytest too:
    python3 tests/test_piyasa.py
"""
import json
import re
from datetime import date
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
KINDS = {"yatırım", "yeni tesis", "Ar-Ge merkezi", "fon", "sözleşme", "graduate programı", "genel başvuru", "ekip büyümesi"}
GROUPS = {"Kariyer değeri yüksek", "Teknik gelişim", "Yurt dışı", "Yeni mezuna açık", "Hızlı işe alım", "Büyüyen küçük şirket"}
TRUST = {"yüksek", "orta", "düşük"}
WEB = re.compile(r"^https://[^\s\"<>]+$")
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.\w+|\+?\d[\d ()-]{9,}\d")
MESSAGE = re.compile(r"mesaj|e-?posta|\bmail|referans iste|yazabilirsin|\bona yaz", re.I)


def load(name):
    return json.loads((SITE / name).read_text(encoding="utf-8"))


def check_signal(s, today):
    assert set(s) == {"id", "sirket", "match", "yer", "tur", "ozet", "tarih", "kaynak", "link", "roller", "neden", "guven", "gruplar", "kariyer", "eklendi"}, s.get("id")
    assert re.fullmatch(r"[a-z0-9-]+", s["id"]) and s["sirket"].strip() and s["kaynak"].strip()
    assert s["tur"] in KINDS and s["guven"] in TRUST and set(s["gruplar"]) <= GROUPS
    assert WEB.match(s["link"]) and "linkedin.com" not in s["link"] and (not s["kariyer"] or WEB.match(s["kariyer"]))
    assert date.fromisoformat(s["tarih"]) <= date.fromisoformat(s["eklendi"]) <= today, "news from the future"
    assert 0 < len(s["ozet"]) <= 220 and 0 < len(s["neden"]) <= 200 and isinstance(s["roller"], list) and len(s["roller"]) <= 3
    assert s["match"].strip() and not re.search(s["match"], ""), "match would catch every company"
    text = " ".join([s["ozet"], s["neden"], *s["roller"]])
    assert not PRIVATE.search(text) and not MESSAGE.search(text) and ";" not in text


def test_signals():
    d = load("sinyaller.json")
    assert set(d) == {"updated", "sinyaller"} and date.fromisoformat(d["updated"])
    ids = [s["id"] for s in d["sinyaller"]]
    assert len(ids) == len(set(ids)) and len({s["link"] for s in d["sinyaller"]}) == len(ids), "duplicate signal"
    for s in d["sinyaller"]:
        check_signal(s, date.today())
    for day in {s["eklendi"] for s in d["sinyaller"]}:
        assert sum(s["eklendi"] == day for s in d["sinyaller"]) <= 5, "at most five a week"


def test_signal_check_refuses_what_it_should():
    good = {"id": "acme-hat", "sirket": "Acme", "match": "acme", "yer": "Bursa", "tur": "yeni tesis", "ozet": "Yeni hat kuruyor.", "tarih": "2026-12-01",
            "kaynak": "Örnek Gazete", "link": "https://example.com/a", "roller": ["Üretim mühendisi"], "neden": "Üretim stajına yakın.", "guven": "orta",
            "gruplar": ["Teknik gelişim"], "kariyer": "", "eklendi": "2026-12-20"}
    day = date(2026, 12, 27)
    check_signal(good, day)
    for bad in ({"link": "javascript:alert(1)"}, {"tarih": "2027-02-01"}, {"tur": "dedikodu"}, {"match": ".*"}, {"neden": "İK müdürüne mesaj at."},
                {"ozet": "Bilgi: a@b.com"}, {"guven": "kesin"}):
        try:
            check_signal({**good, **bad}, day)
        except AssertionError:
            continue
        raise RuntimeError(f"accepted: {bad}")


def test_salaries_have_a_source_and_a_period():
    d = load("maaslar.json")
    assert date.fromisoformat(d["guncel"])
    for r in d["satirlar"]:
        assert all(r[k].strip() for k in ("ulke", "rol", "tutar", "tur", "donem", "kaynak")) and WEB.match(r["link"]), r
        assert r["tip"] in {"piyasa", "öneri", "vize"}


if __name__ == "__main__":
    test_signals()
    test_signal_check_refuses_what_it_should()
    test_salaries_have_a_source_and_a_period()
    print("ok")
