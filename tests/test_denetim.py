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


def test_submission_runs_cannot_reach_linkedin_mail_or_the_users_browser(tmp_path, monkeypatch):
    import json
    from radar import oto, tarayici
    monkeypatch.setattr(tarayici, "command", lambda: "playwright-mcp")
    mcp = json.loads(tarayici.write_config(tmp_path).read_text(encoding="utf-8"))["mcpServers"]
    browser = json.loads((tmp_path / "tarayici.json").read_text(encoding="utf-8"))["browser"]
    rules = browser["launchOptions"]["args"][0]
    assert list(mcp) == ["tarayici"] and "MAP linkedin.com ~NOTFOUND" in rules and "MAP *.linkedin.com ~NOTFOUND" in rules
    assert "mcp__playwright" in oto.BLOCKED and "mcp__playwright" not in oto.ALLOWED
    assert "mcp__claude_ai_Gmail" in oto.BROWSER_BLOCKED and not any("Gmail" in t for t in oto.ALLOWED)
    assert "Read(cv/ozel/bot.env)" in oto.BROWSER_BLOCKED
    assert not set(oto.MAIL_ONLY) & set(oto.BLOCKED)          # the mail-reading run must still read


def test_approval_is_checked_again_right_before_the_browser(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from radar import oto
    ran = []
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(oto, "run_pass", lambda *a: ran.append(a) or 0)
    job = SimpleNamespace(id="x:1", url="https://boards.greenhouse.io/x/jobs/1", company="X", easy_apply=False, source="greenhouse")
    oto.submit([job], "2026-12-28", {}, check=lambda j: "onay geri alınmış")
    monkeypatch.setattr(oto.uzak, "read", lambda name: None)      # /dur cannot be seen
    oto.submit([job], "2026-12-28", {})
    assert ran == []
