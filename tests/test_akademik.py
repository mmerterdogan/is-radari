"""Schema check for site/akademik.json (development and academic tab).

The weekly cloud routine edits the file, so a broken record must fail CI
before it reaches the live site.
"""
import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "site" / "akademik.json"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CATS = {"Burs ve program", "Araştırma ve bursiyer", "Eğitim ve sertifika", "Etkinlik ve yarışma", "Yayın ve bildiri"}
GROUPS = {"Genel burs ve programlar", "Modelleme, simülasyon ve yapay zekâ", "Hesaplamalı mekanik, tasarım ve optimizasyon",
          "Havacılık, uzay ve motor", "Robotik, mekatronik ve kontrol", "Üretim, malzeme, enerji ve akışkan"}


def test_records():
    d = json.loads(PATH.read_text(encoding="utf-8"))
    assert DATE.fullmatch(d["updated"])
    ids = set()
    for x in d["items"]:
        assert x["id"] and x["id"] not in ids, x["id"]
        ids.add(x["id"])
        assert x["baslik"].strip() and x["link"].startswith("https://"), x["id"]
        assert x["kategori"] in CATS, (x["baslik"], x["kategori"])
        assert x["alan_grubu"] in GROUPS, (x["baslik"], x["alan_grubu"])
        assert x["son_basvuru"] == "" or DATE.fullmatch(x["son_basvuru"]), x["baslik"]
