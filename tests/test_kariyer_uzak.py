from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from radar import kariyer, oto, uzak
from radar.models import Job

NOW = datetime(2026, 12, 27, 10, 0)


def ad(n, family="cae", **kw):
    j = Job(source="linkedin", native_id=str(n), title=kw.pop("title", f"Engineer {n}"), company=f"Co {n}", location="",
            url=f"https://x/{n}", category="uygun", first_seen="2026-12-20")
    j.role_family = family
    for k, v in kw.items():
        setattr(j, k, v)
    return j


# ---- arms and career score
def test_arms():
    assert kariyer.arm(ad(1, "cae")) == "ideal"
    assert kariyer.arm(ad(1, "makine", sectors=["Savunma"])) == "ideal"
    assert kariyer.arm(ad(1, "uretim")) == "guclu"
    assert kariyer.arm(ad(1, "genel", title="Graduate Program 2027")) == "guclu"
    assert kariyer.arm(ad(1, "satis")) == "hizli"


def test_unknown_salary_is_left_out_and_not_counted_as_bad():
    s = kariyer.score(ad(1, "cae", sectors=["Savunma"], loc_tier=1), priority=True)
    assert s["puan"] == 100 and "maas" in s["bilinmeyen"] and s["bilgi"] <= 80


def test_score_needs_more_than_the_location():
    s = kariyer.score(ad(1, "bilinmeyen", sectors=[], loc_tier=1, target=""))
    assert s["puan"] is None


def test_mix_keeps_shares_and_never_fills_a_quota_with_nothing():
    pool = [ad(n, "cae") for n in range(20)] + [ad(n, "uretim") for n in range(20, 40)] + [ad(n, "satis") for n in range(40, 60)]
    got = [kariyer.arm(j) for j in kariyer.mix(pool, 20)]
    assert (got.count("ideal"), got.count("guclu"), got.count("hizli")) == (10, 7, 3)
    assert len(kariyer.mix(pool[:2] + pool[40:41], 10)) == 3
    assert [j.native_id for j in kariyer.mix(pool[:5], 3)] == ["0", "1", "2"]


# ---- one-time approval codes
def issued(state, cv="v1", now=NOW):
    return uzak.issue(state, [{"id": "a", "cv": cv}], now)[0]


def press(kod, karar="onay"):
    return {"cevaplar": {kod: {"karar": karar}}}


def test_code_works_once():
    state = {}
    kod = issued(state)["kod"]
    assert uzak.redeem(state, press(kod), lambda i: "v1", NOW) == ({"a": "v1"}, [], [])
    assert uzak.redeem(state, press(kod), lambda i: "v1", NOW) == ({}, [], [])
    assert issued(state)["kod"] != kod


def test_expired_changed_or_closed_ads_lose_their_approval():
    for version, now in (("v1", NOW + timedelta(hours=uzak.APPROVAL_HOURS + 1)), ("v2", NOW), (None, NOW)):
        state = {}
        kod = issued(state)["kod"]
        assert uzak.redeem(state, press(kod), lambda i: version, now) == ({}, [], ["a"])


def test_unknown_code_and_malformed_requests_are_ignored():
    state = {}
    kod = issued(state)["kod"]
    for r in (None, {}, press("0" * 10), {"cevaplar": {kod: "onay"}}, press(kod, "hepsi")):
        assert uzak.redeem(state, r, lambda i: "v1", NOW)[0] == {}


def test_declined_ad_is_reported_and_same_code_is_kept_while_valid():
    state = {}
    kod = issued(state)["kod"]
    assert issued(state)["kod"] == kod and issued(state, cv="v2")["kod"] != kod
    assert uzak.redeem(state, press(kod, "gec"), lambda i: "v1", NOW) == ({}, ["a"], [])


def test_digest_row_never_carries_the_cv_version():
    assert "cv" not in issued({})


# ---- pause switch
@pytest.mark.parametrize("remote", [True, False])
def test_pause_stops_the_whole_run(monkeypatch, tmp_path, remote):
    def forbidden(*a, **k):
        raise AssertionError("ran while paused")
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto, "all_jobs", list)
    monkeypatch.setattr(oto.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr("radar.__main__.load_env", lambda p: None)
    for name in ("read_mail", "submit", "run_prepare", "take_answers"):
        monkeypatch.setattr(oto, name, forbidden)
    if remote:
        monkeypatch.setattr(uzak, "read", lambda name: {"dur": "2026-12-27T09:00"})
    else:
        oto.run_stop(SimpleNamespace(cmd="dur"))
    assert oto.run_auto(SimpleNamespace(mod=None, sayi=5)) == 0


def test_no_submission_when_the_pause_switch_cannot_be_read(monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto, "all_jobs", list)
    monkeypatch.setattr(oto.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr("radar.__main__.load_env", lambda p: None)
    monkeypatch.setattr(uzak, "read", lambda name: None)
    monkeypatch.setattr(oto.cvgen, "load_private", dict)          # the private files do not exist on GitHub
    monkeypatch.setattr(oto.temas, "load", lambda: {"kisiler": {}})
    monkeypatch.setattr(oto, "approvals", lambda: {"linkedin:1": {"cv": "v1"}})
    monkeypatch.setattr(oto, "submit", lambda *a: sent.append("submitted"))
    monkeypatch.setattr(oto.notify, "send", lambda t: sent.append(t))
    oto.run_auto(SimpleNamespace(mod="gonder", sayi=5))
    assert len(sent) == 1 and "gönderilmedi" in sent[0]


def test_pause_also_stops_the_morning_cv_job(monkeypatch, capsys):
    from radar import cvgen
    monkeypatch.setattr(cvgen, "load_private", lambda *a: {"cikti_klasoru": "x"})
    monkeypatch.setattr(cvgen, "clean_old", lambda *a: pytest.fail("ran while paused"))
    monkeypatch.setattr(cvgen.Path, "exists", lambda self: self.name == "DUR")
    args = SimpleNamespace(dil=None, tur=None, temel=False, yeni=True, sakla=30, gun=7, cikti=None)
    assert cvgen.run_cli(args, {}) == 0
    assert "Durdurulmuş" in capsys.readouterr().out
