"""Offline comparison of CV layouts: blind, anonymised, text only. Nothing here changes the CV that is sent.

    python -m radar cvdeney kos        # pairwise comparisons and visibility checks by separate Claude runs (resumable)
    python -m radar cvdeney rapor      # results with intervals
    python -m radar cvdeney form       # one HTML file to show a real engineer: two versions side by side

Name, contact details and references never leave the computer. Only the order and amount of content differ
between candidates, so page layout and typography are not measured.
"""
from __future__ import annotations

import itertools
import json
import random
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

from . import cvgen, defter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cv" / "ozel" / "deney" / "cv"
ORDER = ("hakkimda", "egitim", "deneyim", "projeler", "yetkinlikler", "sertifikalar", "uyelikler")
CANDIDATES = {   # name: (section order, optional items dropped, long bullets)
    "simdiki": (ORDER, 1, False),
    "proje_onde": (("hakkimda", "projeler", "egitim", "deneyim", "yetkinlikler", "sertifikalar", "uyelikler"), 1, False),
    "deneyim_onde": (("hakkimda", "deneyim", "projeler", "egitim", "yetkinlikler", "sertifikalar", "uyelikler"), 1, False),
    "iki_sayfa": (ORDER, 0, True),
}
ROLES = {
    "ise_alimci": "a recruiter who gives each CV about ten seconds",
    "muhendis": "a senior mechanical engineer hiring a graduate into a design and analysis team",
    "elestirmen": "a sceptical reviewer who looks for weak, vague or unsupported statements",
}
HIDE = {"tam": "nothing hidden", "universite_gizli": "university name hidden", "tarih_gizli": "graduation dates hidden",
        "yl_gizli": "master's studies hidden"}
REPEATS = 3
AD = ("The position: entry-level mechanical engineer (design, analysis, manufacturing) in Türkiye. New graduates "
      "may apply. SolidWorks, finite element analysis and English are asked for.")


def render(content: dict, lang: str, name: str, hide: str = "tam", variant: str = "tasarim") -> str:
    """The CV as plain text, without name, contact line or references."""
    order, drop, long = CANDIDATES[name]
    c = content[lang]
    head = c["bolum"]
    out = [c["unvan"].get(variant) or c["unvan"]["tasarim"]]
    for part in order:
        lines = []
        if part == "hakkimda":
            lines = [" ".join((c["hakkimda"].get(variant) or c["hakkimda"]["tasarim"]).split())]
        elif part == "egitim":
            entries = c["egitim"][1:] if hide == "yl_gizli" else c["egitim"]      # the master's entry is listed first
            for e in entries:
                lines += [f"{e['baslik']}  {'' if hide == 'tarih_gizli' else e.get('tarih', '')}".strip(), e["alt"]]
        elif part in ("deneyim", "projeler"):
            for e in (x for x in c[part] if cvgen._keep(x, drop)):
                lines.append(f"{e['baslik']}  {'' if hide == 'tarih_gizli' else e.get('tarih', '')}".strip())
                bullet = e.get("uzun") if long and e.get("uzun") else e.get("madde")
                if bullet:
                    lines.append(f"- {bullet}")
        elif part == "yetkinlikler":
            lines = [f"{c['yazilim']['etiket']} {c['yazilim']['metin']}",
                     f"{c['uzmanlik']['etiket']} {', '.join(i['metin'] for i in c['uzmanlik']['maddeler'])}",
                     f"{c['dil']['etiket']} {c['dil']['metin']}"]
        else:
            for e in (x for x in c.get(part, []) if not isinstance(x, dict) or cvgen._keep(x, drop)):
                lines.append(f"- {e}" if isinstance(e, str) else f"{e['baslik']}  {e.get('tarih', '')}: {e.get('madde', '')}")
        out += ["", head[part], *lines]
    text = "\n".join(out)
    if hide == "universite_gizli":
        text = re.sub(r"(?i)(istanbul university[\s-]*cerrahpa[sş]a|i̇?stanbul üniversitesi[\s-]*cerrahpaşa|İÜC)", "[University]", text)
    if hide == "yl_gizli":
        text = re.sub(r"(?i)[^.\n]*\b(msc|m\.sc|master'?s|yüksek lisans)\b[^.\n]*\.?", "", text)
    for part in content.get("ad", "").split():
        text = re.sub(rf"(?i)\b{re.escape(part)}\b", "[Name]", text) if len(part) > 2 else text
    return text


def trials(seed: int = 1) -> list[dict]:
    """Every pair by every role, REPEATS times, sides drawn at random; then one-CV checks with a detail hidden."""
    r = random.Random(seed)
    out = []
    for (a, b), role, i in itertools.product(itertools.combinations(CANDIDATES, 2), ROLES, range(REPEATS)):
        left, right = (a, b) if r.random() < 0.5 else (b, a)
        out.append({"id": f"cift-{a}-{b}-{role}-{i}", "tur": "cift", "rol": role, "a": left, "b": right})
    for hide, role, i in itertools.product(HIDE, ROLES, range(REPEATS)):
        out.append({"id": f"tek-{hide}-{role}-{i}", "tur": "tek", "rol": role, "gizli": hide})
    r.shuffle(out)
    return out


def prompt(trial: dict, content: dict) -> str:
    intro = f"You are {ROLES[trial['rol']]}. Judge only what is written. {AD}\nAnswer with one JSON object and nothing else.\n"
    if trial["tur"] == "cift":
        return (intro + 'Format: {"secim": "A" or "B", "gerekce": "one sentence"}\n\n=== CV A ===\n'
                + render(content, "en", trial["a"]) + "\n\n=== CV B ===\n" + render(content, "en", trial["b"]))
    return (intro + 'Format: {"puan": 1-10, "cagir": true or false (would you invite to an interview), "gerekce": "one sentence"}\n\n'
            + render(content, "en", "simdiki", trial["gizli"]))


def parse(text: str, kind: str) -> dict | None:
    for chunk in reversed(re.findall(r"\{[^{}]*\}", text, re.S)):
        try:
            d = json.loads(chunk)
        except ValueError:
            continue
        if kind == "cift" and d.get("secim") in ("A", "B"):
            return d
        if kind == "tek" and isinstance(d.get("cagir"), bool) and isinstance(d.get("puan"), (int, float)):
            return d
    return None


def ask(text: str) -> str:
    """A separate Claude run with no tools, no project files and no memory."""
    exe = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude.exe")
    cmd = [exe, "-p", "--model", "sonnet", "--setting-sources", "local", "--strict-mcp-config", "--tools", "",
           "--disable-slash-commands"]
    with tempfile.TemporaryDirectory() as empty:
        try:
            return subprocess.run(cmd, input=text, text=True, encoding="utf-8", cwd=empty, capture_output=True, timeout=180).stdout
        except subprocess.TimeoutExpired:
            return ""


def results() -> list[dict]:
    path = OUT / "sonuc.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x] if path.exists() else []


def run(content: dict, judge=ask, workers: int = 3) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in results()}
    todo = [t for t in trials() if t["id"] not in done]
    failed = 0
    with ThreadPoolExecutor(workers) as pool, (OUT / "sonuc.jsonl").open("a", encoding="utf-8") as out:
        for trial, answer in zip(todo, pool.map(lambda t: parse(judge(prompt(t, content)), t["tur"]), todo)):
            if answer is None:
                failed += 1
                continue
            out.write(json.dumps({**trial, "cevap": answer}, ensure_ascii=False) + "\n")
            out.flush()
    return failed


def report(rows: list[dict]) -> str:
    pairs = [r for r in rows if r["tur"] == "cift"]
    lines = [f"İkili karşılaştırma: {len(pairs)} yargı. Hepsi Claude, gerçek işe alımcı değil."]
    wins = {n: [0, 0] for n in CANDIDATES}
    for r in pairs:
        winner = r["a"] if r["cevap"]["secim"] == "A" else r["b"]
        wins[winner][0] += 1
        wins[r["a"]][1] += 1
        wins[r["b"]][1] += 1
    for name, (w, n) in sorted(wins.items(), key=lambda x: -(x[1][0] / max(x[1][1], 1))):
        if n:
            lo, hi = defter.wilson(w, n)
            lines.append(f"  {name:13s} {w}/{n} kazandı (%{100 * w / n:.0f}, aralık %{100 * lo:.0f}-%{100 * hi:.0f})")
    if pairs:
        first = sum(r["cevap"]["secim"] == "A" for r in pairs)
        cells: dict = {}
        for r in pairs:
            cells.setdefault((frozenset((r["a"], r["b"])), r["rol"]), []).append(r["a"] if r["cevap"]["secim"] == "A" else r["b"])
        full = [v for v in cells.values() if len(v) == REPEATS]
        lines.append(f"  Soldakini seçme oranı: %{100 * first / len(pairs):.0f} (yansızsa %50 civarı)")
        lines.append(f"  Aynı soru {REPEATS} tekrarda aynı cevabı aldı: {sum(len(set(v)) == 1 for v in full)}/{len(full)}")
    singles = [r for r in rows if r["tur"] == "tek"]
    if singles:
        lines.append("Bir bilgi gizlenince (mevcut CV):")
        for hide, label in HIDE.items():
            got = [r["cevap"] for r in singles if r["gizli"] == hide]
            if got:
                lines.append(f"  {hide:17s} puan ort. {sum(g['puan'] for g in got) / len(got):.1f}, "
                             f"çağırır {sum(g['cagir'] for g in got)}/{len(got)}")
    return "\n".join(lines)


QUESTIONS = ("Hangi CV'yi tercih edersiniz? (Sol / Sağ)", "Mülakata çağırır mıydınız? Hangisini?", "En güçlü taraf nedir?",
             "En büyük eksik nedir?", "Hangi bilgi gereksiz?", "Hangi teknik kanıt eksik?", "Kararınızın temel gerekçesi nedir?")


def form(content: dict, other: str = "proje_onde", seed: int = 1) -> str:
    sides = ["simdiki", other]
    random.Random(seed).shuffle(sides)
    columns = "".join(f"<section><h2>{t}</h2><pre>{escape(render(content, 'tr', n))}</pre></section>"
                      for t, n in zip(("Sol", "Sağ"), sides))
    questions = "".join(f"<label>{escape(q)}<textarea></textarea></label>" for q in QUESTIONS)
    key = json.dumps({"sol": sides[0], "sag": sides[1]})
    return f"""<!doctype html><meta charset="utf-8"><title>CV karşılaştırma</title>
<style>body{{font:15px/1.5 system-ui;margin:1.5rem}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:1rem}}
pre{{white-space:pre-wrap;font:inherit;border:1px solid #ccc;border-radius:8px;padding:1rem}}label{{display:block;margin:.8rem 0}}
textarea{{display:block;width:100%;min-height:3rem;font:inherit}}button{{font:inherit;padding:.6rem 1rem}}</style>
<h1>İki CV sürümü</h1><p>İsim ve iletişim bilgisi silindi. Cevaplar bu bilgisayardan dışarı gönderilmez:
"Cevapları indir" bir dosya oluşturur, onu gönderene siz verirsiniz.</p><main>{columns}</main>
{questions}<button onclick="save()">Cevapları indir</button>
<script>const key = {key};
function save() {{
  const a = [...document.querySelectorAll("label")].map((l) => [l.firstChild.textContent, l.querySelector("textarea").value]);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify({{key, cevaplar: a}}, null, 1)], {{type: "application/json"}}));
  link.download = "cv-geri-bildirim.json"; link.click();
}}</script>"""


def run_cli(args) -> int:
    content = cvgen.load_private()
    if args.is_ == "kos":
        failed = run(content)
        print(report(results()))
        if failed:
            print(f"{failed} yargı alınamadı, komutu tekrar çalıştır.")
        return 1 if failed else 0
    if args.is_ == "rapor":
        print(report(results()))
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / "insan-formu.html"
        path.write_text(form(content), encoding="utf-8")
        print(path)
    return 0
