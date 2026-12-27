"""Turkish company career portals that render their job lists as plain HTML.

    hrpeak   HRPeak-hosted portals (ROKETSAN, TEI, ...): {base}/jobs?p=N lists rows <tr> with a link to
             "{base}/<id>.job", the location and the publication date (d.mm.yyyy).
    baykar   kariyer.baykartech.com: the home page lists every open position (/tr/acik-pozisyonlar/detay/<slug>).
    tusas    kariyer.tusas.com/acik-pozisyonlarimiz: one card per position, link to /ilan-detay/<slug>.
    successfactors   SAP SuccessFactors career sites (AVL, ZF, Festo ...): {base}/search/ with a country filter.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime

from bs4 import BeautifulSoup

from ..http import Fetcher
from ..models import Job, _norm

log = logging.getLogger("radar")


def _t(el) -> str:
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def _tr_date(s: str) -> str:
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s or "")
    if not m:
        return ""
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
    except ValueError:
        return ""


# ---------------------------------------------------------------- HRPeak
def parse_hrpeak_list(html: str, base: str, company: str) -> list[Job]:
    soup = BeautifulSoup(html, "html.parser")
    jobs, seen = [], set()
    for a in soup.select('a[href$=".job"]'):
        title = _t(a)
        href = a["href"]
        if not title or href in seen:
            continue
        seen.add(href)
        row = a.find_parent("tr")
        cells = [_t(td) for td in row.select("td")] if row else []
        date = next((_tr_date(c) for c in cells if _tr_date(c)), "")
        loc = _t(row.select_one(".location")) if row else ""
        url = href if href.startswith("http") else base.rstrip("/") + "/" + href.lstrip("/")
        loc = loc or "Türkiye"
        if "türkiye" not in loc.lower():
            loc += ", Türkiye"
        jobs.append(Job(source="hrpeak", native_id=href.rsplit("/", 1)[-1].replace(".job", ""), title=title,
                        company=company, location=loc, url=url, posted=date))
    return jobs


def parse_hrpeak_detail(html: str, title: str) -> str:
    """Body text after the header block ("... Yayın Tarihi: x Çalışma Yeri: y ...")."""
    text = _t(BeautifulSoup(html, "html.parser").body)
    m = re.search(r"Çalışma Yeri:\s*\S+", text)
    if m:
        # keep the work-mode word ("Yerinde", "Hibrit", "Uzaktan") for the matcher
        return (m.group(0) + " " + text[m.end():]).strip()[:6000]
    i = text.find(title)
    return text[i + len(title):].strip()[:6000] if i >= 0 else text[:6000]


def fetch_hrpeak(cfg: dict, fetcher: Fetcher) -> list[Job]:
    out = []
    for p in cfg.get("portals", []):
        base, company = p["base"].rstrip("/"), p["company"]
        jobs = []
        for page in range(int(p.get("pages", 5))):
            r = fetcher.get(f"{base}/jobs" + (f"?p={page}" if page else ""))
            if r is None:
                break
            found = parse_hrpeak_list(r.text, base, company)
            new = [j for j in found if j.id not in {x.id for x in jobs}]
            if not new:
                break
            jobs += new
        for j in jobs[: int(cfg.get("detail_limit", 60))]:
            r = fetcher.get(j.url)
            if r is not None:
                j.description = parse_hrpeak_detail(r.text, j.title)
        log.info("hrpeak/%s: %d jobs", company, len(jobs))
        out += jobs
    return out


# ---------------------------------------------------------------- Baykar
BAYKAR = "https://kariyer.baykartech.com"


def parse_baykar_list(html: str) -> list[Job]:
    soup = BeautifulSoup(html, "html.parser")
    jobs, seen = [], set()
    for a in soup.select('a[href*="/acik-pozisyonlar/detay/"]'):
        href = a["href"]
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        if slug in seen:
            continue
        seen.add(slug)
        title = _t(a) or slug.replace("-", " ").title()
        jobs.append(Job(source="baykar", native_id=slug, title=title, company="Baykar",
                        location="İstanbul, Türkiye", url=BAYKAR + href if href.startswith("/") else href))
    return jobs


def parse_baykar_detail(html: str) -> tuple[str, str]:
    """(title, description)"""
    soup = BeautifulSoup(html, "html.parser")
    title = _t(soup.select_one("h1")) or (_t(soup.title).split("|", 1)[-1].strip() if soup.title else "")
    text = _t(soup.body)
    i = text.find(title) if title else -1
    body = text[i + len(title):] if i >= 0 else text
    body = re.split(r"Başvur|BAŞVUR|Apply", body)[0] if len(body) > 400 else body
    return title, body.strip()[:6000]


def fetch_baykar(cfg: dict, fetcher: Fetcher) -> list[Job]:
    r = fetcher.get(f"{BAYKAR}/tr/")
    if r is None:
        return []
    jobs = parse_baykar_list(r.text)
    for j in jobs[: int(cfg.get("detail_limit", 60))]:
        d = fetcher.get(j.url)
        if d is not None:
            title, j.description = parse_baykar_detail(d.text)
            if title and len(title) > 3:
                j.title = title
    log.info("baykar: %d jobs", len(jobs))
    return jobs


# ---------------------------------------------------------------- TUSAŞ
TUSAS = "https://kariyer.tusas.com"
MONTHS = {"oca": 1, "şub": 2, "mar": 3, "nis": 4, "may": 5, "haz": 6, "tem": 7, "ağu": 8, "eyl": 9, "eki": 10, "kas": 11, "ara": 12}


def _tusas_deadline(text: str) -> str:
    """"Son başvuru: Ara, 31 2026" -> 2026-12-31"""
    m = re.search(r"Son başvuru:?\s*(\w{3})\w*,?\s+(\d{1,2})\s+(\d{4})", text)
    month = MONTHS.get(m.group(1).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(2)):02d}" if month else ""


def parse_tusas_list(html: str) -> list[Job]:
    jobs = []
    for a in BeautifulSoup(html, "html.parser").select("a[data-job-result]"):
        title, facts = _t(a.select_one("h3")), a.select_one("h3 + div")
        if not title:
            continue
        spans = [_t(x) for x in facts.select("span")] if facts else []
        end = _tusas_deadline(_t(facts))
        jobs.append(Job(source="tusas", native_id=a["href"].rstrip("/").rsplit("/", 1)[-1], title=title, company="TUSAŞ",
                        location=f"{spans[0] if spans else 'Ankara'}, Türkiye", url=a["href"],
                        extra={"deadline": end} if end else {}))
    return jobs


def parse_tusas_detail(html: str) -> str:
    """The text after the deadline, without the site menu and the company introduction."""
    text = _t(BeautifulSoup(html, "html.parser").body)
    m = re.search(r"Son başvuru:?\s*\w+,?\s+\d{1,2}\s+\d{4}", text)
    text = text[m.end():] if m else ""
    i = text.find("Sen?")
    return re.split(r"Ekibimizden Dinle|Devamında Keşfet", text[max(i, 0):])[0].strip()[:6000]


def fetch_tusas(cfg: dict, fetcher: Fetcher) -> list[Job]:
    r = fetcher.get(f"{TUSAS}/acik-pozisyonlarimiz")
    if r is None:
        return []
    jobs = parse_tusas_list(r.text)
    for j in jobs[: int(cfg.get("detail_limit", 60))]:
        d = fetcher.get(j.url)
        if d is not None:
            j.description = parse_tusas_detail(d.text)
    log.info("tusas: %d jobs", len(jobs))
    return jobs


# ---------------------------------------------------------------- SAP SuccessFactors
def parse_sf_list(html: str, base: str, company: str, country: str) -> list[Job]:
    """Rows of the result table. Sites that ignore the country filter list the whole world, so it is checked again."""
    jobs = []
    for row in BeautifulSoup(html, "html.parser").select("tr.data-row"):
        a, loc = row.select_one("a.jobTitle-link"), _t(row.select_one(".jobLocation"))
        if not a or not re.search(rf"(^|, ){country}(,|\s|$)", loc):
            continue
        native = a["href"].rstrip("/").rsplit("/", 1)[-1]
        jobs.append(Job(source="successfactors", native_id=f"{_norm(company).replace(' ', '')}-{native}", title=_t(a),
                        company=company, location=loc.replace(f", {country}", ", Türkiye" if country == "TR" else f", {country}"),
                        url=base + a["href"]))
    return jobs


def parse_sf_detail(html: str) -> tuple[str, str]:
    """(description, posted date)"""
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.select_one('meta[itemprop="datePosted"]')
    m = re.search(r"(\w{3}) (\d{1,2}) [\d:]+ \w+ (\d{4})", meta.get("content", "") if meta else "")
    try:
        posted = datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat() if m else ""
    except ValueError:
        posted = ""
    return _t(soup.select_one(".jobdescription"))[:6000], posted


def fetch_successfactors(cfg: dict, fetcher: Fetcher) -> list[Job]:
    out: list[Job] = []
    for c in cfg.get("companies", []):
        base, country = c["base"].rstrip("/"), c.get("country", "TR")
        jobs: dict[str, Job] = {}
        for start in range(0, 100, 25):
            r = fetcher.get(f"{base}/search/?q=&optionsFacetsDD_country={country}&startrow={start}")
            found = parse_sf_list(r.text, base, c["company"], country) if r is not None else []
            new = [j for j in found if j.id not in jobs]
            jobs.update({j.id: j for j in new})
            if len(new) < 25:
                break
        for j in list(jobs.values())[: int(cfg.get("detail_limit", 60))]:
            r = fetcher.get(j.url)
            if r is not None:
                j.description, j.posted = parse_sf_detail(r.text)
        log.info("successfactors/%s: %d jobs", c["company"], len(jobs))
        out += jobs.values()
    return out
