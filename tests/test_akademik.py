"""Schema check for site/akademik.json (development and academic tab).

The cloud routine edits the file, so a broken record must fail CI before it reaches the live site.
"""
import json

from radar import akademik

GOOD = {"baslik": "Örnek Program", "kurum": "Örnek Üniversitesi", "link": "https://example.org/msc", "kategori": "Yüksek lisans programı",
        "alan_grubu": "Genel burs ve programlar", "hedef": "yl2027", "son_basvuru": "2027-02-01", "resmi": True,
        "finansman": {"durum": "tam", "metin": ""}, "sartlar_liste": [{"tur": "zorunlu", "alan": "ielts", "deger": 6.5}]}


def test_published_file():
    d = json.loads(akademik.PATH.read_text(encoding="utf-8"))
    assert akademik.DATE.fullmatch(d["updated"])
    ids = [x["id"] for x in d["items"]]
    assert all(ids) and len(ids) == len(set(ids))
    bad = {x.get("baslik"): akademik.problems(x) for x in d["items"] if akademik.problems(x)}
    assert not bad


def test_problems():
    assert akademik.problems(GOOD) == []
    for change in ({"link": "http://x"}, {"kategori": "Enerji"}, {"son_basvuru": "2027-02-30"}, {"son_basvuru": "Mart"},
                   {"finansman": {"durum": "belki"}}, {"sartlar_liste": [{"tur": "zorunlu", "alan": "boy"}]},
                   {"gerekce": "GNO 2,95 yetiyor"}, {"sartlar": "ALES 76 uygun"}, {"resmi": "evet"}):
        assert akademik.problems({**GOOD, **change}), change
    assert akademik.problems({**GOOD, "sartlar": "ALES en az 75"}) == []


def test_merge_deduplicates_and_keeps_official_data():
    items, rejected = akademik.merge([], [GOOD, {**GOOD, "link": "https://example.org/other"}], "2026-12-28")
    assert len(items) == 1 and not rejected
    first = items[0]["id"]
    items, _ = akademik.merge(items, [{**GOOD, "resmi": False, "son_basvuru": "2027-09-09"}], "2027-01-05")
    assert items[0]["son_basvuru"] == "2027-02-01"
    items, _ = akademik.merge(items, [{**GOOD, "son_basvuru": "2027-03-01", "sartlar": "a; b — c"}], "2027-01-05")
    assert (items[0]["id"], items[0]["eklendi"], items[0]["son_basvuru"]) == (first, "2026-12-28", "2027-03-01")
    assert items[0]["sartlar"] == "a, b - c"
    _, rejected = akademik.merge(items, [{**GOOD, "baslik": "Bozuk", "link": "ftp://x"}], "2027-01-05")
    assert rejected == [("Bozuk", ["link https değil"])]


def test_upcoming_lists_only_near_application_dates():
    from datetime import date
    items = [{**GOOD, "uygunluk": "Uygun", "son_basvuru": "2027-01-10"},
             {**GOOD, "uygunluk": "Uygun", "son_basvuru": "2027-05-01", "burs_son_basvuru": "2027-01-04", "baslik": "Burs tarihi"},
             {**GOOD, "uygunluk": "Stretch", "son_basvuru": "2027-01-05"},
             {**GOOD, "uygunluk": "Uygun", "son_basvuru": "2027-01-05", "kategori": "Etkinlik ve yarışma"},
             {**GOOD, "uygunluk": "Uygun", "son_basvuru": "2026-12-01"}]
    got = akademik.upcoming(items, date(2026, 12, 30))
    assert [(d, x["baslik"]) for d, x in got] == [("2027-01-04", "Burs tarihi"), ("2027-01-10", "Örnek Program")]
