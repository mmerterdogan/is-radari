import copy
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from radar import oto, politika
from radar.sources import SOURCES
from test_oto import job

NOW = datetime(2026, 12, 28, 10, 0)
LI = "https://www.linkedin.com/jobs/view/{}"


def test_table_is_valid_and_covers_every_source():
    for name, p in politika.table().items():
        assert p.get("tarih") and set(p["islem"].values()) <= politika.STATUSES, name
    assert [s for s in SOURCES if not politika.allowed(s, "ilan_okuma")] == []


@pytest.mark.parametrize("action", ["kolay_basvuru", "mesaj", "baglanti_istegi", "begeni_yorum", "paylasim", "profil_ziyareti"])
def test_linkedin_actions_stay_manual_even_with_approval(action):
    assert not politika.allowed("linkedin", action, approved=True)


def test_linkedin_is_never_opened_with_the_account():
    assert politika.status("linkedin", "basvuru") == "MANUAL_ONLY"
    assert not politika.can_apply(LI.format(1), approved=True)


@pytest.fixture
def paced_linkedin(monkeypatch):
    """The limit and pause code still has to work if the permission is ever given again."""
    table = copy.deepcopy(politika.table())
    table["linkedin"]["islem"]["basvuru"] = "REQUIRES_APPROVAL"
    monkeypatch.setattr(politika, "table", lambda: table)


def test_applying_needs_approval_and_unknown_platforms_are_refused():
    assert not politika.can_apply("https://jobs.example.com/1") and politika.can_apply("https://jobs.example.com/1", approved=True)
    assert not politika.can_apply("https://www.kariyer.net/is-ilani/1", approved=True)
    assert politika.platform("https://tr.linkedin.com/jobs/view/1") == "linkedin"
    assert politika.platform("https://notlinkedin.com/x") == politika.DEFAULT


def test_daily_limit_and_gap():
    state, now = {}, NOW
    for n in range(5):
        assert politika.wait_for("linkedin", state, now) == 0
        politika.take("linkedin", state, now)
        assert politika.wait_for("linkedin", state, now + timedelta(seconds=30)) == (90 if n < 4 else None)
        now += timedelta(seconds=120)
    assert politika.wait_for("linkedin", state, now) is None
    assert politika.wait_for("linkedin", state, NOW + timedelta(days=1)) == 0
    politika.stop("linkedin", state, NOW + timedelta(days=1))
    assert politika.wait_for("linkedin", state, NOW + timedelta(days=1)) is None


def submit(monkeypatch, tmp_path, jobs, status="gonderildi"):
    runs, sleeps = [], []
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(oto, "time", SimpleNamespace(sleep=sleeps.append))

    def run(dry, batch, n, day, state):
        runs.append([j.native_id for j in batch])
        for j in batch:
            state.setdefault("ilanlar", {})[j.id] = {"durum": status, "tarih": day}
        return 0

    monkeypatch.setattr(oto, "run_pass", run)
    oto.submit(jobs, "2026-12-28", {})
    return runs, sleeps


def test_linkedin_ads_run_one_by_one_with_a_pause_and_the_sixth_waits(monkeypatch, tmp_path, paced_linkedin):
    jobs = [job(n, url=LI.format(n)) for n in range(1, 8)] + [job(8), job(9)]
    runs, sleeps = submit(monkeypatch, tmp_path, jobs)
    assert runs == [["8"], ["9"], ["1"], ["2"], ["3"], ["4"], ["5"]]
    assert all(s > 110 for s in sleeps[1:])
    assert oto.read_json(tmp_path / "durum.json", {})["platform"]["linkedin"]["sayi"] == 5


def test_security_check_stops_linkedin_for_the_day(monkeypatch, tmp_path, paced_linkedin):
    runs, _ = submit(monkeypatch, tmp_path, [job(n, url=LI.format(n)) for n in (1, 2)], "dogrulama")
    assert runs == [["1"]]


def test_easy_apply_and_closed_platforms_are_never_submitted(monkeypatch, tmp_path):
    jobs = [job(1, url=LI.format(1), extra={"apply": "easy"}), job(2, url="https://www.kariyer.net/is-ilani/2")]
    assert submit(monkeypatch, tmp_path, jobs)[0] == []


def test_easy_apply_ad_cannot_be_approved(monkeypatch, tmp_path):
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto, "all_jobs", lambda: [job(1, extra={"apply": "easy"})])
    monkeypatch.setattr(oto, "applied_ids", set)
    monkeypatch.setattr(oto.cvgen, "load_private", dict)
    oto.run_approve(SimpleNamespace(ids=["linkedin:1"], iptal=False))
    assert oto.approvals() == {}
