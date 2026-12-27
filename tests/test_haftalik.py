"""Weekly report and withdrawn applications."""
from datetime import date

import pytest

from radar import defter, haftalik, notify, politika

TODAY = date(2027, 1, 6)      # a Wednesday


def app(n, day="2026-10-01", kanal="LinkedIn", end=""):
    e = [{"tarih": day, "tur": "basvuru", "sirket": f"Firma{n}", "pozisyon": "Engineer", "kanal": kanal, "kaynak": f"b{kanal}{n}"}]
    return e + ([{"tarih": day, "tur": end, "sirket": f"Firma{n}", "pozisyon": "Engineer", "kaynak": f"e{kanal}{n}"}] if end else [])


def many(n, kanal, hits, start=0):
    return [e for i in range(n) for e in app(start + i, kanal=kanal, end="gorusme" if i < hits else "")]


def verdict(events):
    return haftalik.channels(defter.build(events)[0], TODAY)[1]


def test_channels_are_not_judged_on_little_data():
    assert "henüz yok" in verdict(many(40, "LinkedIn", 0) + many(5, "şirket sitesi", 2, 100))
    assert "şansla" in verdict(many(40, "LinkedIn", 1) + many(40, "şirket sitesi", 2, 100))
    assert "şirket sitesi belirgin" in verdict(many(60, "LinkedIn", 0) + many(40, "şirket sitesi", 12, 100))


def test_withdrawing_closes_without_counting_as_a_failure():
    events = app(1) + app(2, end="vazgecti") + app(3, end="ret")
    apps, _ = defter.build(events)
    k = defter.kpi(apps, TODAY)
    assert (k["toplam"], k["olgun"]) == (2, 2) and [defter.closed(a) for a in apps] == [False, True, True]


def test_report_shows_the_week_and_the_next_dates():
    events = app(1, "2027-01-04") + [{"tarih": "2027-01-05", "tur": "test", "sirket": "Firma1", "pozisyon": "Engineer", "zaman": "2027-01-09 17:00", "kaynak": "t"}]
    text = haftalik.report(events, {"ilanlar": {"a": {"durum": "sende", "tarih": "2027-01-05"}, "b": {"durum": "sende", "tarih": "2026-12-01"}}}, [], TODAY)
    assert "Bu hafta 1 başvuru" in text and "test 1" in text and "sana kaldı 1" in text and "09.01 17:00 Firma1" in text


def test_old_facts_are_listed():
    assert haftalik.old_rules(date(2026, 12, 28)) == []
    assert any("linkedin" in x for x in haftalik.old_rules(date(2027, 3, 1))) and set(politika.table())


@pytest.mark.parametrize("ok", [True, False])
def test_sent_once_a_week_and_retried_when_it_fails(monkeypatch, ok):
    sent, state = [], {}
    monkeypatch.setattr(defter, "load", lambda: [])
    monkeypatch.setattr(notify, "send", lambda t: sent.append(t) or ok)
    for day in (TODAY, date(2027, 1, 8), date(2027, 1, 12)):
        haftalik.weekly(state, [], day)
    assert len(sent) == (2 if ok else 3) and bool(state) is ok
