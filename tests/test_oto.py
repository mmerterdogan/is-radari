from datetime import datetime, timezone
from types import SimpleNamespace

from radar import oto
from radar.models import Job

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def job(n, **kw):
    base = dict(source="linkedin", native_id=str(n), title=f"Engineer {n}", company=f"Co {n}", location="",
                url=f"https://x/{n}", category="uygun", first_seen="2026-12-20")
    return Job(**{**base, **kw})


def ids(jobs, applied=(), state=None, dry=False, limit=10):
    return [j.native_id for j in oto.select(jobs, set(applied), state or {}, dry, limit, NOW)]


def test_filters_out_ads_that_must_not_be_tried():
    jobs = [job(1), job(2, permit="gerekli"), job(3, closed=True), job(4, extra={"apply": "easy"}),
            job(5, category="dusuk"), job(6, first_seen="2026-10-01"), job(7)]
    assert ids(jobs, applied={"linkedin:7"}) == ["1"]


def test_repost_of_applied_ad_and_company_limit():
    jobs = [job(1, company="A", title="T"), job(2, company="A", title="T"),
            job(3, company="B"), job(4, company="B"), job(5, company="B")]
    assert ids(jobs, applied={"linkedin:1"}) == ["3", "4"]


def test_order_target_then_category_then_newest():
    jobs = [job(1, category="stretch"), job(2, category="dogrudan", first_seen="2026-12-01"),
            job(3, category="dogrudan"), job(4, category="stretch", target="Bosch")]
    assert ids(jobs) == ["4", "3", "2", "1"]


def test_filled_ads_wait_for_send_mode_and_errors_retry_once():
    state = {"ilanlar": {"linkedin:1": {"durum": "dolduruldu"}, "linkedin:2": {"durum": "hata", "deneme": 1},
                         "linkedin:3": {"durum": "hata", "deneme": 2}, "linkedin:4": {"durum": "sende"}}}
    jobs = [job(n) for n in (1, 2, 3, 4)]
    assert ids(jobs, state=state, dry=True) == ["2"]
    assert ids(jobs, state=state, dry=False) == ["1", "2"]


def test_unknown_ids_in_the_result_file_are_ignored():
    kept = oto.record({}, [{"id": "a", "durum": "dolduruldu"}, {"id": "zz", "durum": "gonderildi"}], {"a"}, "d1", True)
    assert [r["id"] for r in kept] == ["a"]


def test_only_approved_ads_with_an_unchanged_cv_can_be_submitted():
    jobs = [job(1), job(2), job(3), job(4, closed=True), job(5), job(6)]
    items = {f"linkedin:{n}": {"cv": "v1"} for n in (1, 3, 4, 5, 6)}
    state = {"ilanlar": {"linkedin:5": {"durum": "teyitsiz"}}}
    ok = oto.approved_jobs(jobs, items, {"linkedin:6"}, state, lambda j: "v2" if j.native_id == "3" else "v1")
    assert [j.native_id for j in ok] == ["1"]
    assert oto.approved_jobs(jobs, {}, set(), {}, lambda j: "v1") == []


def fake_run(monkeypatch, tmp_path, approved, mod):
    """run_auto with every outside effect replaced; returns the modes of the Claude runs that would start."""
    calls = []
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    oto.save_approvals(approved)
    monkeypatch.setattr(oto, "all_jobs", lambda: [job(1), job(2)])
    monkeypatch.setattr(oto, "applied_ids", set)
    monkeypatch.setattr(oto, "still_open", lambda jobs, limit: jobs)
    monkeypatch.setattr(oto, "drop_closed", lambda rows, limit: rows)
    monkeypatch.setattr(oto.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(oto.notify, "send", lambda *a, **k: None)
    monkeypatch.setattr(oto.cvgen, "load_private", dict)
    monkeypatch.setattr(oto.cvgen, "cv_version", lambda c, j: "v1")
    monkeypatch.setattr("radar.__main__.load_env", lambda p: None)
    monkeypatch.setattr(oto, "run_pass", lambda dry, jobs, n, day, st: calls.append((dry, [j.native_id for j in jobs])) or 0)
    oto.run_auto(SimpleNamespace(mod=mod, sayi=10))
    return calls


def test_without_approval_no_run_may_submit(monkeypatch, tmp_path):
    assert fake_run(monkeypatch, tmp_path, {}, "gonder") == []
    assert all(dry for dry, _ in fake_run(monkeypatch, tmp_path, {}, None))


def test_approved_ad_is_the_only_one_submitted(monkeypatch, tmp_path):
    calls = fake_run(monkeypatch, tmp_path, {"linkedin:1": {"cv": "v1"}}, None)
    assert calls[0] == (False, ["1"]) and all(dry for dry, _ in calls[1:])


def test_fill_only_prompt_forbids_sending():
    p = oto.build_prompt([job(1)], {"linkedin:1": "a.pdf"}, "2026-12-25", True, 10)
    assert "HİÇBİR BAŞVURUYU GÖNDERME" in p and "a.pdf" in p
    assert "GÖNDER modu" in oto.build_prompt([job(1)], {"linkedin:1": "a.pdf"}, "2026-12-25", False, 10)


def test_missing_answer_is_retried_only_after_answers_change():
    state = {"ilanlar": {"linkedin:1": {"durum": "eksik", "cevap": 100.0}}}
    assert oto.select([job(1)], set(), state, False, 5, NOW, 100.0) == []
    assert len(oto.select([job(1)], set(), state, False, 5, NOW, 200.0)) == 1


def test_hand_list_skips_closed_ads(monkeypatch):
    def enrich(job, fetcher):
        job.closed = job.native_id == "1"
    monkeypatch.setattr(oto.linkedin, "enrich", enrich)
    rows = [(oto.Job(source="linkedin", native_id=n, title="t", company="c", location="l", url="u"), "Kolay Başvuru") for n in ("1", "2", "3")]
    assert [j.native_id for j, _ in oto.drop_closed(rows, 1)] == ["2"]
