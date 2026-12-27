"""Phase 2: transactions, modes, answer sources, mail alerts. Synthetic data only."""
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from radar import cevap, defter, islem, mod, oto, takvim
from radar.models import Job

DAY = "2026-12-28"


def ad(n, company="Acme", title="Design Engineer", url=None, **kw):
    j = Job(source="linkedin", native_id=str(n), title=title, company=company, location="", url=url or f"https://acme.com/{n}",
            category="uygun", first_seen="2026-12-20")
    j.role_family, j.loc_tier = "uretim", 1
    for k, v in kw.items():
        setattr(j, k, v)
    return j


@pytest.fixture
def world(monkeypatch, tmp_path):
    """oto with its files in tmp_path and every outside effect recorded."""
    w = SimpleNamespace(sent=[], files=[], recorded=[], jobs=[ad(1)], path=tmp_path)
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto, "SHOTS", tmp_path / "shots")
    monkeypatch.setattr(takvim, "FOLDER", tmp_path / "takvim")
    monkeypatch.setattr(mod, "RULE_FILE", tmp_path / "on_yetki.yaml")
    monkeypatch.setattr(defter, "PATH", tmp_path / "defter.json")
    monkeypatch.setattr(oto.notify, "send", lambda t: w.sent.append(t))
    monkeypatch.setattr(oto.notify, "send_file", lambda p, c: w.files.append(p))
    monkeypatch.setattr(oto, "prepare_cvs", lambda jobs, day: {j.id: "a.pdf" for j in jobs})
    monkeypatch.setattr(oto, "all_jobs", lambda: w.jobs)
    monkeypatch.setattr(oto, "applied_ids", set)
    monkeypatch.setattr(oto.cvgen, "load_private", dict)
    monkeypatch.setattr(oto.cvgen, "cv_version", lambda c, j: "v")
    monkeypatch.setattr("radar.__main__.record_applied", lambda p, ids, when: w.recorded.append((ids, when.date().isoformat())))
    w.state = lambda: oto.read_json(tmp_path / "durum.json", {})
    return w


def answer(world, durum):
    def run(prompt, log, *a, **k):
        no, t = islem.unfinished(world.state())[0]          # must already be on disk
        if durum:
            (world.path / t["tarih"] / islem.result_name(no)).write_text(json.dumps([{"id": t["id"], "durum": durum}]), encoding="utf-8")
        return 0
    return run


# ---- transactions
def test_every_submission_is_on_disk_before_the_browser_opens(world, monkeypatch):
    monkeypatch.setattr(oto, "run_claude", answer(world, "gonderildi"))
    oto.run_pass(False, world.jobs, 1, DAY, {})
    t = list(world.state()["islemler"].values())[0]
    assert (t["durum"], t["sonuc"]) == ("bitti", "gonderildi") and world.recorded[0][0] == ["linkedin:1"]


def test_run_without_an_answer_is_unknown_and_never_sent_again(world, monkeypatch):
    oto.save_approvals({"linkedin:1": {"cv": "v"}})
    monkeypatch.setattr(oto, "run_claude", answer(world, None))
    oto.run_pass(False, world.jobs, 1, DAY, {})
    assert world.state()["ilanlar"]["linkedin:1"]["durum"] == "belirsiz"
    assert oto.approvals() == {} and world.recorded == []
    assert oto.approved_jobs(world.jobs, {"linkedin:1": {"cv": "v"}}, set(), world.state(), lambda j: "v") == []


@pytest.mark.parametrize("written,durum,recorded", [("gonderildi", "gonderildi", 1), (None, "belirsiz", 0)])
def test_computer_goes_off_during_a_submission(world, written, durum, recorded):
    state = {}
    no = islem.start(state, "linkedin:1", DAY)
    oto.save_state(state)
    (world.path / DAY).mkdir()
    if written:
        (world.path / DAY / islem.result_name(no)).write_text(json.dumps([{"id": "linkedin:1", "durum": written}]), encoding="utf-8")
    after = world.state()                                   # the next start reads only what is on disk
    oto.recover(after)
    assert world.state()["ilanlar"]["linkedin:1"]["durum"] == durum and len(world.recorded) == recorded
    oto.recover(after)
    assert len(world.recorded) == recorded


def test_a_broken_run_does_not_use_up_the_other_approvals(world, monkeypatch):
    oto.save_approvals({f"linkedin:{n}": {"cv": "v"} for n in (1, 2)})
    monkeypatch.setattr(oto, "run_claude", answer(world, None))
    oto.submit([ad(1), ad(2)], DAY, {})
    assert list(oto.approvals()) == ["linkedin:2"]


def test_submission_run_refuses_a_list(world):
    with pytest.raises(ValueError):
        oto.run_pass(False, [ad(1), ad(2)], 2, DAY, {})


def test_second_run_does_not_start_while_one_is_running(world, monkeypatch, capsys):
    monkeypatch.setattr(oto, "_run_auto", lambda a: pytest.fail("two runs at once"))
    with islem.lock(world.path / "kilit"):
        assert oto.run_auto(SimpleNamespace(mod=None)) == 0
    assert "Başka bir koşu" in capsys.readouterr().out


def mail(company="Acme", title="Design Engineer", tur="basvuru", day=DAY, **kw):
    return {"tarih": day, "tur": tur, "sirket": company, "pozisyon": title, "kaynak": f"m-{company}-{title}-{tur}", **kw}


def unsure(*ids):
    return {"ilanlar": {i: {"durum": "belirsiz", "tarih": DAY} for i in ids}}


def test_receipt_mail_settles_an_unknown_submission(world):
    defter.save([mail()], defter.PATH)
    state = unsure("linkedin:1")
    monkey_load = defter.load(defter.PATH)
    assert islem.receipts(state, monkey_load, {"linkedin:1": ad(1)}) == ["linkedin:1"]


def test_wrong_mail_does_not_settle_it():
    jobs = {"linkedin:1": ad(1), "linkedin:2": ad(2, title="Test Engineer")}
    both = unsure(*jobs)
    for e in (mail(title="Sales Manager"), mail(company="Other"), mail(day="2026-12-01"), mail(title=""), mail(tur="ret")):
        assert islem.receipts(both, [e], jobs) == []
    assert islem.receipts(unsure("linkedin:1"), [mail(title="")], jobs) == ["linkedin:1"]


def test_user_is_asked_once_and_a_new_approval_reopens_the_ad(world, monkeypatch):
    monkeypatch.setattr(defter, "load", lambda *a: [])
    state = unsure("linkedin:1")
    oto.check_unsure(world.jobs, state, "2026-12-28")
    assert world.sent == []
    oto.check_unsure(world.jobs, state, "2026-12-29")
    oto.check_unsure(world.jobs, state, "2026-12-30")
    assert len(world.sent) == 1 and "linkedin:1" in world.sent[0]
    oto.run_approve(SimpleNamespace(ids=["linkedin:1"], iptal=False))
    assert [j.id for j in oto.approved_jobs(world.jobs, oto.approvals(), set(), world.state(), lambda j: "v")] == ["linkedin:1"]


# ---- modes
RULE = """aktif: {aktif}
platformlar: [sirket_sitesi]
sirketler: [Acme]
haric: [{haric}]
kollar: [guclu]
ulkeler: [Türkiye]
siniflar: [B]
gunluk: 2
bitis: {bitis}
"""
TODAY = date(2026, 12, 28)


def rule(path, aktif="true", haric="", bitis="2027-01-10"):
    path.write_text(RULE.format(aktif=aktif, haric=haric, bitis=bitis), encoding="utf-8")
    return mod.load_rule(TODAY, path)[0]


def test_modes():
    assert mod.mode(ad(1), "A") == "tekil" and mod.mode(ad(1, target="Bosch"), "B") == "tekil"
    assert mod.mode(ad(1), "B") == "toplu"
    assert mod.mode(ad(1, url="https://www.kariyer.net/x"), "A") == "elle" and mod.mode(ad(1, extra={"apply": "easy"}), "B") == "elle"


def test_pre_authorisation_is_off_without_a_complete_valid_rule(tmp_path):
    p = tmp_path / "r.yaml"
    assert mod.load_rule(TODAY, p) == (None, "tanımlı değil")
    for bad in ({"aktif": "false"}, {"bitis": "2026-12-27"}, {"bitis": "2027-06-01"}, {"aktif": '"evet"'}):
        assert rule(p, **bad) is None
    p.write_text("aktif: true\nsirketler: [Acme]\n", encoding="utf-8")
    assert mod.load_rule(TODAY, p)[0] is None


def test_pre_authorisation_covers_only_what_it_names(tmp_path):
    r = rule(tmp_path / "r.yaml")
    assert mod.covered(ad(1), "B", r)
    for j, c in ((ad(1), "A"), (ad(1), "C"), (ad(1, company="Other"), "B"), (ad(1, target="X"), "B"), (ad(1, loc_tier=5), "B"),
                 (ad(1, role_family="satis"), "B"), (ad(1, url="https://www.linkedin.com/jobs/view/1"), "B")):
        assert not mod.covered(j, c, r)
    assert not mod.covered(ad(1), "B", rule(tmp_path / "r.yaml", haric="Acme"))


def test_ending_the_rule_ends_its_approvals(world):
    oto.save_approvals({"linkedin:1": {"cv": "v", "kaynak": "ön yetki"}, "linkedin:2": {"cv": "v"}})
    assert list(oto.valid_approvals()) == ["linkedin:2"]


# ---- answers
def test_answers_without_a_fresh_confirmation_are_reported():
    answers = {"kisisel": {"askerlik": "Tecilli"}}
    ok = {"kisisel.askerlik": {"tarih": "2026-12-01", "kaynak": "k", "deger": cevap.mark("Tecilli")}}
    assert "kisisel.askerlik" not in cevap.problems(answers, ok, TODAY)
    assert "değişti" in cevap.problems({"kisisel": {"askerlik": "Yapıldı"}}, ok, TODAY)["kisisel.askerlik"]
    assert "eski" in cevap.problems(answers, ok, TODAY + timedelta(days=200))["kisisel.askerlik"]
    assert cevap.problems(answers, {}, TODAY)["kisisel.askerlik"] == "hiç onaylanmadı"


def test_the_prompt_forbids_unconfirmed_answers(monkeypatch):
    monkeypatch.setattr(cevap, "load", lambda: ({"kisisel": {"askerlik": "Tecilli"}}, {}))
    assert "kisisel.askerlik" in oto.build_prompt([ad(1)], {"linkedin:1": "a.pdf"}, DAY, False, 1)


# ---- mails and calendar
NOW = datetime(2026, 12, 28, 10, 0)


def test_calendar_file():
    text = takvim.ics({"tur": "gorusme", "sirket": "A, B; C", "zaman": "2027-01-05 14:30"}, "İnsanla görüşme", NOW)
    assert "DTSTART:20270105T143000" in text and "A\\, B\\; C" in text
    assert "DTSTART:20270105T133000" in takvim.ics({"tur": "test", "sirket": "A", "zaman": "2027-01-05 14:30"}, "Test", NOW)
    for zaman in ("", "yakında", "2026-01-01 10:00"):
        assert takvim.ics({"tur": "test", "sirket": "A", "zaman": zaman}, "Test", NOW) is None


def test_only_mails_that_need_action_are_announced(world):
    later = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d %H:%M")
    old = [mail()]
    new = [mail(tur="gorusme", zaman=later), mail(tur="goruntulendi"), mail(tur="ret"), mail(tur="teklif", company="Unknown Ltd")]
    oto.announce(new, old + new)
    assert len(world.sent) == 2 and len(world.files) == 1
    assert "Defterde bu şirkete başvurun yok" in world.sent[1] and "Defterde" not in world.sent[0]


def test_suspicious_offer_never_touches_a_real_application(world):
    events = [mail(), mail(tur="supheli", zaman="2099-01-01 10:00")]
    oto.announce(events[1:], events)
    assert "tıklama" in world.sent[0] and world.files == []
    apps, loose = defter.build(events)
    assert len(apps) == 1 and [h["tur"] for h in apps[0]["gecmis"]] == ["basvuru"] and len(loose) == 1


def test_mail_from_a_person_without_an_application_is_not_an_application():
    apps, loose = defter.build([mail(tur="yanit"), mail(tur="belge", company="Other")])
    assert apps == [] and len(loose) == 2
