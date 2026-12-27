import pytest

from radar import cvdeney, defter, gecmis, oto, panel


@pytest.fixture
def empty(monkeypatch, tmp_path):
    """No ledger, no ads, no private files: the page must still build and invent nothing."""
    monkeypatch.setattr(defter, "load", lambda *a: [])
    monkeypatch.setattr(gecmis, "load", lambda *a: {})
    monkeypatch.setattr(cvdeney, "results", lambda: [])
    monkeypatch.setattr(oto, "all_jobs", lambda: [])
    monkeypatch.setattr(oto, "STATE_DIR", tmp_path / "oto")
    monkeypatch.setattr(oto, "STOP", tmp_path / "DUR")
    monkeypatch.setattr(panel, "PRIVATE", tmp_path)
    monkeypatch.setattr(panel, "HISTORY", tmp_path / "deney" / "isabet.json")
    monkeypatch.setattr(panel.teklif, "FILE", tmp_path / "teklifler.yaml")


def test_ten_questions_with_no_data(empty):
    from datetime import date
    data = panel.collect(date(2026, 12, 28))
    assert len(data["sorular"]) == 10
    page = panel.render(data)
    assert "henüz sonuçlanan başvuru yok" in page and "Kör karşılaştırma koşulmadı" in page
    assert {b["tur"] for q in data["sorular"] for b in q["bloklar"]} <= set(panel.KIND)


def test_text_from_ads_is_escaped():
    data = {"tarih": "2026-12-28", "saglik": [], "sorular": [{"soru": "?", "bloklar": [
        panel.block("olculen", ["<script>x</script>"], ["<b>"], [["<img src=x>"]])]}],
        "ana": {"gorusme": 0, "olgun": 0, "alt": 0.0, "ust": 1.0, "bekleyen": 0, "huni": []}}
    page = panel.render(data)
    assert "<script>" not in page and "<img" not in page


def test_history_keeps_noted_entries_and_one_row_a_day(tmp_path):
    path = tmp_path / "h.json"
    row = lambda d, n, **kw: {"tarih": d, "dogru": n, "etiket": 100, "yakin": 80, **kw}      # noqa: E731
    panel.history(row("2026-12-27", 53, **{"not": "ilk"}), path)
    panel.history(row("2026-12-27", 54), path)
    assert [r["dogru"] for r in panel.history(row("2026-12-27", 55), path)] == [53, 55]
