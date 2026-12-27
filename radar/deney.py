"""Measuring the matcher: the labelled reference set, missed ads, past applications, shadow rules, sample sizes.

    python -m radar deney etiket [--adet 60]   # label real ads in the browser (only your labels measure accuracy)
    python -m radar deney kacan                # 15 random ads the rules rejected this week, label them the same way
    python -m radar deney geriye               # what would today's rules say about past applications?
    python -m radar deney golge                # candidate rule next to the current one, nothing changes
    python -m radar deney ornek 1 3            # applications needed per arm to see 1% become 3%
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import secrets
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import cvgen, defter, gecmis, match, uygunluk
from .models import Job
from .store import Store

ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEY = ROOT / "data" / "cevap_anahtari.json"       # public: ads and the user's own fit labels
PRIVATE = ROOT / "cv" / "ozel" / "deney"
LABELS = {"dogrudan": "Doğrudan uygun", "uygun": "Uygun", "stretch": "Zorlar", "dusuk": "Uygun değil"}
QUOTA = {"dogrudan": 22, "uygun": 16, "stretch": 14, "dusuk": 8}   # of 60; the old set is mostly "dusuk"
PER_COMPANY = 3
CONTACT = r"[\w.+-]+@[\w-]+\.[\w.-]+|(?:\+90|\b0)[\s()-]*5\d{2}[\s()-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}\b"


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def split(company: str) -> str:
    """Development or locked test set, by company, so that near copies cannot sit on both sides."""
    digest = hashlib.sha1(defter.company_key(company).encode()).hexdigest()
    return "test" if int(digest, 16) % 10 < 3 else "gelistirme"


def twin(title: str, company: str) -> tuple[str, str]:
    return defter.company_key(company), re.sub(r"\W+", " ", title.lower()).strip()


def sample(jobs: list[Job], labelled: list[dict], count: int, seed: int) -> list[Job]:
    """Ads to label: unseen, with a full text, at most PER_COMPANY each, spread over the predicted classes."""
    seen_ids = {r["ilan"]["id"] for r in labelled}
    seen = {twin(r["ilan"]["title"], r["ilan"]["company"]) for r in labelled}
    per: dict[str, int] = {}
    pool = list(jobs)
    random.Random(seed).shuffle(pool)
    room = {c: math.ceil(n * count / sum(QUOTA.values())) for c, n in QUOTA.items()}
    chosen, spare = [], []
    for j in pool:
        key, company = twin(j.title, j.company), defter.company_key(j.company)
        if j.id in seen_ids or key in seen or len(j.description) < match.SHORT_TEXT or per.get(company, 0) >= PER_COMPANY:
            continue
        seen.add(key)
        per[company] = per.get(company, 0) + 1
        if room.get(j.category, 0) > 0:
            room[j.category] -= 1
            chosen.append(j)
        else:
            spare.append(j)
    chosen = (chosen + spare)[:count]
    random.Random(seed + 1).shuffle(chosen)       # the order must not tell the prediction
    return chosen


def answer_row(job: Job, label: str, note: str, day: str) -> dict:
    ad = job.to_dict()
    ad["description"] = re.sub(CONTACT, "[iletişim]", ad.get("description") or "")
    ad["letter"] = ""
    return {"dogru": label, "kural": job.category, "ilan": ad, "not": note[:300],
            "kaynak": "kullanici", "tarih": day, "bolum": split(job.company)}


def kacan_pool(jobs: list[Job], dropped: list[dict]) -> list[dict]:
    """Everything the rules kept away from the queue: class C, D, E among open ads, and the dropped ones."""
    out = []
    for j in jobs:
        if not j.closed:
            cls = uygunluk.assess(j)["sinif"]
            if cls in ("C", "D", "E"):
                out.append({"id": j.id, "title": j.title, "company": j.company, "location": j.location,
                            "url": j.url, "description": j.description, "tur": cls})
    out += [{"id": d["url"], "title": d["title"], "company": d["company"], "location": d.get("location", ""),
             "url": d["url"], "description": "", "tur": "atildi"} for d in dropped if d.get("url")]
    return out


def missed_summary(rows: dict) -> str:
    judged = [r for r in rows.values() if r["dogru"] in LABELS]
    if not judged:
        return "Henüz etiket yok."
    missed = sum(r["dogru"] in ("dogrudan", "uygun") for r in judged)
    lo, hi = defter.wilson(missed, len(judged))
    return (f"Elenen ilanlardan {len(judged)} tanesine baktın, {missed} tanesi aslında uygundu: "
            f"%{100 * missed / len(judged):.0f} (%95 aralık %{100 * lo:.0f} - %{100 * hi:.0f})")


# --- labelling screen -------------------------------------------------------

PAGE = """<!doctype html><meta charset="utf-8"><title>İlan etiketleme</title>
<style>body{font:16px/1.5 system-ui;max-width:52rem;margin:2rem auto;padding:0 1rem}
button{font:inherit;padding:.6rem 1rem;margin:.2rem;cursor:pointer}pre{white-space:pre-wrap;font:inherit;
border:1px solid #ccc;border-radius:8px;padding:1rem;max-height:55vh;overflow:auto}#n{width:100%;font:inherit;padding:.4rem}</style>
<p id="say"></p><h2 id="t"></h2><p><b id="c"></b> · <span id="l"></span> · <a id="u" target="_blank" rel="noreferrer">ilanı aç</a></p>
<pre id="d"></pre><input id="n" placeholder="Not (isteğe bağlı)"><p id="b"></p>
<script>
const items = __ITEMS__, labels = __LABELS__, token = "__TOKEN__"; let i = 0;
const $ = (id) => document.getElementById(id);
function show() {
  if (i >= items.length) { document.body.textContent = "Bitti, " + items.length + " ilan. Bu sekmeyi kapat."; send({bitti: true}); return; }
  const x = items[i];
  $("say").textContent = (i + 1) + " / " + items.length + "   (tuşlar: 1-4, boşluk = emin değilim)";
  $("t").textContent = x.title; $("c").textContent = x.company; $("l").textContent = x.location;
  $("u").href = /^https?:/.test(x.url) ? x.url : "#";
  $("d").textContent = x.description || "İlan metni saklanmadı, bağlantıdan bak."; $("d").scrollTop = 0; $("n").value = "";
}
async function send(body) {
  const r = await fetch("/kaydet", {method: "POST", headers: {"X-Token": token}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error(r.status);
}
let busy = false;
async function pick(label) {
  if (busy || i >= items.length) return; busy = true;
  try { await send({id: items[i].id, dogru: label, not: $("n").value}); i++; show(); }
  catch (e) { $("say").textContent = "Kaydedilemedi: program kapanmış olabilir."; }
  busy = false;
}
for (const [k, v] of [...Object.entries(labels), ["", "Emin değilim"]]) {
  const b = document.createElement("button"); b.textContent = v; b.onclick = () => pick(k); $("b").append(b);
}
document.addEventListener("keydown", (e) => {
  if (e.target.id === "n") return;
  if (e.key >= "1" && e.key <= "4") pick(Object.keys(labels)[e.key - 1]);
  if (e.key === " ") { e.preventDefault(); pick(""); }
});
show();
</script>"""


def make_server(items: list[dict], save, token: str | None = None) -> ThreadingHTTPServer:
    """Local page only: bound to 127.0.0.1, writes need the page's token and the right Host."""
    token = token or secrets.token_urlsafe(16)
    data = lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")   # noqa: E731  ad text stays data
    html = PAGE.replace("__LABELS__", data(LABELS)).replace("__TOKEN__", token).replace("__ITEMS__", data(items))
    known = {x["id"] for x in items}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code: int, body: bytes = b"") -> None:
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local(self) -> bool:
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            self.reply(200, html.encode()) if self.local() and self.path == "/" else self.reply(404)

        def do_POST(self):
            size = self.headers.get("Content-Length") or "0"
            sent = self.rfile.read(min(int(size), 10_000)) if size.isdigit() else b""    # unread data would reset the connection
            if not self.local() or self.headers.get("X-Token") != token or self.path != "/kaydet":
                return self.reply(403)
            try:
                body = json.loads(sent)
                if body.get("bitti"):
                    self.server.done = True
                elif body["id"] in known and body["dogru"] in (*LABELS, ""):
                    save(body["id"], body["dogru"], str(body.get("not", "")))
                else:
                    return self.reply(400)
            except (ValueError, KeyError, TypeError):
                return self.reply(400)
            self.reply(200)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.done = False
    server.timeout = 1
    return server


def serve(items: list[dict], save, open_browser=webbrowser.open) -> None:
    server = make_server(items, save)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"{len(items)} ilan. Tarayıcıda: {url}\nHer tıklama hemen kaydedilir. Yarıda bırakmak için Ctrl+C.")
    open_browser(url)
    try:
        while not server.done:
            server.handle_request()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def run_label(count: int) -> int:
    rows = read(ANSWER_KEY, [])
    jobs = list(Store(ROOT / "data").jobs.values())
    chosen = sample(jobs, rows, count, seed=len(rows))
    if not chosen:
        print("Etiketlenecek yeni ilan yok.")
        return 1
    by_id = {j.id: j for j in chosen}

    def save(job_id: str, label: str, note: str) -> None:
        if label:
            rows.append(answer_row(by_id[job_id], label, note, date.today().isoformat()))
            write(ANSWER_KEY, rows)

    serve([{"id": j.id, "title": j.title, "company": j.company, "location": j.location, "url": j.url,
            "description": j.description} for j in chosen], save)
    mine = sum(r.get("dogru") in LABELS for r in rows)
    print(f"Etiketli ilan: {mine} (hedef 200). Sonuç: python -m radar eval")
    return 0


def run_missed(count: int = 15) -> int:
    path = PRIVATE / "kacan.json"
    rows = read(path, {})
    jobs = list(Store(ROOT / "data").jobs.values())
    pool = [x for x in kacan_pool(jobs, read(ROOT / "data" / "dropped_last.json", [])) if x["id"] not in rows]
    year, week, _ = date.today().isocalendar()
    chosen = random.Random(year * 100 + week).sample(pool, min(count, len(pool)))
    by_id = {x["id"]: x for x in chosen}

    def save(job_id: str, label: str, note: str) -> None:
        x = by_id[job_id]
        rows[job_id] = {"dogru": label, "tur": x["tur"], "baslik": x["title"], "sirket": x["company"],
                        "not": note[:300], "tarih": date.today().isoformat()}
        write(path, rows)

    if chosen:
        serve(chosen, save)
    print(missed_summary(rows))
    return 0


# --- past applications ------------------------------------------------------

def backtest(events: list[dict], ads: dict, today: date, own=None) -> dict:
    """Today's rules on past ads. Only the ad text is used, never the outcome. The rules were partly written while
    looking at this history, so this checks consistency, it does not prove the rules predict anything."""
    apps = [a for a in defter.build(events)[0] if defter.submitted(a)]
    rows = []
    for a in apps:
        ad = ads.get(gecmis.key(a))
        if not ad:
            continue
        fit = gecmis.assess_ad(ad, own)
        job = match.analyze(Job(**{k: v for k, v in ad.items() if k in Job.__dataclass_fields__}))
        good = any(defter.reached(a, s) for s in ("test", "video", "gorusme"))
        rows.append({"sirket": a["sirket"], "pozisyon": a["pozisyon"], "sinif": fit["sinif"],
                     "oneri": fit["sinif"] in uygunluk.QUEUE, "cv": cvgen.label(cvgen.pick(job)),
                     "risk": fit["engel"] + fit["eksik"], "olumlu": good})
    return {"toplam": len(apps), "satirlar": rows}


def backtest_report(res: dict) -> str:
    rows = res["satirlar"]
    no, good = [r for r in rows if not r["oneri"]], [r for r in rows if r["olumlu"]]
    lines = [f"İlan metni olan {len(rows)} / {res['toplam']} başvuru bugünkü kuralla değerlendirildi.",
             f"Bugün önerilmeyecek olan: {len(no)}. Önerilecek olan: {len(rows) - len(no)}.",
             f"Test, video ya da görüşme getiren: {len(good)}, bunlardan bugün önerilmeyecek olan: "
             f"{sum(not r['oneri'] for r in good)}"]
    lines += [f"  - [{r['sinif']}] {r['sirket']} - {r['pozisyon']} ({', '.join(r['risk']) or 'sınıf düşük'})"
              for r in good if not r["oneri"]]
    lines.append("Not: kurallar kısmen bu geçmişe bakılarak yazıldı. Metni olmayan başvurular bu sayıda yok.")
    return "\n".join(lines)


# --- shadow rule ------------------------------------------------------------

def candidate(job: Job, fit: dict) -> str:
    """The rule under trial: an ad asking for even one mandatory thing that is not in the CV is not class B."""
    missing = any(r["onem"] == "zorunlu" and r["durum"] == "yok" for r in fit["sartlar"])
    return "C" if missing and fit["sinif"] in ("A", "B") else fit["sinif"]


def shadow(jobs: list[Job], own=None) -> list[dict]:
    """Open ads on which the candidate disagrees with the live rule. Decides nothing."""
    out = []
    for j in jobs:
        if j.closed or j.category not in ("dogrudan", "uygun", "stretch"):
            continue
        fit = uygunluk.assess(j, own)
        new = candidate(j, fit)
        if new != fit["sinif"]:
            out.append({"id": j.id, "baslik": j.title, "sirket": j.company, "simdi": fit["sinif"], "aday": new})
    return out


def shadow_record(jobs: list[Job], day: str | None = None) -> list[dict]:
    day = day or datetime.now().date().isoformat()
    diffs = shadow(jobs)
    path = PRIVATE / "golge.json"
    log = read(path, {})
    log[day] = diffs
    write(path, log)
    return diffs


# --- sample size ------------------------------------------------------------

def per_arm(p1: float, p2: float) -> int:
    """Applications per arm for a two-sided 5% test with 80% power."""
    z_a, z_b, mean = 1.959964, 0.841621, (p1 + p2) / 2
    top = z_a * math.sqrt(2 * mean * (1 - mean)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    return math.ceil((top / (p2 - p1)) ** 2)


def run_cli(args) -> int:
    if args.is_ == "etiket":
        return run_label(args.adet)
    if args.is_ == "kacan":
        return run_missed()
    if args.is_ == "geriye":
        print(backtest_report(backtest(defter.load(), gecmis.load(), date.today())))
    elif args.is_ == "golge":
        from .oto import all_jobs

        diffs = shadow_record(all_jobs())
        print(f"Aday kural {len(diffs)} açık ilanda farklı sınıf veriyor. Hiçbir karar değişmedi.")
        for d in diffs[:15]:
            print(f"  {d['simdi']} -> {d['aday']}  {d['sirket'][:30]} - {d['baslik'][:60]}")
    elif args.is_ == "ornek":
        p1, p2 = (float(x) / 100 for x in args.oran) if len(args.oran or []) == 2 else (0.01, 0.03)
        if not 0 < p1 < 1 or not 0 < p2 < 1 or p1 == p2:
            print("İki farklı yüzde ver, ör. python -m radar deney ornek 1 3")
            return 1
        n = per_arm(p1, p2)
        print(f"%{100 * p1:g} -> %{100 * p2:g} farkını görmek için kol başına {n}, toplam {2 * n} sonuçlanmış başvuru gerekir.")
    return 0
