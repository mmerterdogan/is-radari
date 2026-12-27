"""One private page that answers ten questions from the stored data.

    python -m radar panel [--hizli] [--acma]     # writes cv/ozel/panel.html

`collect` reads, `render` only formats. Every block says what kind of statement it is: measured (counted from the
ledger, ads or runs), estimate, hypothesis, or synthetic (model judges and made-up test data). Where there is no data
the page says so; nothing is filled in. The file is private and is never published.
"""
from __future__ import annotations

import json
import re
import webbrowser
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path

import yaml

from . import beceri, cvdeney, defter, deney, gecmis, haftalik, teklif, uygunluk

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "cv" / "ozel"
OUT = PRIVATE / "panel.html"
HISTORY = PRIVATE / "deney" / "isabet.json"
KIND = {"olculen": "Ölçülen", "tahmin": "Tahmin", "hipotez": "Hipotez", "sentetik": "Sentetik"}
STALE_DAYS = 2
INTERN = re.compile(r"staj|\bintern", re.IGNORECASE)


def pct(k: int, n: int) -> str:
    return f"%{round(100 * k / n)}" if n else "-"


def block(kind: str, lines: list[str] = (), head: list[str] = (), rows: list = ()) -> dict:
    return {"tur": kind, "satirlar": list(lines), "baslik": list(head), "tablo": [list(r) for r in rows]}


def history(entry: dict, path: Path | None = None) -> list[dict]:
    """Rule accuracy over time: one automatic entry per day, entries with a note are kept as written."""
    path = path or HISTORY
    rows = [r for r in deney.read(path, []) if r.get("not") or r["tarih"] != entry["tarih"]] + [entry]
    rows.sort(key=lambda r: r["tarih"])
    path.parent.mkdir(parents=True, exist_ok=True)
    deney.write(path, rows)
    return rows


def accuracy(today: date) -> tuple[dict | None, int, int, int]:
    """(history entry, ads the user calls suitable, of those the rules drop, of those not class A or B)"""
    from .__main__ import ANSWER_KEY, compare_labels, load_config, rule_predictions
    labels = deney.read(ANSWER_KEY, [])
    jobs, _ = rule_predictions(load_config(), labels)
    predicted = {j.id: j.category for j in jobs}
    res = compare_labels(labels, predicted)
    if not res["n"]:
        return None, 0, 0, 0
    good = [r for r in labels if r.get("dogru") in ("dogrudan", "uygun") and r["ilan"]["id"] in predicted]
    lost = sum(predicted[r["ilan"]["id"]] == "dusuk" for r in good)
    by_id = {j.id: j for j in jobs}
    unqueued = sum(uygunluk.assess(by_id[r["ilan"]["id"]])["sinif"] not in uygunluk.QUEUE for r in good)
    return {"tarih": today.isoformat(), "dogru": res["exact"], "etiket": res["n"], "yakin": res["near"]}, len(good), lost, unqueued


def collect(today: date, quick: bool = False) -> dict:
    from . import oto
    events = defter.load()
    apps = [a for a in defter.build(events)[0] if defter.submitted(a)]
    jobs = [j for j in oto.all_jobs() if not j.closed]
    past = gecmis.analyse(events, gecmis.load(), today)["satirlar"]
    with_ad = [r for r in past if r["ilan"]]
    n = len(with_ad)
    out: dict = {"tarih": today.isoformat(), "sorular": []}

    def ask(question: str, *blocks: dict) -> None:
        out["sorular"].append({"soru": question, "bloklar": list(blocks)})

    # ---- headline and health
    k = defter.kpi(apps, today)
    stage = lambda *s: sum(any(defter.reached(a, x) for x in s) for a in apps)      # noqa: E731
    out["ana"] = {"gorusme": k["gorusme"], "olgun": k["olgun"], "alt": k["alt"], "ust": k["ust"], "bekleyen": k["bekleyen"],
                  "huni": [("Başvuru", len(apps)), ("Test ya da video", stage("test", "video")),
                           ("İnsanla görüşme", stage("gorusme")), ("Teklif", stage("teklif"))]}
    interns = sum(defter.reached(a, "gorusme") and bool(INTERN.search(a["pozisyon"] or "")) for a in apps)
    out["ana"]["not"] = (f"Görüşmelerin {interns} tanesi staj programı. Mühendislik işi için kayıtlı görüşme: "
                         f"{stage('gorusme') - interns}.") if interns else ""
    runs = deney.read(ROOT / "data" / "runs.json", [])
    health = []
    if runs:
        last = runs[-1]
        late = (today - date.fromisoformat(last["date"][:10])).days > STALE_DAYS
        health.append(f"Son tarama {last['date'][:10]}{' (GECİKMİŞ)' if late else ''}: {last.get('fetched', 0)} ilan, "
                      f"başarısız kaynak: {', '.join(last.get('failed_sources') or []) or 'yok'}.")
        since = (today - timedelta(days=30)).isoformat()
        health.append(f"Son 30 günde taramanın API maliyeti: {sum(r.get('cost_usd') or 0 for r in runs if r['date'] >= since):.2f} USD. "
                      "Abonelikle yapılan koşuların token tüketimi ölçülmüyor.")
    if oto.STOP.exists():
        health.append("Yerel koşular DURDURULMUŞ (radar devam ile açılır).")
    out["saglik"] = health

    # ---- 1
    blockers = Counter(e.split(":")[0] for r in with_ad for e in r["ilan"]["engel"])
    missing = Counter(s for r in with_ad for s in r["ilan"]["eksik"])
    good = sum(r["ilan"]["sinif"] in uygunluk.QUEUE for r in with_ad)
    ask("Neden eleniyorum?",
        block("olculen", [f"İlan metni bulunan {n} başvurunun {good} tanesi ({pct(good, n)}) bugünkü kurala göre başvurulacak sınıfta. "
                          f"Metni olmayan {len(past) - n} başvuru için bir şey söylenemez."],
              ["Kesin engel ya da eksik zorunlu beceri", "Başvuru"], blockers.most_common(5) + missing.most_common(5)),
        block("hipotez", ["İşverenlerin gerekçesi bilinmiyor. Yukarıdakiler ilanın istediği ile CV'nin farkı, eleme sebebi "
                          "olduklarının kanıtı değil. Ayrıntı: istihbarat/KOK_NEDEN.md."]))

    # ---- 2
    open_apps = [r for r in past if r["ilan"] and r["ilan"]["sinif"] in uygunluk.QUEUE and not defter.closed(r["a"])]
    open_ab = sum(uygunluk.assess(j)["sinif"] in uygunluk.QUEUE for j in jobs)
    ask("Hangi başvurularım gerçekten uygun?",
        block("olculen", [f"Sonuçlanmamış ve A/B sınıfında {len(open_apps)} başvuru. Açık ilanlarda A/B: {open_ab}.", f"Aşağıda en yeni {min(15, len(open_apps))} tanesi."],
              ["Şirket", "Pozisyon", "Tarih"],
              [(r["a"]["sirket"], r["a"]["pozisyon"], r["a"]["basvuru"]) for r in sorted(open_apps, key=lambda r: r["a"]["basvuru"], reverse=True)[:15]]))

    # ---- 3
    judged = cvdeney.results()
    ask("Hangi CV daha başarılı?",
        block("olculen", ["Gerçek sonuçla bilinmiyor: farkı görmek için kol başına yüzlerce başvuru gerekir (radar deney ornek)."]),
        block("sentetik", cvdeney.report(judged).split("\n") if judged else ["Kör karşılaştırma koşulmadı."]))

    # ---- 4
    by_company = sorted(defter.breakdown(apps, today, "sirket"), key=lambda r: (-r[5], -r[4], -r[1]))[:10]
    ask("Hangi şirketlerden daha fazla dönüş alıyorum?",
        block("olculen", ["Sayılar küçük: şirketleri birbirine göre sıralamak için yetmez."],
              ["Şirket", "Başvuru", "Ret", "Test/video", "Görüşme"], [(g, a, r, t, i) for g, a, _, r, t, i in by_company]))

    # ---- 5
    demand = beceri.measure(jobs)
    skill_blocks = [block("olculen", [f"{demand['ilan']} açık ilanda (A, B, C) CV'de olmayan beceriler."], ["Beceri", "Geçen", "Zorunlu", "Tek eksik"],
                          [(r["ad"], r["gecen"], r["zorunlu"], r["tek"]) for r in demand["satirlar"][:8]]),
                    block("tahmin", [f"{r['saat']} saat: {r['ad']}" for r in beceri.plan(demand["satirlar"], 40)] or ["Plan için yeterli talep yok."])]
    if not quick:
        what = beceri.scenarios(jobs)
        skill_blocks.append(block("tahmin", [f"Bir şey eklenseydi kaç ilan daha A/B olurdu (bugün {what['ab']}). İşe alınma tahmini değil.", beceri.STRUCTURAL,
                                             "CATIA, NX, HyperMesh, Abaqus kurallarda aktarılabilir sayılır, +0 işverenin görüşü değildir."],
                                  ["Eklenen", "Ek ilan"], [(r["ad"], "CV'de var" if r["var"] else f"+{r['kazanc']}") for r in what["satirlar"]]))
    ask("Hangi beceriyi öğrenmeliyim?", *skill_blocks)

    # ---- 6
    buildable = {"python": "otomasyon çalışması", "fmea": "FMEA örneği", "tolerans": "tolerans analizi örneği"}
    rows = {r["beceri"]: r for r in demand["satirlar"]}
    ask("Hangi projeyi geliştirmeliyim?",
        block("olculen", ["Projeyle gösterilebilecek eksik becerilerin talebi. CV'de olanlar burada görünmez."], ["Proje", "İsteyen ilan", "Zorunlu"],
              [(v, rows[s]["gecen"], rows[s]["zorunlu"]) for s, v in buildable.items() if s in rows]),
        block("hipotez", ["Yayındaki braket gezgini ve GCI hesaplayıcının görüşmeye etkisi bilinmiyor; ziyaretler GoatCounter'da."]))

    # ---- 7
    channel_rows, verdict = haftalik.channels(apps, today)
    tested = Counter(a["kanal"] or "bilinmiyor" for a in apps if defter.reached(a, "test") or defter.reached(a, "video"))
    ask("Hangi başvuru kanalı daha etkili?",
        block("olculen", ["Yalnız görüşme sayısına göre: " + verdict, "Kanallarda şirketler ve ilanlar farklı: bu bir deney değil."], ["Kanal", "Sonuçlanan", "Test/video (tüm başvurular)", "Görüşme"],
              [(c, x["olgun"], tested.get(c, 0), x["gorusme"]) for c, x in channel_rows]))

    # ---- 8
    entry, suitable, lost, unqueued = accuracy(today)
    missed = deney.read(PRIVATE / "deney" / "kacan.json", {})
    ask("Hangi fırsatları yanlışlıkla kaçırıyorum?",
        block("olculen", [f"Senin uygun dediğin {suitable} etiketli ilanın {lost} tanesini kurallar eliyor ({pct(lost, suitable)}).",
                          f"Başvuru kuyruğu açısından {unqueued} tanesi A/B değil ({pct(unqueued, suitable)}).",
                          *(deney.missed_summary(missed).split("\n") if missed else ["Elenenlerden haftalık örnek henüz etiketlenmedi (radar deney kacan)."])]))

    # ---- 9
    states = Counter(t.get("durum", "?") for t in oto.read_json(oto.STATE_DIR / "durum.json", {}).get("ilanlar", {}).values())
    sent_auto = states["gonderildi"] + states["teyitsiz"]
    ask("Otomasyon bana ne kadar fayda sağlıyor?",
        block("olculen", [f"Otomatik koşunun gönderdiği başvuru: {sent_auto}."], ["Koşu sonucu", "İlan"],
              [(haftalik.RUN.get(s, s), c) for s, c in states.most_common()]),
        block("hipotez", ["Kazandırdığı süre ve görüşmeye etkisi ölçülmedi."]))

    # ---- 10
    rows = history(entry) if entry else deney.read(HISTORY, [])
    shadow = deney.read(PRIVATE / "deney" / "golge.json", {})
    ask("Sistem önceki sürümden daha iyi mi?",
        block("olculen", ["Kural isabeti, senin etiketlerine göre. Etiket sayısı değişirse satırlar birebir karşılaştırılamaz. Hedef %88."],
              ["Gün", "Tam doğru", "Bir kategori yakın", "Not"],
              [(r["tarih"], f"{r['dogru']}/{r['etiket']}", pct(r["yakin"], r["etiket"]) if r.get("yakin") is not None else "-",
                r.get("not", "")) for r in rows]),
        block("olculen", [f"Gölgedeki aday kural son kayıtta {len(shadow[max(shadow)])} açık ilanda farklı karar veriyor." if shadow
                          else "Gölge kaydı henüz yok."]))

    offers = (yaml.safe_load(teklif.FILE.read_text(encoding="utf-8")) if teklif.FILE.exists() else {}) or {}
    if len(offers.get("teklifler") or []) >= 2:
        ask("Teklifler", block("tahmin", teklif.report(teklif.compare(offers["teklifler"], offers["agirliklar"])).split("\n")))
    return out


CSS = """body{font:15px/1.55 system-ui;max-width:56rem;margin:0 auto;padding:1.5rem;background:#fff;color:#1a1a1a}
h1{margin:.2rem 0}h2{font-size:1.1rem;margin:2rem 0 .5rem;border-bottom:1px solid #ccc;padding-bottom:.3rem}
.kpi{font-size:2.2rem;font-weight:700}.huni span{display:inline-block;margin-right:1.4rem}.huni b{font-size:1.3rem;display:block}
.blok{border-left:4px solid;padding:.1rem 0 .1rem .8rem;margin:.7rem 0}.olculen{border-color:#1b6e3c}.tahmin{border-color:#8a5a00}
.hipotez{border-color:#6a3fb5;border-left-style:dashed}.sentetik{border-color:#777;border-left-style:dotted;background:#f4f4f4}
.tag{font-size:.72rem;text-transform:uppercase;letter-spacing:.05em;color:#555}
table{border-collapse:collapse;width:100%;margin:.4rem 0}td,th{border-bottom:1px solid #ddd;padding:.25rem .4rem;text-align:left}
p{margin:.3rem 0}@media(prefers-color-scheme:dark){body{background:#121212;color:#eee}.sentetik{background:#1c1c1c}td,th,h2{border-color:#333}.tag{color:#aaa}}"""


def _cells(tag: str, row: list) -> str:
    return "<tr>" + "".join(f"<{tag}>{escape(str(c))}</{tag}>" for c in row) + "</tr>"


def render(data: dict) -> str:
    a = data["ana"]
    rate = f"{a['gorusme']}/{a['olgun']} ({pct(a['gorusme'], a['olgun'])})" if a["olgun"] else "henüz sonuçlanan başvuru yok"
    out = [f'<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           f"<title>İş Radarı paneli</title><style>{CSS}</style><h1>İş Radarı paneli</h1><p>{escape(data['tarih'])} · özel dosya, paylaşma</p>",
           f'<p>İnsanla görüşme oranı (süresi dolan başvurular)</p><p class="kpi">{escape(rate)}</p>'
           f"<p>%95 aralık {100 * a['alt']:.1f} - {100 * a['ust']:.1f}. Bekleyen {a['bekleyen']}.</p><p><b>{escape(a.get('not', ''))}</b></p><p class=\"huni\">"
           + "".join(f"<span><b>{v}</b>{escape(k)}</span>" for k, v in a["huni"]) + "</p>",
           "<p>" + " ".join(f"<span class='tag'>{v}</span>" for v in KIND.values()) + "</p>"]
    for i, q in enumerate(data["sorular"], 1):
        out.append(f"<h2>{i}. {escape(q['soru'])}</h2>")
        for b in q["bloklar"]:
            out.append(f'<div class="blok {b["tur"]}"><span class="tag">{KIND[b["tur"]]}</span>')
            out += [f"<p>{escape(line)}</p>" for line in b["satirlar"]]
            if b["tablo"]:
                out.append("<table>" + _cells("th", b["baslik"]) + "".join(_cells("td", r) for r in b["tablo"]) + "</table>")
            out.append("</div>")
    out.append("<h2>Sistem sağlığı</h2>" + "".join(f"<p>{escape(line)}</p>" for line in data["saglik"] or ["Tarama kaydı yok."]))
    return "\n".join(out) + "\n</html>\n"


def run_cli(args) -> int:
    text = render(collect(date.today(), args.hizli))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(OUT)
    if not args.acma:
        webbrowser.open(OUT.as_uri())
    return 0
