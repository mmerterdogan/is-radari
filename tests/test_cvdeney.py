"""Blind CV comparison (radar/cvdeney.py): nothing personal leaves, the design is balanced."""
import collections
import json

from radar import cvdeney

CONTENT = {"ad": "Ayşe Örnek", "en": {
    "bolum": {k: k.upper() for k in cvdeney.ORDER}, "unvan": {"tasarim": "Mechanical Engineer"},
    "iletisim": ["ayse@example.com", "0500 000 00 00"],
    "hakkimda": {"tasarim": "I design parts. I am also an MSc student."},
    "egitim": [{"baslik": "Istanbul University-Cerrahpaşa", "tarih": "2026 - Present", "alt": "MSc"},
               {"baslik": "Istanbul University-Cerrahpaşa", "tarih": "2021 - Jul 2026", "alt": "BSc"}],
    "deneyim": [{"baslik": "Acme Intern", "tarih": "2025", "madde": "Short.", "uzun": "Much longer."}],
    "projeler": [{"baslik": "Gear box", "madde": "Designed by Ayşe."}, {"baslik": "Extra", "madde": "x", "opsiyonel": 1}],
    "yazilim": {"etiket": "Software:", "metin": "SolidWorks"}, "dil": {"etiket": "Languages:", "metin": "English B2"},
    "uzmanlik": {"etiket": "Areas:", "maddeler": [{"metin": "FEA"}]}, "sertifikalar": ["Cert"], "uyelikler": [],
    "referanslar": [{"ad": "Prof. Secret", "detay": "secret@example.com"}]}}


def test_no_name_contact_or_reference_in_the_text():
    for name in cvdeney.CANDIDATES:
        text = cvdeney.render(CONTENT, "en", name)
        assert not any(x in text for x in ("Ayşe", "example.com", "0500", "Secret"))


def test_candidates_differ_in_order_and_amount_only():
    now = cvdeney.render(CONTENT, "en", "simdiki")
    assert now.index("DENEYIM") < now.index("PROJELER")
    first = cvdeney.render(CONTENT, "en", "proje_onde")
    assert first.index("PROJELER") < first.index("DENEYIM")
    two = cvdeney.render(CONTENT, "en", "iki_sayfa")
    assert "Much longer." in two and "Extra" in two and "Extra" not in now and "Short." in now


def test_a_hidden_detail_is_really_gone():
    assert "Cerrahpaşa" not in cvdeney.render(CONTENT, "en", "simdiki", "universite_gizli")
    assert "2026" not in cvdeney.render(CONTENT, "en", "simdiki", "tarih_gizli")
    assert "MSc" not in cvdeney.render(CONTENT, "en", "simdiki", "yl_gizli")


def test_the_design_is_balanced_and_runs_resume(monkeypatch, tmp_path):
    trials = cvdeney.trials()
    assert collections.Counter(t["tur"] for t in trials) == {"cift": 54, "tek": 36}
    monkeypatch.setattr(cvdeney, "OUT", tmp_path)
    calls = []

    def judge(text):
        calls.append(text)
        return json.dumps({"secim": "A", "puan": 6, "cagir": True}) if len(calls) != 3 else "no json here"

    assert cvdeney.run(CONTENT, judge, workers=1) == 1
    assert cvdeney.run(CONTENT, judge, workers=1) == 0 and len(calls) == 91
    assert "Soldakini seçme oranı: %100" in cvdeney.report(cvdeney.results())


def test_the_form_escapes_the_text_and_sends_nothing():
    content = {**CONTENT, "tr": {**CONTENT["en"], "hakkimda": {"tasarim": "<script>x()</script>"}}}
    page = cvdeney.form(content)
    assert "<script>x()" not in page and "fetch(" not in page and "Ayşe" not in page
