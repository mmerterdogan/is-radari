"""Regressions for the findings of the independent audit (2026-12-27)."""
from datetime import date
from types import SimpleNamespace

import pytest

from radar import islem, mulakat, oto, sirket_linki
from test_oto import job


def test_no_run_may_write_the_approvals_or_the_state():
    lists = [oto.ALLOWED, oto.MAIL_ONLY, mulakat.WEB]
    assert not any(r == "Read" or r.startswith(("Edit", "Write")) for tools in lists for r in tools)
    assert oto.writes(oto.MAIL_ONLY, "cv/ozel/oto/d/mail.json")[-1] == "Edit(cv/ozel/oto/d/mail.json)"


@pytest.mark.parametrize("answer", ["gönderildi", "hata", "dolduruldu", "submitted", ""])
def test_an_unknown_answer_of_a_submission_run_counts_as_maybe_sent(answer):
    rows = [{"id": "a", "durum": answer}]
    assert islem.outcome(rows, "a")["durum"] == "belirsiz"
    assert islem.outcome([{"id": "a", "durum": "sende"}], "a")["durum"] == "sende"


def test_what_the_ledger_already_has_is_not_sent_again(monkeypatch):
    events = [{"tarih": "2026-12-01", "tur": "basvuru", "sirket": "Acme", "pozisyon": "Design Engineer"}]
    monkeypatch.setattr(oto.defter, "load", lambda: events)
    ads = [job(1, company="Acme", title="Design Engineer"), job(2, company="Beta", title="Test Engineer"),
           job(3, company="Beta", title="Test Engineer")]
    assert [j.native_id for j in oto.not_applied(ads, date(2026, 12, 27))] == ["2"]


def test_a_cv_from_an_earlier_export_is_never_used(monkeypatch, tmp_path):
    (tmp_path / "CV.pdf").write_bytes(b"old")
    monkeypatch.setattr(oto.cvgen, "load_private", lambda: {"dosya_adi": "CV", "cikti_klasoru": str(tmp_path)})
    for result in ({"pdf": None, "pages": 0}, {"pdf": tmp_path / "CV.pdf", "pages": 2}):
        monkeypatch.setattr(oto.cvgen, "build", lambda targets, content: [{**result, "job": job(1), "dir": tmp_path}])
        assert oto.prepare_cvs([job(1)], "d") == {}


@pytest.mark.parametrize("company, url", [
    ("Alstom", "https://jooble.org/desc/1"), ("Bosch", "https://bosch-careers.example.xyz/job/1"),
    ("ABB", "https://rabbit.com/job/1"), ("TEI", "https://steiner.example/job/1"),
    ("Ford", "https://supplier.com/ford-parts-job"), ("Bosch", "https://acme.wd3.myworkdayjobs.com/x/job/y/z_1"),
    ("Bosch", "https://jobs.smartrecruiters.com/Acme/744-bosch-engineer")])
def test_aggregators_and_look_alikes_cannot_stand_in(company, url):
    assert not sirket_linki.employers_address(company, url, ["Engineer"])


@pytest.mark.parametrize("company, url, title", [
    ("Alstom", "https://jobsearch.alstom.com/job/x/1/", "Engineer"),
    ("Avery Dennison", "https://jobs.smartrecruiters.com/AveryDennison/744-x", "Engineer"),
    ("Fresenius Medical Care", "https://freseniusmedicalcare.wd3.myworkdayjobs.com/fme/job/a/b_1", "Engineer"),
    ("TEI - TUSAŞ Motor Sanayii", "https://kariyer.tei.com.tr/ilan/1", "Engineer"),
    ("AVL", "https://career5.successfactors.eu/career?job=1", "Engineer | AVL"),
    ("GE Aerospace", "https://geaerospace.wd5.myworkdayjobs.com/x/job/y/z_1", "Engineer")])
def test_the_employers_own_addresses_are_accepted(company, url, title):
    assert sirket_linki.employers_address(company, url, [title])


def test_a_redirect_to_linkedin_is_refused():
    page = SimpleNamespace(url="https://www.linkedin.com/jobs/view/9", text="<title>Design Engineer</title>")
    ad = job(1, company="Acme", title="Design Engineer")
    assert sirket_linki.check(ad, "https://jobs.acme.com/1", SimpleNamespace(get=lambda u: page))
