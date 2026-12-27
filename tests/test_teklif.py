import pytest
import yaml

from radar import teklif

W = {"maas": 50, "muhendislik": 50}


def offer(name, pay, eng):
    return {"ad": name, "net_maas_tl": pay, "puan": {"muhendislik": eng}}


def test_weighted_score_and_salary_scale():
    r = teklif.compare([offer("a", 80000, 6), offer("b", 150000, 4)], W)
    assert r["puan"] == {"a": 7.0, "b": 7.0} and teklif.scores(offer("c", 50000, 1))["maas"] == 5.0


def test_sensitivity_names_the_criterion_that_changes_the_winner():
    r = teklif.compare([offer("a", 90000, 5), offer("b", 50000, 8)], W)
    assert r["puan"]["a"] > r["puan"]["b"]
    assert ("maas", "yok sayılırsa", "b") in r["donen"] and 0 < r["kazanma"]["b"] < 100
    assert "birinci b" in teklif.report(r)


def test_missing_score_is_left_out_not_guessed():
    r = teklif.compare([offer("a", 80000, 6), {"ad": "b", "net_maas_tl": 60000, "puan": {}}], W)
    assert r["kullanilan"] == ["maas"] and r["disarida"] == ["muhendislik"]


def test_wrong_score_is_refused_and_template_loads():
    with pytest.raises(ValueError):
        teklif.scores({"ad": "a", "puan": {"muhendislik": 11}})
    data = yaml.safe_load(teklif.TEMPLATE)
    assert data["teklifler"] == [] and set(data["agirliklar"]) == set(teklif.NAMES)
