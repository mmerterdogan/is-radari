"""Contacts: synthetic people only."""
from datetime import date

from radar import defter, oto, temas
from radar.models import Job

DAY = date(2026, 12, 28)
CSV = '''Notes:
"When exporting your connection data, you may notice..."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Ada,Örnek,https://www.linkedin.com/in/ada-ornek,ada@secret.example,Acme Makina,Design Engineer,01 Jan 2025
,,,,,,
Can,Deneme,https://www.linkedin.com/in/can,,Anadolu Sigorta,Analyst,02 Jan 2025
'''


def ad(n, company, url="https://x.com/1"):
    return Job(source="linkedin", native_id=str(n), title="Design Engineer", company=company, location="", url=url)


def person(company, **kw):
    return {"ad": f"P {company}", "sirket": company, "rol": "Mühendis", "derece": "2", "dogrulandi": True, "linkedin": "https://www.linkedin.com/in/x", **kw}


def names(people, ads=(), apps=(), day=DAY, limit=5):
    return [s["ad"] for s in temas.suggest(people, list(ads), list(apps), day, limit)]


def test_linkedin_export_is_read_without_the_mail_addresses():
    book = {"kisiler": {}}
    assert temas.import_connections(book, CSV) == 2 and "secret" not in str(book)
    p = book["kisiler"]["ada-ornek"]
    assert p["sirket"] == "Acme Makina" and p["derece"] == "1"
    everyone = temas.people(book, {})
    assert temas.works_at(everyone["ada-ornek"], "Acme") and names(everyone, [(ad(1, "Acme"), "A")]) == []     # already connected


def test_importing_again_keeps_the_history_and_own_note():
    book = {"kisiler": {"ada-ornek": {"bag": "Staj mentorun", "gecmis": [{"tarih": "2026-12-01", "tur": "ilk"}]}}}
    temas.import_connections(book, CSV)
    assert book["kisiler"]["ada-ornek"]["bag"] == "Staj mentorun" and book["kisiler"]["ada-ornek"]["gecmis"]


def test_unrelated_companies_with_the_same_first_word_do_not_match():
    assert not temas.works_at(person("Anadolu Sigorta"), "Anadolu Isuzu")
    assert temas.works_at(person("Bosch"), "Bosch Türkiye") and temas.works_at(person("LEGO"), "the LEGO Group")


def test_class_a_first_one_stranger_per_company_never_someone_known():
    people = {"r": person("Beta", rol="İşe alım", ad="Recruiter"), "e": person("Beta", ad="Engineer"), "k": person("Beta", bag="Staj mentorun", ad="Known"),
              "a": person("Alfa", ad="Alfa eng"), "h": person("Uni", bag="Hocan", ad="Prof"), "n": person("Gama", ad="No profile", linkedin="")}
    assert names(people, [(ad(1, "Beta"), "B"), (ad(2, "Alfa"), "A"), (ad(3, "Gama"), "A")]) == ["Alfa eng", "Recruiter"]


def test_weekly_limit_and_gap_between_two_people_of_one_company():
    sent = {"gecmis": [{"tarih": "2026-12-25", "tur": "ilk"}]}
    people = {"1": person("Alfa", **sent), "2": person("Alfa", ad="Second"), "3": person("Beta")}
    ads = [(ad(1, "Alfa"), "A"), (ad(2, "Beta"), "A")]
    assert names(people, ads) == ["P Beta"]
    assert names(people, ads, limit=1) == []


def test_a_person_is_suggested_once_and_no_text_is_ever_offered():
    assert temas.step(person("Alfa", gecmis=[{"tarih": "2025-01-01", "tur": "ilk"}])) is None
    s = temas.suggest({"a": person("Alfa", taslak={"ilk": "Merhaba"})}, [(ad(1, "Alfa"), "A")], [], DAY)[0]
    assert "taslak" not in s and "Merhaba" not in str(s) and list(temas.STEPS) == ["ilk"]


def test_telegram_presses_are_counted_once_and_unknown_codes_ignored():
    book = {"kisiler": {}}
    everyone = {"a": person("Alfa")}
    pressed = {temas.code("a", "ilk"): {"zaman": "2026-12-28T10:00"}, "ffff": {"zaman": "2026-12-28T10:00"}, temas.code("b", "ilk"): "x"}
    assert temas.take(book, everyone, pressed) == 1 and temas.take(book, everyone, pressed) == 0
    assert book["kisiler"]["a"]["gecmis"] == [{"tarih": "2026-12-28", "tur": "ilk"}]


def test_browser_backup_states():
    everyone = {"ada": person("Alfa")}
    book = {"kisiler": {}}
    n = temas.import_backup(book, everyone, {"kisi:ada": {"stage": "gizli", "updated": "2026-12-01T10:00"}, "kisi:zz": {"stage": "istek"}, "linkedin:1": {"stage": "basvuruldu"}})
    assert n == 1 and temas.step({**everyone["ada"], **book["kisiler"]["ada"]}) is None


def test_open_company_site_application_is_a_reason_but_a_rejected_one_is_not():
    e = {"tarih": "2026-12-12", "tur": "basvuru", "sirket": "Alfa", "pozisyon": "Design Engineer", "kanal": "şirket sitesi", "kaynak": "m1"}
    people = {"a": person("Alfa")}
    assert names(people, apps=defter.build([e])[0]) == ["P Alfa"]
    assert names(people, apps=defter.build([e, {**e, "tur": "ret", "kaynak": "m2", "tarih": "2026-12-20"}])[0]) == []


def test_a_contact_problem_does_not_stop_the_approval_list(monkeypatch):
    monkeypatch.setattr(temas, "enabled", lambda: True)
    monkeypatch.setattr(temas, "current", lambda: 1 / 0)
    assert oto.contact_list() == []


def test_no_contact_is_suggested_while_the_user_has_it_off(monkeypatch):
    monkeypatch.setattr(temas, "enabled", lambda: False)
    monkeypatch.setattr(temas, "current", lambda: ([{"ad": "Ada"}], []))
    assert oto.contact_list() == []
