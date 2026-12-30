"""İş Radarı daily pipeline.

    python -m radar run                 # full run (fetch, match, Claude refine, letters, site, Telegram)
    python -m radar run --no-notify     # no Telegram message
    python -m radar run --no-llm        # rule-based matching only (no API cost)
    python -m radar run --only linkedin # a single source (debugging)
    python -m radar rebuild             # re-classify stored jobs with the current rules, re-export the site
    python -m radar profile             # regenerate site/profile.json from cv/cv.md + config.yaml
    python -m radar recheck             # only look for closed ads among older promising ones
    python -m radar health              # try every source on a small live sample (parser check, writes nothing)
    python -m radar eval [--llm]        # accuracy against the hand-labelled ads in data/cevap_anahtari.json
    python -m radar kuyruk | onayla | oto   # local applications: queue, approval, form filling (radar/oto.py)
    python -m radar deney etiket|kacan|geriye|golge|ornek   # measuring the matcher (radar/deney.py)
    python -m radar cvdeney kos|rapor|form      # blind offline comparison of CV layouts (radar/cvdeney.py)
    python -m radar izin [platform] [--al|--dur]   # what may be automated where (platformlar.yaml)
    python -m radar cv <ilan> | --yeni | --temel   # one-page CV for an ad from the private cv/ozel/ (radar/cvgen.py)
"""
from __future__ import annotations

import argparse
import json
import re
import logging
import os
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import cevap, cvdeney, cvgen, cvkontrol, defter, deney, kariyer, match, notify, oto, politika, uygunluk
from .http import Fetcher
from .models import Job, _norm, now_iso
from .sources import SOURCES, linkedin
from .store import Store

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("radar")

# description length kept in data.json (the site uses it for search and cover-letter prompts)
DESC_LEN = {"dogrudan": 1500, "uygun": 1500, "stretch": 1200, "dusuk": 300}
LOW_KEEP_DAYS = 7


def load_env(path: Path) -> None:
    """Minimal .env loader for local runs (GitHub Actions passes secrets as env vars)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


EMPTY_OK = {"kariyerkapisi"}   # filtered at the source: an empty day is normal, not a broken parser


def source_health(counts: dict, short: dict, prev_runs: list[dict]) -> list[str]:
    """Warnings for sources whose parser probably broke.

    counts: jobs found per source in this run; short: how many of them came without a usable text.
    A source is flagged when it was empty in this run and in the previous run that tried it, or when
    (except LinkedIn, whose text is fetched later) most of its jobs have no text."""
    out = []
    for name, n in counts.items():
        if name in EMPTY_OK:
            continue
        if n == 0:
            prev = next((r["sources"][name] for r in reversed(prev_runs) if name in (r.get("sources") or {})), None)
            if prev == 0:
                out.append(f"{name} kaynağı üst üste 2 taramadır boş (site yapısı değişmiş olabilir)")
        elif name != "linkedin" and n >= 5 and short.get(name, 0) / n > 0.8:
            out.append(f"{name}: ilanların çoğunun metni okunamadı (detay sayfası yapısı değişmiş olabilir)")
    return out


def company_rules(cfg: dict) -> list[dict]:
    """Target companies from config + filters.boost_companies (treated as priority targets)."""
    rules = [c for c in cfg.get("companies", []) if c.get("match")]
    for name in (cfg.get("filters") or {}).get("boost_companies") or []:
        if _norm(name):
            rules.append({"name": name, "match": r"\b" + re.escape(_norm(name)) + r"\b", "priority": True})
    return rules


def tag_companies(jobs, cfg: dict) -> None:
    """Mark ads from the user's target companies (priority ones are sorted higher on the site)."""
    comps = [(c, re.compile(c["match"])) for c in company_rules(cfg)]
    for j in jobs:
        name = _norm(j.company)
        hit = next((c for c, rx in comps if rx.search(name)), None)
        j.target = hit["name"] if hit else ""


def companies_panel(jobs, cfg: dict) -> list[dict]:
    rows = []
    for c in cfg.get("companies", []):
        mine = [j for j in jobs if j.target == c["name"] and not j.closed]
        good = [j for j in mine if j.category in ("dogrudan", "uygun", "stretch")]
        rows.append({"name": c["name"], "careers_url": c.get("careers_url", ""), "priority": bool(c.get("priority")),
                     "open": len(mine), "fit": len(good)})
    return sorted(rows, key=lambda r: (-r["fit"], -r["open"], r["name"]))


def skill_gaps(jobs, days: int = 30, learning: dict | None = None) -> list[dict]:
    """Which missing tools the promising ads of the last `days` ask for most (the user's learning roadmap)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    pool = [j for j in jobs if j.category in ("dogrudan", "uygun", "stretch") and j.first_seen >= cutoff]
    label_key = {lbl: key for key, (lbl, _) in match.SKILLS.items()}
    counts: dict[str, int] = {}
    for j in pool:
        for g in set(j.gaps):
            counts[g] = counts.get(g, 0) + 1
    rows = []
    for label, n in sorted(counts.items(), key=lambda kv: -kv[1])[:12]:
        key = label_key.get(label, "")
        rows.append({"label": label, "key": key, "count": n, "share": round(n / len(pool), 3) if pool else 0,
                     "resources": (learning or {}).get(key, [])})
    return rows


GOOD = ("dogrudan", "uygun", "stretch")


def weekly_trend(runs: list[dict], weeks: int = 8) -> list[dict]:
    """New relevant ads per ISO week (Monday date), by category, from the run log."""
    by_week: dict[str, dict] = {}
    for r in runs:
        try:
            d = datetime.fromisoformat(r["date"]).date()
        except (KeyError, ValueError):
            continue
        monday = (d - timedelta(days=d.weekday())).isoformat()
        w = by_week.setdefault(monday, {"week": monday, "runs": 0})
        w["runs"] += 1
        for cat, n in (r.get("by_category") or {}).items():
            w[cat] = w.get(cat, 0) + n
    return [by_week[k] for k in sorted(by_week)[-weeks:]]


def _city(loc: str) -> str:
    c = (loc or "").split(",")[0].strip()
    c = re.sub(r"^(Greater|Metropolitan)\s+|\s+(Area|Metropolitan Area|Region|Bölgesi)$", "", c, flags=re.I).strip()
    return c or "-"


def top_counts(jobs, key, n: int = 10) -> list[list]:
    counts: dict[str, int] = {}
    for j in jobs:
        if j.category in GOOD and not j.closed:
            k = key(j)
            if k and k != "-":
                counts[k] = counts.get(k, 0) + 1
    return [[k, v] for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def export_site(store: Store, out: Path, keep_days: int, stats: dict, cfg: dict | None = None) -> None:
    low_cutoff = (datetime.now(timezone.utc) - timedelta(days=LOW_KEEP_DAYS)).isoformat()
    priority = {c["name"] for c in company_rules(cfg or {}) if c.get("priority")}
    cv_file = (cfg or {}).get("profile", {}).get("cv_file")
    cv_text = (ROOT / cv_file).read_text(encoding="utf-8") if cv_file and (ROOT / cv_file).exists() else ""
    profile = match.Profile.from_config((cfg or {}).get("profile"))
    today = datetime.now(timezone.utc).date().isoformat()
    jobs = []
    for j in store.jobs.values():
        if j.category == "dusuk" and j.first_seen < low_cutoff:
            continue
        d = j.to_dict()
        d.pop("extra", None)
        d["employment"] = j.extra.get("Employment type", "")
        d["deadline"] = j.extra.get("deadline", "")
        if d["deadline"] and d["deadline"] < today:
            d["closed"] = True             # application deadline passed
        d["applicants"] = j.extra.get("applicants", "")
        d["permit"] = j.permit or match.permit_status(j)   # ads stored before the field existed
        d["apply_kind"] = match.apply_kind(j.url) if j.source != "linkedin" or j.extra.get("site_id") else ""
        # how to apply: "easy" (LinkedIn Easy Apply), "offsite" (LinkedIn -> company site), "site" (company site)
        d["apply"] = ("site" if j.extra.get("site_id") else j.extra.get("apply", "")) if j.source == "linkedin" else ("" if j.source == "manual" else "site")
        d["target_priority"] = j.target in priority
        if cv_text and j.category in ("dogrudan", "uygun", "stretch", "belirsiz"):
            d["cv_missing"] = match.cv_missing_keywords(j, cv_text, profile.skills)
        if j.category in ("dogrudan", "uygun", "stretch", "belirsiz"):
            # which CV to send (language + design/production variant); "folder" = where the daily job puts it
            fit = uygunluk.assess(j)
            d["fit"] = {"s": fit["sinif"], "engel": fit["engel"], "risk": fit["risk"], "sart": fit["sartlar"]}
            d["kol"], d["kariyer"] = kariyer.ARMS[kariyer.arm(j)], kariyer.score(j, d["target_priority"])
            d["cv"] = {**cvgen.pick(j), **({"folder": cvgen.ad_folder(j)} if j.category in cvgen.AUTO_CATEGORIES else {})}
        d["description"] = (j.description or "")[: DESC_LEN.get(j.category, 300)]
        jobs.append(d)
    jobs.sort(key=lambda d: (d["first_seen"][:10], -match.CATEGORY_ORDER.get(d["category"], 9), d["score"] or 0), reverse=True)
    insights = {"skill_gaps": skill_gaps(store.jobs.values(), learning=(cfg or {}).get("learning", {})),
                "companies": companies_panel(store.jobs.values(), cfg or {}),
                "profile_skills": sorted((cfg or {}).get("profile", {}).get("skills", [])),
                "weekly": weekly_trend(store.runs),
                "top_companies": top_counts(store.jobs.values(), lambda j: j.target or j.company),
                "top_cities": top_counts(store.jobs.values(), lambda j: _city(j.location))}
    payload = {"generated_at": now_iso(), "last_run": stats, "runs": store.runs[-14:], "insights": insights, "jobs": jobs}
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export_profile(cfg: dict) -> None:
    """Write site/profile.json: CV + letter instructions for the site's "Ön yazı" prompt."""
    from .llm import LETTER_INSTRUCTIONS, profile_block
    cv_text = (ROOT / cfg["profile"]["cv_file"]).read_text(encoding="utf-8")
    data = {"instructions": LETTER_INSTRUCTIONS, "profile": profile_block(cv_text, cfg["profile"].get("preferences", ""))}
    (ROOT / "site" / "profile.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _by_category(jobs) -> dict:
    c = Counter(j.category for j in jobs)
    return {k: c.get(k, 0) for k in match.CATEGORY_ORDER}


def claude_candidates(jobs: list[Job], limit: int) -> list[Job]:
    """Where the rules are least sure: title-only ads, then ads whose experience or education
    requirement was not found (low-fit ads are left alone). Best rule category first."""
    def unsure(j: Job) -> bool:
        if j.category == "belirsiz":
            return True
        return j.category != "dusuk" and ((j.experience or {}).get("fit") in (None, "", "belirtilmemis")
                                          or (j.education or {}).get("level") in (None, "", "belirtilmemis"))
    pool = [j for j in jobs if unsure(j)]
    pool.sort(key=lambda j: (j.category != "belirsiz", match.CATEGORY_ORDER.get(j.category, 9), -(j.score or 0)))
    return pool[:limit]


def refine_with_claude(jobs: list[Job], cfg: dict, stats: dict, args) -> None:
    """Optional: Claude re-evaluates the jobs the rules are unsure about and writes cover letters."""
    sc = cfg["scoring"]
    if args.no_llm or not os.environ.get("ANTHROPIC_API_KEY") or not jobs:
        log.info("ANTHROPIC_API_KEY not set (or --no-llm): rule-based matching only")
        return
    from .llm import Scorer
    cv_text = (ROOT / cfg["profile"]["cv_file"]).read_text(encoding="utf-8")
    scorer = Scorer(sc, cv_text, cfg["profile"].get("preferences", ""))
    ranked = sorted(jobs, key=lambda j: (match.CATEGORY_ORDER[j.category], -(j.score or 0)))
    scorer.score(claude_candidates(jobs, int(sc.get("max_llm_jobs", 40))))
    stats["scored"] = sum(1 for j in jobs if j.scored_by == "claude")
    best = [j for j in ranked if j.scored_by == "claude" and j.category == "dogrudan"][: int(sc.get("letters_per_day", 0))]
    for j in best:
        scorer.write_letter(j)
    stats["letters"] = sum(1 for j in best if j.letter)
    stats["cost_usd"] = round(scorer.cost_usd(), 4)
    stats["tokens"] = scorer.usage


ANSWER_KEY = ROOT / "data" / "cevap_anahtari.json"
LABELS = ("dogrudan", "uygun", "stretch", "dusuk")


def answer_key_template(jobs, per_category: int = 10) -> list[dict]:
    """A stratified sample of stored ads with full text for hand labelling; `dogru` is left for the user.
    The whole ad is kept so the key still works after the ad is pruned from data/jobs.json."""
    rows = []
    for cat in LABELS:
        pool = sorted((j for j in jobs if j.category == cat and len(j.description) >= match.SHORT_TEXT), key=lambda j: j.id)
        step = max(1, len(pool) // per_category)
        rows += [{"dogru": "", "kural": cat, "ilan": j.to_dict()} for j in pool[::step][:per_category]]
    return rows


def compare_labels(labels: list[dict], predicted: dict[str, str]) -> dict:
    """Predicted categories against the hand labels (rows without a valid label are skipped)."""
    pairs = [(r["dogru"], predicted[r["ilan"]["id"]]) for r in labels
             if r.get("dogru") in LABELS and r["ilan"]["id"] in predicted]
    confusion = Counter(pairs)
    exact = sum(n for (a, b), n in confusion.items() if a == b)
    near = sum(n for (a, b), n in confusion.items() if abs(match.CATEGORY_ORDER[a] - match.CATEGORY_ORDER[b]) <= 1)
    return {"n": len(pairs), "exact": exact, "near": near, "confusion": confusion}


def _print_result(name: str, res: dict) -> None:
    n = res["n"]
    print(f"\n{name}: {res['exact']}/{n} doğru (%{100 * res['exact'] / n:.0f}), "
          f"bir kategori kayıklar dahil %{100 * res['near'] / n:.0f}")
    cols = LABELS + ("belirsiz",)
    print("  doğru \\ tahmin " + "".join(f"{c[:8]:>9}" for c in cols))
    for a in LABELS:
        print(f"  {a:15s}" + "".join(f"{res['confusion'].get((a, b), 0):>9}" for b in cols))


def rule_predictions(cfg: dict, labels: list[dict]) -> tuple[list, match.Profile]:
    """The labelled ads as the daily run would class them."""
    profile = match.Profile.from_config(cfg.get("profile"), cfg.get("filters"))
    jobs = [match.analyze(Job.from_dict(r["ilan"]), profile) for r in labels if r.get("dogru") in LABELS]
    for j in jobs:      # an ad the relevance gate drops is never shown, which counts as "dusuk"
        if not match.is_relevant(j, profile):
            j.category = "dusuk"
    return jobs, profile


def evaluate(args) -> int:
    """Measure the rules (with --llm also rules + Claude, as in the daily run) against the hand-labelled ads."""
    cfg = load_config()
    if not ANSWER_KEY.exists():
        rows = answer_key_template(Store(ROOT / "data").jobs.values())
        ANSWER_KEY.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(rows)} ilanlık şablon yazıldı: {ANSWER_KEY.relative_to(ROOT)}\n"
              f"Her satırın \"dogru\" alanına {' / '.join(LABELS)} yaz (emin olmadıklarını boş bırak), "
              "sonra komutu tekrar çalıştır.")
        return 0
    labels = json.loads(ANSWER_KEY.read_text(encoding="utf-8"))
    jobs, profile = rule_predictions(cfg, labels)
    if not jobs:
        print(f"{ANSWER_KEY.relative_to(ROOT)} içinde etiketli satır yok: \"dogru\" alanlarını doldur.")
        return 1
    predicted = {j.id: j.category for j in jobs}
    _print_result("Kural", compare_labels(labels, predicted))
    for part, name in (("gelistirme", "geliştirme"), ("test", "kilitli test")):
        rows = [r for r in labels if deney.split(r["ilan"]["company"]) == part]
        res = compare_labels(rows, predicted)
        if res["n"]:
            print(f"  {name} şirketleri: {res['exact']}/{res['n']}")
    if args.llm:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("\n--llm için ANTHROPIC_API_KEY gerekli (.env ya da ortam değişkeni).")
            return 1
        from .llm import Scorer
        sc = cfg["scoring"]
        cv_text = (ROOT / cfg["profile"]["cv_file"]).read_text(encoding="utf-8")
        scorer = Scorer(sc, cv_text, cfg["profile"].get("preferences", ""))
        unsure = claude_candidates(jobs, len(jobs))
        scorer.score(unsure)
        _print_result(f"Kural + {scorer.model} ({len(unsure)} belirsiz ilan Claude'a gitti)",
                      compare_labels(labels, {j.id: j.category for j in jobs}))
        print(f"  maliyet: ${scorer.cost_usd():.4f}")
    by_id = {r["ilan"]["id"]: r["dogru"] for r in labels}
    wrong = [j for j in jobs if j.category != by_id[j.id] and deney.split(j.company) != "test"]
    if wrong:
        print("\nYanlış sınıflananlar:")
        for j in wrong[:20]:
            print(f"  {by_id[j.id]:>8} -> {j.category:8s} [{j.scored_by}] {j.title[:50]} - {j.company[:25]}")
    return 0


RATE_LIMIT_STOP = 3  # consecutive 429 answers from LinkedIn -> stop fetching details for today


def enrich_queue(jobs: list[Job], fetcher: Fetcher, stats: dict) -> int:
    """Fetch LinkedIn detail pages in order until done or rate limited. Returns how many got text."""
    got = 0
    for j in jobs:
        if fetcher.rate_limited_streak >= RATE_LIMIT_STOP:
            if not stats.get("enrich_blocked"):
                log.warning("LinkedIn keeps answering 429 - stopping detail fetches for today")
            stats["enrich_blocked"] = True
            break
        linkedin.enrich(j, fetcher)
        j.extra["checked_at"] = now_iso()
        got += len(j.description) >= match.SHORT_TEXT
    return got


def recheck_open(store: Store, fetcher: Fetcher, cfg: dict, stats: dict) -> None:
    """Re-open the detail page of promising older ads to spot closed ones (and refresh applicant counts)."""
    mcfg = cfg.get("match", {})
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(mcfg.get("recheck_after_days", 5)))).isoformat()
    todo = sorted((j for j in store.jobs.values()
                   if j.source == "linkedin" and not j.closed and j.first_seen < cutoff
                   and j.category in ("dogrudan", "uygun", "stretch")),
                  key=lambda j: j.extra.get("checked_at", ""))[: int(mcfg.get("recheck_limit", 40))]
    before = sum(j.closed for j in todo)
    enrich_queue(todo, fetcher, stats)
    stats["rechecked"] = len(todo)
    stats["closed_found"] = sum(j.closed for j in todo) - before


def update_query_stats(path: Path, new_jobs: list[Job], kept: list[Job]) -> None:
    """Cumulative per-query yield: how many new ads a LinkedIn query brought and how many were a fit."""
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    good = {j.id for j in kept if j.category in ("dogrudan", "uygun", "stretch")}
    for j in new_jobs:
        q = j.extra.get("query")
        if not q:
            continue
        key = f"{q} @ {j.extra.get('query_location', '')}"
        row = data.setdefault(key, {"total": 0, "good": 0})
        row["total"] += 1
        row["good"] += j.id in good
    for row in data.values():
        row["yield"] = round(row["good"] / row["total"], 2) if row["total"] else 0
    path.write_text(json.dumps(dict(sorted(data.items(), key=lambda kv: -kv[1]["total"])), ensure_ascii=False, indent=1),
                    encoding="utf-8")


def link_to_site(old: Job, site: Job) -> None:
    """The company's own page of an ad we know from LinkedIn: apply there. The id stays, the user's notes hang on it."""
    old.url = site.url
    old.extra["site_id"] = site.id
    if len(site.description) > len(old.description):
        old.description = site.description


def same_ad(a: Job, b: Job) -> bool:
    """Same position at the same employer in the same place."""
    words = lambda s: set(_norm(s).split()) - {"turkiye", "turkey", "tr"}   # noqa: E731
    x, y = sorted((defter.company_key(a.company), defter.company_key(b.company)), key=len)
    return (_norm(a.title) == _norm(b.title) and bool(x) and (x == y or y.startswith(x + " "))      # "ZF" / "ZF Group"
            and (not words(a.location) or not words(b.location) or bool(words(a.location) & words(b.location))))


def split_new(store: Store, fresh: list[Job], now: str) -> tuple[list[Job], set[str]]:
    """Return (jobs to process, ids of company ads that came back).

    An ad already on the site gets last_seen refreshed so it is not pruned while still listed.
    Company career sources (everything except LinkedIn) list all open ads every day, so an ad
    that is no longer on the site but still listed was pruned by age earlier: it is processed
    again instead of being skipped as "seen". Re-checking is cheap (the text comes with the
    listing) and the relevance gate drops the irrelevant ones again."""
    new_jobs: list[Job] = []
    returning: set[str] = set()
    batch_keys: set[str] = set()
    live_keys = {x.dedupe_key for x in store.jobs.values()}  # same role already on the site via another source
    by_title: dict[str, list[Job]] = {}
    for x in store.jobs.values():
        if x.source == "linkedin" and not x.closed:
            by_title.setdefault(_norm(x.title), []).append(x)
    # company sites first: when both have the same new ad, the company's version is kept
    for j in sorted(fresh, key=lambda j: j.source == "linkedin"):
        old = store.jobs.get(j.id)
        if old is None:
            twins = by_title.get(_norm(j.title), []) if j.source != "linkedin" else [n for n in new_jobs if n.source != "linkedin"]
            twin = next((x for x in twins if same_ad(x, j)), None)
            if twin is not None:
                if j.source != "linkedin":
                    link_to_site(twin, j)
                    twin.last_seen = now
                continue
        if old is not None:
            old.last_seen = now
            continue
        is_new = store.is_new(j)
        comes_back = not is_new and j.source != "linkedin" and j.dedupe_key not in live_keys
        if (is_new or comes_back) and j.dedupe_key not in batch_keys:
            batch_keys.add(j.dedupe_key)
            j.first_seen = j.last_seen = now
            new_jobs.append(j)
            if comes_back:
                returning.add(j.id)
    return new_jobs, returning


# Sources that list every open ad of the company each day: an ad missing from today's list is closed.
# (LinkedIn, Euraxess and job boards return search results, so a missing ad proves nothing there.)
FULL_LIST_SOURCES = {"greenhouse", "smartrecruiters", "workday", "lever", "ashby", "hrpeak", "baykar",
                     "tusas", "successfactors"}


def close_unlisted(store: Store, fresh: list[Job], fetched: dict[str, int]) -> int:
    """Mark ads of full-list sources closed when the source worked today but no longer lists them.

    "Worked" is judged per (source, company): a multi-tenant source (Workday, Greenhouse...) can lose
    one tenant to a 429 while the others answer, and that must not close the failed tenant's ads.
    An ad that is listed again after being closed is reopened (only these sources set `closed` by listing)."""
    listed = {j.id for j in fresh}
    worked = {s for s in FULL_LIST_SOURCES if fetched.get(s, 0) > 0}
    worked_companies = {(j.source, j.company) for j in fresh if j.source in worked}
    n = reopened = 0
    for j in store.jobs.values():
        if j.source not in worked:
            continue
        if j.id in listed:
            if j.closed:
                j.closed = False
                reopened += 1
        elif not j.closed and (j.source, j.company) in worked_companies:
            j.closed = True
            n += 1
    if reopened:
        log.info("reopened %d ads that are listed again", reopened)
    return n


def run(args) -> int:
    cfg = load_config()
    profile = match.Profile.from_config(cfg.get("profile"), cfg.get("filters"))
    store = Store(ROOT / "data")
    started = time.time()
    stats = {"date": datetime.now(timezone.utc).date().isoformat(), "fetched": 0, "new": 0, "relevant": 0,
             "dropped": 0, "enriched": 0, "scored": 0, "letters": 0, "by_category": {}, "sources": {},
             "failed_sources": [], "cost_usd": 0.0}

    # 1. fetch --------------------------------------------------------------------------
    fresh: list[Job] = []
    short: dict[str, int] = {}
    if args.hours:  # e.g. first run: look back further than the daily 24 hours
        cfg["search"]["linkedin"]["hours"] = args.hours
    for name, fetch_source in SOURCES.items():
        scfg = cfg["search"].get(name, {})
        if not scfg.get("enabled", False) or (args.only and name != args.only):
            continue
        if not politika.allowed(name, "ilan_okuma"):
            log.warning("source %s skipped: platformlar.yaml does not allow it", name)
            continue
        fetcher = Fetcher(delay=float(scfg.get("delay_seconds", 2)))
        try:
            found = fetch_source(scfg, fetcher)
        except Exception as exc:  # one broken source must not stop the others
            log.exception("source %s failed: %s", name, exc)
            found = []
        stats["sources"][name] = len(found)
        short[name] = sum(len(j.description or "") < 50 for j in found)
        if not found and name not in EMPTY_OK:
            stats["failed_sources"].append(name)
        fresh.extend(found)
    stats["fetched"] = len(fresh)
    stats["health"] = source_health(stats["sources"], short, store.runs)

    # 2. dedupe -------------------------------------------------------------------------
    new_jobs, returning = split_new(store, fresh, now_iso())
    stats["new"] = len(new_jobs) - len(returning)
    stats["returned"] = len(returning)
    stats["closed_unlisted"] = close_unlisted(store, fresh, stats["sources"])

    # 3. relevance gate: drop only jobs that are clearly not for a mechanical engineer ---------
    # Generic titles without a domain signal and without text yet are "pending": decided after step 4.
    relevant, dropped_log, pending = [], [], set()
    for j in new_jobs:
        keep, why = match.relevance(j, profile, allow_pending=True)
        if keep:
            relevant.append(j)
            if why == "pending":
                pending.add(j.id)
        else:
            store.dedupe.update((j.dedupe_key, j.id))
            if j.id not in returning:  # a re-checked company ad dropped again is not news
                dropped_log.append({"title": j.title, "company": j.company, "location": j.location, "url": j.url, "reason": why})
    stats["dropped"] = len(dropped_log)
    log.info("%d fetched, %d new, %d relevant (%d pending full text)", len(fresh), len(new_jobs), len(relevant), len(pending))

    # 4. fetch full text for LinkedIn ads: pending decisions first, then the most promising titles,
    #    then ads from the last days whose text is still missing (backfill) ---------------------
    mcfg = cfg.get("match", {})
    li_fetcher = Fetcher(delay=float(cfg["search"]["linkedin"].get("delay_seconds", 6)), retries=2)
    limit = int(mcfg.get("enrich_limit", 250))
    queue = sorted((j for j in relevant if j.source == "linkedin" and len(j.description) < match.SHORT_TEXT),
                   key=lambda j: match.quick_rank(j) + (25 if j.id in pending else 0), reverse=True)[:limit]
    back_cutoff = (datetime.now(timezone.utc) - timedelta(days=int(mcfg.get("backfill_days", 7)))).isoformat()
    backfill = sorted((j for j in store.jobs.values()
                       if j.source == "linkedin" and len(j.description) < match.SHORT_TEXT
                       and j.first_seen >= back_cutoff and not j.closed),
                      key=match.quick_rank, reverse=True)[: max(0, limit - len(queue))]
    if args.only and args.only != "linkedin":   # single-source debug run: leave LinkedIn alone
        queue, backfill = [], []
    stats["enriched"] = enrich_queue(queue, li_fetcher, stats)
    stats["backfilled"] = enrich_queue(backfill, li_fetcher, stats)
    for j in backfill:  # re-classify stored ads that now have their text
        if len(j.description) >= match.SHORT_TEXT:
            keep, _ = match.relevance(j, profile)
            if keep:
                match.analyze(j, profile)
            else:
                store.dedupe.update((j.dedupe_key, j.id))
                del store.jobs[j.id]

    # 5. re-check the gate with the full text, then rule-based matching for every relevant job ------
    #    (pending jobs whose text could not be fetched are kept and marked "title only")
    kept = []
    for j in relevant:
        keep, why = match.relevance(j, profile, allow_pending=True)
        if keep and why == "pending" and not match.keep_without_text(j):
            keep, why = False, "Genel başlık, ilan metni alınamadı"
        if not keep:
            store.dedupe.update((j.dedupe_key, j.id))
            stats["dropped"] += 1
            dropped_log.append({"title": j.title, "company": j.company, "location": j.location, "url": j.url,
                                "reason": why + " (tam metinden)"})
            continue
        kept.append(match.analyze(j, profile))
    stats["relevant"] = len(kept)

    tag_companies(kept, cfg)

    # 6. optional Claude refinement + cover letters ---------------------------------------
    refine_with_claude(kept, cfg, stats, args)
    stats["by_category"] = _by_category(kept)

    # 7. persist (+ closed-ad check on older promising ads) -----------------------------------
    for j in kept:
        store.add(j)
    if not args.only or args.only == "linkedin":
        recheck_open(store, li_fetcher, cfg, stats)
    store.prune(int(cfg["site"]["keep_days"]))
    stats["seconds"] = round(time.time() - started)
    store.runs.append(stats)
    if not args.dry:
        store.save()
        export_site(store, ROOT / "site", int(cfg["site"]["keep_days"]), stats, cfg)
        export_profile(cfg)
        update_query_stats(ROOT / "data" / "query_stats.json", new_jobs, kept)
        # transparency: what the relevance gate removed in this run (to tune the rules)
        (ROOT / "data" / "dropped_last.json").write_text(
            json.dumps(sorted(dropped_log, key=lambda d: d["reason"])[:400], ensure_ascii=False, indent=1), encoding="utf-8")

    # 8. notify -------------------------------------------------------------------------
    if cfg["notify"].get("telegram") and not args.no_notify and not args.dry:
        notify.send(notify.build_message(kept, stats, os.environ.get("SITE_URL", ""), cfg["notify"]))

    log.info("done: %s", json.dumps({k: v for k, v in stats.items() if k != "tokens"}, ensure_ascii=False))
    return 0


def rebuild(args) -> int:
    """Re-run the rule-based matcher on stored jobs (after changing rules or the profile)."""
    cfg = load_config()
    profile = match.Profile.from_config(cfg.get("profile"), cfg.get("filters"))
    store = Store(ROOT / "data")
    dropped = 0
    for key, j in list(store.jobs.items()):
        if j.source == "linkedin":
            linkedin.normalize_criteria(j.extra)
        keep, why = match.relevance(j, profile, allow_pending=True)
        if not keep or (why == "pending" and not match.keep_without_text(j)):
            store.dedupe.update((j.dedupe_key, key))
            del store.jobs[key]
            dropped += 1
            continue
        letter = j.letter
        claude = j.scored_by == "claude"
        if not claude or args.force:
            match.analyze(j, profile)
        j.letter = letter
    tag_companies(store.jobs.values(), cfg)
    stats = dict(store.runs[-1]) if store.runs else {"date": datetime.now(timezone.utc).date().isoformat()}
    stats["by_category"] = _by_category(store.jobs.values())
    store.save()
    export_site(store, ROOT / "site", int(cfg["site"]["keep_days"]), stats, cfg)
    export_profile(cfg)
    log.info("rebuilt %d jobs (%d dropped): %s", len(store.jobs), dropped, stats["by_category"])
    return 0


def sample_config(name: str, scfg: dict) -> dict:
    """A copy of a source config shrunk to a few requests (for `radar health`)."""
    s = json.loads(json.dumps(scfg))
    for key in ("detail_limit", "limit") if name not in EMPTY_OK else ():
        if key in s:
            s[key] = min(int(s[key]), 3)
    if "pages" in s:
        s["pages"] = 1
    for key in ("queries", "tenants", "portals", "companies", "boards"):
        if isinstance(s.get(key), list):
            s[key] = s[key][:1]
    if name == "linkedin":
        for q in s.get("queries", []):
            q["pages"] = 1
    return s


def health(args) -> int:
    cfg = load_config()
    rows = []
    for name, fetch_source in SOURCES.items():
        scfg = cfg["search"].get(name, {})
        if not scfg.get("enabled", False) or not politika.allowed(name, "ilan_okuma"):
            continue
        t0 = time.time()
        try:
            found = fetch_source(sample_config(name, scfg), Fetcher(delay=float(scfg.get("delay_seconds", 2)), retries=1))
            err = ""
        except Exception as exc:
            found, err = [], f"{type(exc).__name__}: {exc}"[:80]
        texts = sum(len(j.description or "") >= 200 for j in found)
        sample = found[0] if found else None
        ok = (bool(found) and (name == "linkedin" or texts > 0)) or (name in EMPTY_OK and not err)
        rows.append((name, ok))
        print(f"{'OK ' if ok else 'BOZUK'} {name:16s} {len(found):3d} ilan, {texts:3d} metinli, {time.time() - t0:5.0f} sn"
              + (f"  | örnek: {sample.title[:45]} - {sample.company[:25]} - {sample.location[:25]}" if sample else "")
              + (f"  | hata: {err}" if err else ""))
    bad = [n for n, ok in rows if not ok]
    print("Hepsi çalışıyor." if not bad else f"Kontrol edilmesi gereken: {', '.join(bad)} (tests/fixtures güncellenip parser düzeltilmeli)")
    return 1 if bad else 0


def show_fit(query: str) -> int:
    hits = cvgen.find_jobs(Store(ROOT / "data").jobs, query)
    if len(hits) != 1:
        print("İlan bulunamadı." if not hits else f"{len(hits)} ilan eşleşti, kimliğiyle tekrar dene:")
        for j in hits[:15]:
            print(f"  {j.id}  {j.title[:60]} - {j.company[:30]}")
        return 1
    j, mark = hits[0], {"var": "✓", "aktarilabilir": "~", "yok": "✗"}
    f = uygunluk.assess(j)
    print(f"{j.title} - {j.company}\nSınıf {f['sinif']}: {uygunluk.LABEL[f['sinif']]}   CV: {cvgen.label(cvgen.pick(j))}")
    k = kariyer.score(j, j.target in {c["name"] for c in company_rules(load_config()) if c.get("priority")})
    print(f"Kol: {kariyer.ARMS[kariyer.arm(j)]}   Kariyer puanı: {k['puan'] if k['puan'] is not None else '-'} (bilginin %{k['bilgi']}'i var)")
    for title, key in (("Engel", "engel"), ("Risk", "risk"), ("Neden", "neden")):
        for x in f[key]:
            print(f"  {title}: {x}")
    for r in f["sartlar"]:
        via = f" (dayanak: {', '.join(r['dayanak'])})" if r.get("dayanak") else ""
        print(f"  {mark[r['durum']]} {r['sart']} [{r['onem']}]{via}")
    people = recruiters(j.company)
    print("Kişiler:" if people else "Kişiler: listede yok, LinkedIn'de şirket adı + 'recruiter' ara")
    for k in people:
        print(f"  {k.get('ad', '')} - {k.get('unvan', '')} {k.get('linkedin', '')}{'' if k.get('dogrulandi', True) else ' (doğrulanmadı)'}")
    print(f"İlan: {j.url}\nOnaylamak için: python -m radar onayla {j.id}")
    return 0


def recruiters(company: str) -> list[dict]:
    """Known contacts at the employer, from the hand-made list behind the "İşe alımcılar" tab."""
    data = json.loads((ROOT / "site" / "isealimci.json").read_text(encoding="utf-8"))
    for c in data["companies"]:
        if re.search(c["match"], company, re.I):
            return c.get("kisiler") or []
    return []


def record_applied(path: Path, ids: list[str], when: datetime, followup_days: int = 7) -> int:
    """Append submitted applications to a tracker file in the site's backup format (site/js/merge.js),
    so one "Yedek yükle" marks them all as "Başvuruldu". The file is private (cv/ozel/)."""
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"entries": {}, "manual": {}, "companies": {}}
    day = when.date().isoformat()
    stamp = when.replace(microsecond=0).isoformat()
    for jid in ids:
        state["entries"][jid] = {"stage": "basvuruldu", "applied_at": day,
                                 "followup_at": (when + timedelta(days=followup_days)).date().isoformat(),
                                 "history": [{"stage": "basvuruldu", "at": day}], "updated": stamp}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    log_applications(path.with_name("defter.json"), ids, day)
    return len(ids)


def log_applications(path: Path, ids: list[str], day: str) -> None:
    """The same applications in the ledger, with what was known at submission time."""
    jobs = Store(ROOT / "data").jobs
    content = cvgen.load_private() if (cvgen.PRIVATE / "cv.yaml").exists() else None
    new = []
    for jid in ids:
        j = jobs.get(jid)
        if j:
            new.append({"tarih": day, "tur": "basvuru", "sirket": j.company, "pozisyon": j.title, "ilan": jid,
                        "ulke": "Türkiye" if j.loc_tier <= 3 else j.loc_label, "kanal": "şirket sitesi", "kaynak": f"radar:{jid}",
                        "sinif": uygunluk.assess(j)["sinif"], "cv": cvgen.cv_version(content, j) if content else ""})
    events = defter.load(path)
    if defter.add(events, new):
        defter.save(events, path)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="radar", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--no-llm", action="store_true", help="rule-based matching only")
    r.add_argument("--no-notify", action="store_true", help="do not send Telegram")
    r.add_argument("--dry", action="store_true", help="do not write data/ or site/")
    r.add_argument("--only", choices=list(SOURCES), help="run a single source")
    r.add_argument("--hours", type=int, help="LinkedIn look-back window (default from config, e.g. 168 for a first run)")
    b = sub.add_parser("rebuild", help="re-classify stored jobs with the current rules")
    b.add_argument("--force", action="store_true", help="also overwrite Claude assessments with the rules")
    sub.add_parser("profile", help="regenerate site/profile.json from cv/cv.md + config.yaml")
    sub.add_parser("recheck", help="only check older promising LinkedIn ads for 'no longer accepting applications'")
    sub.add_parser("health", help="try every enabled source on a small live sample; writes nothing")
    e = sub.add_parser("eval", help="measure the matcher against data/cevap_anahtari.json (writes a template first)")
    e.add_argument("--llm", action="store_true", help="also run Claude on the unsure ads, as the daily run does (API cost)")
    c = sub.add_parser("cv", help="one-page CV (Word + PDF) tailored to an ad, from the private cv/ozel/cv.yaml")
    c.add_argument("ilan", nargs="?", help="ad id (linkedin:123), LinkedIn URL or a word from the title/company")
    c.add_argument("--yeni", action="store_true", help="every new 'doğrudan/uygun' ad of the last --gun days")
    c.add_argument("--gun", type=int, default=1, help="look-back for --yeni (days, default 1)")
    c.add_argument("--sakla", type=int, default=14, help="with --yeni: delete generated date folders older than this (days)")
    c.add_argument("--temel", action="store_true", help="the base CVs (tr/en x every variant), not tied to an ad")
    c.add_argument("--dil", choices=["tr", "en"], help="override the CV language")
    c.add_argument("--tur", choices=["tasarim", "uretim", "cae", "arge"], help="override the CV variant")
    c.add_argument("--no-pdf", action="store_true", help="Word file only (no PDF export)")
    c.add_argument("--ac", action="store_true", help="open the output folder in Explorer afterwards")
    a = sub.add_parser("basvurdum", help="record submitted applications in cv/ozel/basvuru_kaydi.json "
                                          "(import it on the site: Settings > Yedek yükle)")
    a.add_argument("ids", nargs="+", help="ad ids, e.g. linkedin:123 smartrecruiters:Bosch-1")
    d = sub.add_parser("defter", help="application ledger and KPI (private file cv/ozel/defter.json)")
    d.add_argument("--liste", action="store_true", help="one line per application")
    d.add_argument("--csv", help="export to this file")
    d.add_argument("--vazgec", metavar="NO", help="the user withdrew: close it without counting it as a rejection")
    d.add_argument("--sil", metavar="NO", help="delete one application by its number, or 'hepsi'")
    sl = sub.add_parser("sirketlink", help="company page of a LinkedIn ad: list, or check and remember one")
    sl.add_argument("ilan", nargs="?", help="ad id (linkedin:123)")
    sl.add_argument("url", nargs="?")
    gm = sub.add_parser("gecmis", help="analysis of past applications and the ads behind them")
    gm.add_argument("--topla", action="store_true", help="recover ad texts from git history")
    gm.add_argument("--mail", nargs=2, metavar=("BAS", "SON"), help="read application mails of a period")
    gm.add_argument("--ekle", action="store_true", help="add what --mail found to the ledger (backs it up first)")
    u = sub.add_parser("uygunluk", help="fit class, blockers and requirement table of one ad")
    u.add_argument("ilan", help="ad id or a word from the title/company")
    pf = sub.add_parser("portfoy", help="one-page PDF with the projects that fit one ad best")
    pf.add_argument("ilan", help="ad id or a word from the title/company")
    pf.add_argument("--liste", action="store_true", help="only show the choice")
    rp = sub.add_parser("rapor", help="weekly report")
    rp.add_argument("--gonder", action="store_true", help="also send it to Telegram")
    bc = sub.add_parser("beceri", help="missing skills by demand in the open ads, and a study plan")
    bc.add_argument("--saat", type=int, default=40, help="hours to plan")
    sub.add_parser("teklif", help="compare offers in cv/ozel/teklifler.yaml with your weights")
    pn = sub.add_parser("panel", help="one private page with what the data says (cv/ozel/panel.html)")
    pn.add_argument("--hizli", action="store_true", help="skip the what-if scenarios (they take minutes)")
    pn.add_argument("--acma", action="store_true", help="do not open the page in the browser")
    mu = sub.add_parser("mulakat", help="preparation sheet for a company that invited you")
    mu.add_argument("sirket", help="company name as in the ledger")
    k = sub.add_parser("cvkontrol", help="can the generated CVs be read, and do they claim only what cv.yaml says?")
    k.add_argument("klasor", nargs="?", help="folder (default: the base CVs)")
    cf = sub.add_parser("cvfark", help="what the generated CVs left out, added or changed against cv.yaml")
    cf.add_argument("klasor", nargs="?")
    dn = sub.add_parser("deney", help="label ads, missed ads, backtest, shadow rule, sample size")
    dn.add_argument("is_", metavar="is", choices=["etiket", "kacan", "geriye", "golge", "ornek"])
    dn.add_argument("oran", nargs="*", help="ornek: two percentages")
    dn.add_argument("--adet", type=int, default=60, help="etiket: how many ads")
    cd = sub.add_parser("cvdeney", help="blind offline comparison of CV layouts")
    cd.add_argument("is_", metavar="is", choices=["kos", "rapor", "form"])
    q = sub.add_parser("kuyruk", help="today's application queue (changes nothing)")
    q.add_argument("--sayi", type=int, default=oto.PER_RUN)
    o = sub.add_parser("oto", help="unattended applications with Claude Code (radar/oto.py)")
    o.add_argument("--sayi", type=int, default=oto.PER_RUN, help="forms per run")
    o.add_argument("--mod", choices=["doldur", "gonder"], help="only fill the queue, or only submit approved ads")
    y = sub.add_parser("onayla", help="approve ads for submission; nothing is submitted without this")
    y.add_argument("ids", nargs="*", help="ad ids (none: list the current approvals)")
    y.add_argument("--iptal", action="store_true", help="withdraw the given approvals (none given: all)")
    n = sub.add_parser("temas", help="whom to send a LinkedIn connection request; never a message")
    n.add_argument("--ice-aktar", metavar="DOSYA", help="LinkedIn Connections.csv or the site's backup .json")
    n.add_argument("--yazdim", metavar="KISI")
    n.add_argument("--istemedi", metavar="KISI", help="never suggest this person again")
    n.add_argument("--not", metavar="METIN", help="note for the record")
    v = sub.add_parser("cevaplar", help="source and date of the critical form answers")
    v.add_argument("--onayla", nargs="+", metavar="ALAN", help="confirm these values as they stand today")
    sub.add_parser("dur", help="stop mail reading, CV building and submissions on this computer")
    sub.add_parser("devam", help="undo dur")
    z = sub.add_parser("izin", help="platform permission table; page allowance for LinkedIn")
    z.add_argument("platform", nargs="?")
    z.add_argument("--al", action="store_true", help="use one page view of today's allowance (waits for the gap)")
    z.add_argument("--dur", action="store_true", help="no more page views today (login or security check appeared)")
    ak = sub.add_parser("akademik", help="site/akademik.json: check it, or merge new records into it")
    ak.add_argument("islem", choices=["denetle", "ekle", "paket"])
    ak.add_argument("dosyalar", nargs="*", help='{"items": [...]} files for "ekle", or a record id / part of its title for "paket"')
    fo = sub.add_parser("fon", help="newly funded research projects (NSF) into site/fonlar.json, weekly")
    fo.add_argument("--zorla", action="store_true", help="even if the list is less than a week old")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_env(ROOT / ".env")
    if args.cmd == "profile":
        export_profile(load_config())
        return 0
    if args.cmd == "rebuild":
        return rebuild(args)
    if args.cmd == "health":
        return health(args)
    if args.cmd == "eval":
        return evaluate(args)
    if args.cmd == "defter":
        return defter.run_cli(args)
    if args.cmd == "cvkontrol":
        return cvkontrol.run_cli(args)
    if args.cmd == "uygunluk":
        return show_fit(args.ilan)
    if args.cmd == "rapor":
        from . import haftalik
        return haftalik.run_cli(args)
    if args.cmd == "akademik":
        from . import akademik
        return akademik.run_cli(args)
    if args.cmd == "fon":
        from . import fon
        return fon.run_cli(args)
    if args.cmd == "teklif":
        from . import teklif
        return teklif.run_cli(args)
    if args.cmd == "panel":
        from . import panel
        return panel.run_cli(args)
    if args.cmd == "beceri":
        from . import beceri
        return beceri.run_cli(args)
    if args.cmd == "mulakat":
        from . import mulakat
        return mulakat.run_cli(args, Store(ROOT / "data").jobs)
    if args.cmd == "portfoy":
        from . import portfoy
        return portfoy.run_cli(args, Store(ROOT / "data").jobs)
    if args.cmd == "sirketlink":
        from . import sirket_linki
        return sirket_linki.run_cli(args, Store(ROOT / "data").jobs)
    if args.cmd == "gecmis":
        from . import gecmis
        return gecmis.run_cli(args)
    if args.cmd == "cvfark":
        from . import cvfark
        return cvfark.run_cli(args)
    if args.cmd == "deney":
        return deney.run_cli(args)
    if args.cmd == "cvdeney":
        return cvdeney.run_cli(args)
    if args.cmd == "temas":
        from . import temas
        return temas.run_cli(args)
    if args.cmd == "cevaplar":
        return cevap.run_cli(args)
    if args.cmd in ("dur", "devam"):
        return oto.run_stop(args)
    if args.cmd == "izin":
        return politika.run_cli(args)
    if args.cmd == "kuyruk":
        return oto.run_queue(args)
    if args.cmd == "onayla":
        return oto.run_approve(args)
    if args.cmd == "oto":
        return oto.run_auto(args)
    if args.cmd == "cv":
        return cvgen.run_cli(args, Store(ROOT / "data").jobs)
    if args.cmd == "basvurdum":
        path = ROOT / "cv" / "ozel" / "basvuru_kaydi.json"
        n = record_applied(path, args.ids, datetime.now(timezone.utc))
        print(f"{n} başvuru kaydedildi: {path}\nSitede Ayarlar > Yedek yükle ile bu dosyayı seç.")
        return 0
    if args.cmd == "recheck":
        cfg = load_config()
        store = Store(ROOT / "data")
        stats = dict(store.runs[-1]) if store.runs else {}
        recheck_open(store, Fetcher(delay=float(cfg["search"]["linkedin"].get("delay_seconds", 6)), retries=2), cfg, stats)
        store.save()
        export_site(store, ROOT / "site", int(cfg["site"]["keep_days"]), stats, cfg)
        log.info("rechecked %s ads, %s closed", stats.get("rechecked"), stats.get("closed_found"))
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
