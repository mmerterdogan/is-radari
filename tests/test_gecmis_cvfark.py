from datetime import date

from radar import cvfark, gecmis
from radar.defter import build
from test_oto import job

TEXT = "Mechanical design engineer. You must have CFD experience of at least 3 years. " * 4
EVENTS = [{"tarih": "2026-08-01", "tur": "basvuru", "sirket": "Acme", "pozisyon": "Design Engineer", "kanal": "LinkedIn", "ilan": "linkedin:1"},
          {"tarih": "2026-08-02", "tur": "basvuru", "sirket": "Beta", "pozisyon": "Test Engineer"},
          {"tarih": "2026-09-01", "tur": "ret", "sirket": "Acme", "pozisyon": "Design Engineer"}]


def test_ads_are_matched_by_number_then_by_title_and_never_guessed():
    apps, _ = build(EVENTS)
    stored = {}
    ads = [job(1, company="Acme", title="Design Engineer", description=TEXT),
           job(9, company="Beta", title="Test Engineer", description=TEXT),
           job(8, company="Gamma", title="Test Engineer", description=TEXT)]
    assert gecmis.keep(apps, ads, "deneme", stored) == 2
    assert [(v["eslesme"], v["guven"]) for v in stored.values()] == [("numara", "yüksek"), ("baslik", "orta")]
    assert gecmis.keep(apps, ads, "deneme", stored) == 0          # a second look adds nothing


def test_short_texts_are_not_kept():
    stored = {}
    assert gecmis.keep(build(EVENTS)[0], [job(1, company="Acme", title="Design Engineer", description="kisa")], "x", stored) == 0


def test_experience_buckets_and_nature():
    assert gecmis.bucket({"min": 3, "max": 5}, "") == "3-5 yıl"
    assert gecmis.bucket({"min": 7}, "") == "5+ yıl"
    assert gecmis.bucket({"min": 0, "max": 2}, "") == "0-2 yıl"
    assert gecmis.bucket({}, "yeni mezun adaylar") == "Yeni mezun"
    assert gecmis.bucket({}, "no experience required") == "Deneyim istemiyor"
    assert gecmis.bucket({}, "a mechanical role") == "Belirtilmemiş"
    assert gecmis.nature("experience with cad is a plus. minimum 3 years of experience") == "Zorunlu"
    assert gecmis.nature("experience is a plus") == "Tercih"
    assert gecmis.nature("internship experience counts") == "Staj sayılıyor"
    assert gecmis.nature("we design pumps") == "Belirtilmemiş"


def test_report_counts_unknown_ads_as_unknown():
    stored = {}
    apps, _ = build(EVENTS)
    gecmis.keep(apps, [job(1, company="Acme", title="Design Engineer", description=TEXT)], "x", stored)
    data = gecmis.analyse(EVENTS, stored, date(2026, 12, 27), frozenset({"solidworks"}))
    assert [bool(r["ilan"]) for r in data["satirlar"]] == [True, False]
    text = gecmis.report(data)
    assert "Benzersiz başvuru: 2" in text and "ilan yok" in text and "Sonuçlanmamış: 1" in text


CONTENT = {"ad": "Test Kisi", "en": {
    "bolum": {"deneyim": "EXPERIENCE"},
    "egitim": [{"baslik": "Some University", "tarih": "2021 - 2026", "alt": "BSc in Mechanical Engineering"}],
    "deneyim": [{"baslik": "Acme Intern", "tarih": "2025", "madde": "Ran root cause analysis on a line."}],
    "projeler": [{"baslik": "Rocket project", "madde": "Static analysis in ANSYS of a bracket."},
                 {"baslik": "Side project", "madde": "Printed a part.", "opsiyonel": 1}],
    "uyelikler": [], "sertifikalar": ["CSWA certificate"], "ilgi": {"etiket": "Interests: ", "metin": "Hiking", "opsiyonel": 2},
    "uzmanlik": {"etiket": "Expertise: ", "maddeler": [{"metin": "finite element analysis"}]},
    "yazilim": {"etiket": "Software: ", "metin": "SolidWorks, ANSYS"}, "dil": {"etiket": "Languages: ", "metin": "English (B2)"}}}
FULL = "\n".join(["Some University\t2021 - 2026", "BSc in Mechanical Engineering", "Acme Intern\t2025",
                  "Ran root cause analysis on a line.", "Rocket project", "Static analysis in ANSYS of a bracket.",
                  "Side project", "Printed a part.", "CSWA certificate", "Expertise: Finite element analysis",
                  "Software: SolidWorks, ANSYS", "Languages: English (B2)", "Interests: Hiking"])


def test_a_complete_cv_has_nothing_to_report():
    assert cvfark.diff(FULL, CONTENT, "en") == {"cikan": [], "degisen": [], "eklenen": []}


def test_removed_changed_and_invented_lines_are_found():
    text = FULL.replace("Side project\nPrinted a part.\n", "").replace("2025", "2024") \
        + "\nManaged a team of twelve engineers for three years"
    d = cvfark.diff(text, CONTENT, "en", drop=1)
    assert ("projeler: Side project", "tek sayfaya sığsın diye (opsiyonel 1)") in d["cikan"]
    assert any(item == "deneyim: Acme Intern" for item, _ in d["degisen"])
    assert d["eklenen"] == ["Managed a team of twelve engineers for three years"]


def test_losing_the_evidence_an_ad_demands_is_reported():
    ad = job(1, title="Engineer", description="Requirements: ANSYS is required.")
    assert cvfark.lost_evidence(FULL, CONTENT, "en", ad) == []
    stripped = FULL.replace("ANSYS", "a solver")
    assert any("ANSYS" in s for s in cvfark.lost_evidence(stripped, CONTENT, "en", ad))
