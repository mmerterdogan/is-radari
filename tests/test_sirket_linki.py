from types import SimpleNamespace

from radar import politika, sirket_linki
from test_oto import job

LI = "https://www.linkedin.com/jobs/view/1"
URL = "https://jobsearch.alstom.com/job/Istanbul-Testing-Graduate/1468569533/"


def page(html):
    return SimpleNamespace(get=lambda url: SimpleNamespace(text=html, json=lambda: {}))


def ad(**kw):
    return job(1, url=LI, **{"title": "Testing & Commissioning Graduate", "company": "Alstom", "location": "İstanbul, Türkiye", **kw})


GOOD = "<title>Testing &amp; Commissioning Graduate Job Details | Alstom</title><p>Istanbul</p>"


def test_same_company_title_and_town_is_accepted():
    assert sirket_linki.check(ad(), URL, page(GOOD)) == ""


def test_other_title_company_town_or_platform_is_refused():
    assert "başlığı" in sirket_linki.check(ad(title="Signalling Bid Manager"), URL, page(GOOD))
    assert "şirketin" in sirket_linki.check(ad(company="Siemens"), URL, page(GOOD.replace("Alstom", "x")))
    assert "yeri" in sirket_linki.check(ad(location="Ankara"), URL, page(GOOD))
    assert sirket_linki.check(ad(), LI, page(GOOD))
    assert sirket_linki.check(ad(), "https://www.kariyer.net/is-ilani/1", page(GOOD))
    assert sirket_linki.check(ad(), "http://jobsearch.alstom.com/x", page(GOOD))
    assert "okunamadı" in sirket_linki.check(ad(), URL, SimpleNamespace(get=lambda url: None))


def test_workday_is_read_through_its_data_address():
    asked = []
    data = {"jobPostingInfo": {"title": "Testing & Commissioning Graduate", "location": "Istanbul"}}
    fetcher = SimpleNamespace(get=lambda url: asked.append(url) or SimpleNamespace(json=lambda: data, text=""))
    assert sirket_linki.check(ad(), "https://alstom.wd3.myworkdayjobs.com/ext/job/Istanbul/Testing_R1", fetcher) == ""
    assert asked == ["https://alstom.wd3.myworkdayjobs.com/wday/cxs/alstom/ext/job/Istanbul/Testing_R1"]


def test_a_checked_page_replaces_the_linkedin_link(monkeypatch, tmp_path):
    monkeypatch.setattr(sirket_linki, "path", lambda: tmp_path / "l.json")
    monkeypatch.setattr(sirket_linki, "load", lambda: __import__("json").loads((tmp_path / "l.json").read_text("utf-8")) if (tmp_path / "l.json").exists() else {})
    j = ad()
    assert sirket_linki.remember(j, URL, "2026-12-27", page(GOOD)) == ""
    moved = sirket_linki.apply([ad()])[0]
    assert moved.url == URL and moved.extra["linkedin_url"] == LI and politika.can_apply(moved.url, approved=True)
    sirket_linki.remember(j, "", "2026-12-27")
    assert sirket_linki.apply([ad()])[0].url == LI
