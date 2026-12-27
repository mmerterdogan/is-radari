"""Project sheet: which projects are chosen and that the text claims only what is allowed."""
import json
import re
from pathlib import Path

from radar import match, portfoy
from radar.models import Job

DATA = portfoy.load()


def ad(title, text):
    return match.analyze(Job(source="linkedin", native_id="1", title=title, company="Örnek", location="Istanbul", url="https://x/1", description=text * 3))


def ids(job):
    return [p["id"] for p in portfoy.choose(DATA["projeler"], job)]


def test_projects_follow_the_ad():
    design = ids(ad("Mechanical Design Engineer", "Design parts in SolidWorks, 3D printing prototypes, static FEA in ANSYS, technical drawings. "))
    cae = ids(ad("CAE Engineer", "Finite element analysis in ANSYS, static analysis, structural simulation of vessels and reports. "))
    quality = ids(ad("Quality Engineer", "Quality control in production, root cause analysis, statistics, manufacturing process improvement. "))
    assert design[0] == "iha" and "kap" in cae and "ml" in quality
    assert all(2 <= len(x) <= 3 for x in (design, cae, quality))


def test_text_is_complete_and_safe():
    text = json.dumps(DATA["projeler"], ensure_ascii=False)
    assert "beko" not in text.lower() and "mercedes" not in text.lower()          # names only in the closing line
    assert ";" not in text and "MPa" not in text and not re.search(r"AutoCAD|Fusion|CATIA|\bNX\b|@", text)
    for p in DATA["projeler"]:
        assert all(p[lang][f].strip() for lang in ("tr", "en") for f in ("baslik", "tarih", *portfoy.FIELDS))


def test_page_is_escaped_and_works_without_figures(tmp_path):
    page = portfoy.html(DATA["projeler"][:2], DATA["basliklar"], "en", "A <b>", "Engineer", ["a & b"], tmp_path)
    assert "A &lt;b&gt;" in page and "a &amp; b" in page and "<img" not in page and "NDA" in page


def test_every_number_is_in_the_cv():
    cv = (Path(__file__).resolve().parents[1] / "cv" / "cv.md").read_text(encoding="utf-8")
    for p in DATA["projeler"]:
        for n in re.findall(r"\d+(?:\.\d+)?%", p["en"]["sonuc"]):
            assert n in cv, (p["id"], n)
