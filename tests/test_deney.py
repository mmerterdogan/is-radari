"""Reference set, missed ads, backtest, shadow rule, sample size (radar/deney.py)."""
import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest

from radar import deney
from test_oto import job


def ad(n, company="Acme", category="uygun", **kw):
    j = job(n, company=company, title=kw.pop("title", f"Design Engineer {n}"))
    j.category, j.description = category, kw.pop("description", "Mechanical design with SolidWorks. " * 30)
    return j


@pytest.mark.parametrize("p1, p2, n", [(1, 5, 285), (1, 3, 769), (1, 2, 2319)])
def test_sample_size_matches_the_known_values(p1, p2, n):
    assert deney.per_arm(p1 / 100, p2 / 100) == n


def test_near_copies_of_one_company_stay_on_one_side():
    assert deney.split("Bosch Türkiye") == deney.split("BOSCH")
    assert {deney.split(f"Firma{i}") for i in range(60)} == {"test", "gelistirme"}


def test_the_sample_skips_labelled_copies_short_texts_and_crowding():
    done = [{"ilan": ad(1).to_dict(), "dogru": "uygun"}]
    jobs = [ad(1), ad(2, title="Design Engineer 1"), ad(3, description="kısa")] + [ad(n) for n in range(4, 12)]
    picked = deney.sample(jobs, done, 10, seed=1)
    assert len(picked) == deney.PER_COMPANY
    assert not {j.native_id for j in picked} & {"1", "2", "3"}


def test_contact_details_do_not_reach_the_public_answer_key():
    j = ad(1, description="CV: hr.person@acme.com, 0532 123 45 67 ya da +90 532 123 45 67")
    row = deney.answer_row(j, "uygun", "", "2026-12-27")
    assert "@" not in row["ilan"]["description"] and "532" not in row["ilan"]["description"]
    assert row["kaynak"] == "kullanici" and row["bolum"] in ("test", "gelistirme")


def test_the_labelling_server_takes_writes_only_from_its_own_page():
    saved = []
    items = [{"id": "a", "title": "</script><b>x", "company": "c", "location": "", "url": "", "description": ""}]
    server = deney.make_server(items, lambda *a: saved.append(a), token="t")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def post(body, token="t"):
        req = urllib.request.Request(base + "/kaydet", json.dumps(body).encode(), {"X-Token": token})
        try:
            return urllib.request.urlopen(req, timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        page = urllib.request.urlopen(base + "/", timeout=5).read().decode()
        assert "</script><b>" not in page
        assert post({"id": "a", "dogru": "uygun"}, token="wrong") == 403
        assert post({"id": "b", "dogru": "uygun"}) == 400
        assert post({"id": "a", "dogru": "harika"}) == 400
        assert post({"id": "a", "dogru": "uygun", "not": "iyi"}) == 200
    finally:
        server.shutdown()
        server.server_close()
    assert saved == [("a", "uygun", "iyi")]


def test_missed_ads_report_an_interval():
    rows = {"1": {"dogru": "uygun"}, "2": {"dogru": "dusuk"}, "3": {"dogru": ""}}
    assert "2 tanesine baktın, 1 tanesi" in deney.missed_summary(rows)


def test_the_backtest_does_not_count_drafts_and_flags_lost_successes():
    events = [{"tarih": "2026-08-01", "tur": "basvuru", "sirket": "Acme", "pozisyon": "Senior Lead Engineer"},
              {"tarih": "2026-08-09", "tur": "gorusme", "sirket": "Acme", "pozisyon": "Senior Lead Engineer"},
              {"tarih": "2026-08-01", "tur": "taslak", "sirket": "Beta", "pozisyon": "Engineer"}]
    from radar import defter, gecmis

    a = [x for x in defter.build(events)[0] if defter.submitted(x)][0]
    stored = {gecmis.key(a): {"source": "x", "native_id": "1", "title": "Senior Lead Engineer", "company": "Acme",
                              "location": "İstanbul", "url": "", "description": "Minimum 10 years of experience. " * 20}}
    res = deney.backtest(events, stored, date(2026, 12, 27), own=frozenset())
    assert res["toplam"] == 1 and not res["satirlar"][0]["oneri"] and res["satirlar"][0]["olumlu"]
    assert "bugün önerilmeyecek olan: 1" in deney.backtest_report(res)


def test_the_candidate_rule_only_lowers_a_queue_class_with_a_missing_must():
    missing = {"sinif": "B", "sartlar": [{"onem": "zorunlu", "durum": "yok"}]}
    wished = {"sinif": "B", "sartlar": [{"onem": "tercih", "durum": "yok"}]}
    assert deney.candidate(ad(1), missing) == "C"
    assert deney.candidate(ad(1), wished) == "B"
    assert deney.candidate(ad(1), {**missing, "sinif": "E"}) == "E"
