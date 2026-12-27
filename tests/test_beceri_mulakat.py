"""Skill demand report and interview sheet (no network, no Claude, no browser)."""
import json
from pathlib import Path

import pytest
import yaml

from radar import beceri, match, mulakat, notify, oto, portfoy
from radar.models import Job

BANK = yaml.safe_load(mulakat.BANK.read_text(encoding="utf-8"))
TEXT = ("We are looking for a mechanical design engineer, new graduates are welcome. Bachelor in mechanical engineering is required. "
        "SolidWorks and finite element analysis experience is required. {} You will design parts and prepare technical drawings for production. ")


def ad(n, extra="", company="Örnek Makina", title="Mechanical Design Engineer"):
    return match.analyze(Job(source="linkedin", native_id=str(n), title=title, company=company, location="Istanbul, Türkiye",
                             url=f"https://x/{n}", description=TEXT.format(extra) * 2))


def invite(**kw):
    return {"tarih": "2099-01-01", "tur": "gorusme", "sirket": "Örnek Makina", "pozisyon": "Mechanical Design Engineer", "zaman": "2099-01-05 10:00", **kw}


APPLIED = {"tarih": "2026-12-01", "tur": "basvuru", "sirket": "Örnek Makina", "pozisyon": "Mechanical Design Engineer"}


# ---- skills
def test_missing_skills_are_counted_by_how_hard_they_are_asked():
    jobs = [ad(1, "Inventor is required."), ad(2, "Inventor is required. CATIA is required."), ad(3, "Python is a plus.")]
    rows = {r["beceri"]: r for r in beceri.measure(jobs)["satirlar"]}
    assert (rows["inventor"]["gecen"], rows["inventor"]["zorunlu"], rows["inventor"]["tek"]) == (2, 2, 1)
    assert rows["python"]["zorunlu"] == 0 and "solidworks" not in rows


def test_plan_keeps_the_hours_and_ignores_noise():
    row = lambda k, z, h: {"beceri": k, "ad": k, "gecen": z, "zorunlu": z, "tek": 0, "saat": h}      # noqa: E731
    chosen = beceri.plan([row("a", 10, 30), row("b", 9, 6), row("c", 2, 1), row("d", 8, 12)], 40)
    assert [r["ad"] for r in chosen] == ["b", "d"] and beceri.plan([], 40) == []


# ---- interview sheet
def test_question_bank_is_complete():
    assert set(BANK["beceriler"]) <= set(match.SKILLS)
    every = BANK["genel"] + [q for s in BANK["beceriler"].values() for q in s]
    assert all(q[k].strip() for q in every for k in ("tr", "en", "ana"))
    assert not any(w in json.dumps(BANK, ensure_ascii=False).lower() for w in ("beko", "mercedes"))


def test_no_invitation_no_sheet():
    assert mulakat.invitation([APPLIED], "Örnek Makina") is None
    assert mulakat.invitation([APPLIED, invite(), invite(tur="ret")], "ÖRNEK MAKİNA A.Ş.")["tur"] == "gorusme"


def test_there_are_always_enough_questions():
    plain = ad(1)
    plain.description = "We need a mechanical engineer who knows SolidWorks. " * 8
    for job in (None, plain, ad(2)):
        q = [x["tr"] for x in mulakat.questions(job, BANK)]
        assert 6 <= len(q) == len(set(q)) <= 8


def test_ad_is_used_only_when_certain():
    a, b = ad(1), ad(2)
    assert mulakat.ad_of(invite(), {a.id: a}) is a
    assert mulakat.ad_of(invite(), {a.id: a, b.id: b}) is None and mulakat.ad_of(invite(ilan=b.id), {a.id: a, b.id: b}) is b
    assert mulakat.ad_of(invite(pozisyon=""), {a.id: a}) is None


def test_facts_need_a_web_source():
    rows = [{"bilgi": "x", "kaynak": "https://a.b"}, {"bilgi": "y", "kaynak": "javascript:1"}, {"bilgi": "", "kaynak": "https://a.b"}, "z"]
    assert [r["bilgi"] for r in mulakat.clean(rows)] == ["x"] and mulakat.clean({"a": 1}) == []


def test_sheet_is_honest_and_escaped():
    page = mulakat.html(invite(sirket="A <b>"), ad(1, "CATIA is required."), mulakat.clean([{"bilgi": "<i>f</i>", "kaynak": "https://a.b/c"}]), BANK, portfoy.load())
    assert "A &lt;b&gt;" in page and "&lt;i&gt;f" in page and "CATIA (SolidWorks biliyorsun)" in page
    assert "gizlilik sözleşmem var" in page
    assert "bulunamadı" in mulakat.html(invite(), None, [], BANK, portfoy.load())


@pytest.fixture
def world(monkeypatch, tmp_path):
    files = []
    monkeypatch.setattr(notify, "send_file", lambda p, c: files.append(c) or True)
    monkeypatch.setattr(notify, "send", lambda t: files.append("uyarı") or True)
    monkeypatch.setattr(mulakat, "FOLDER", tmp_path)
    monkeypatch.setattr(mulakat, "facts", lambda *a: [])
    monkeypatch.setattr(portfoy, "to_pdf", lambda page, out: Path(out).write_text(page, encoding="utf-8"))
    return files


def test_only_a_new_invitation_of_a_known_company_makes_a_sheet(world):
    new = [invite(), invite(sirket="Bilinmeyen"), invite(tur="ret"), invite(zaman="2020-01-01 10:00")]
    assert mulakat.after_mail(new, [APPLIED, *new], {}, "2099-01-01") == 1 and len(world) == 1


def test_a_failed_sheet_does_not_stop_the_run(world, monkeypatch):
    monkeypatch.setattr(portfoy, "to_pdf", lambda *a: 1 / 0)
    assert mulakat.after_mail([invite()], [APPLIED, invite()], {}, "2099-01-01") == 0 and world == ["uyarı"]


def test_company_research_cannot_read_files_or_mail(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path)
    monkeypatch.setattr(oto, "run_claude", lambda p, log, allowed, blocked, timeout: seen.update(p=p, a=allowed, b=blocked) or 0)
    assert mulakat.facts("Örnek Makina", "Engineer", "2099-01-01") == []
    assert "Read" in seen["b"] and "Bash" in seen["b"] and not any("Gmail" in t or "playwright" in t for t in seen["a"])


# ---- what-if scenarios, monthly count
def test_scenario_counts_only_ads_the_addition_would_move_into_the_queue():
    jobs = [ad(1, "CATIA is required. Inventor is required."), ad(2, "Fluent German is required."), ad(3)]
    s = beceri.scenarios(jobs)
    rows = {r["ad"]: r for r in s["satirlar"]}
    assert rows["Almanca (ilanın istediği düzey)"]["kazanc"] == 1
    assert rows["Tolerans / GD&T"] == {"ad": "Tolerans / GD&T", "var": True, "kazanc": 0}
    assert s["ab"] == sum(beceri.uygunluk.assess(j)["sinif"] in ("A", "B") for j in jobs)
    assert [j.category for j in jobs] == [ad(1, "CATIA is required. Inventor is required.").category,      # copies only
                                          ad(2, "Fluent German is required.").category, ad(3).category]
    assert beceri.scenario_report(s)


def test_monthly_count_is_kept_when_ads_are_dropped_later():
    from datetime import date
    from radar import haftalik
    job = ad(1)
    job.first_seen = "2026-12-03"
    first = haftalik.monthly({}, [job], date(2026, 12, 3))
    later = haftalik.monthly(first, [], date(2026, 12, 20))
    assert later["2026-12"]["yeni"] == 1 and later["2026-12"]["son"] == "2026-12-20"


def test_scenario_sees_a_gain_when_the_added_skill_was_the_second_one_missing():
    rows = {r["ad"]: r for r in beceri.scenarios([ad(1, "CFD is required. SAP is required.")])["satirlar"]}
    assert rows["SAP / ERP"]["kazanc"] == 1 and rows["Python"]["kazanc"] == 0
