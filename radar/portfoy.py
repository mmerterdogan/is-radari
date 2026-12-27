"""One-page project sheet for one ad: the 2-3 projects that fit it best, as a PDF.

    python -m radar portfoy <ilan>     # next to the CV of that ad
    python -m radar portfoy --liste <ilan>   # only show which projects would be chosen

Text: cv/projeler.yaml (public facts only). Figures: the portfolio site's folder on this computer. Nothing is uploaded.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

import yaml

from . import cvgen
from .models import Job

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cv" / "projeler.yaml"
FIGURES = Path.home() / "portfolio" / "assets" / "img"
SITE = "https://mmerterdogan.github.io/"
FEWEST, MOST = 2, 3
NAME = {"tr": "Projeler", "en": "Projects"}
FIELDS = ("sorun", "rol", "yontem", "karar", "sonuc")

CSS = """
@page { size: A4; margin: 0 }
* { box-sizing: border-box } body { margin: 0; font: 9.6pt/1.42 Calibri, Arial, sans-serif; color: #1c1c1c }
.page { width: 210mm; padding: 13mm 15mm 0 }
h1 { font-size: 19pt; margin: 0; letter-spacing: -.2pt } .sub { color: #7a5c14; font-weight: 700; margin: 1mm 0 1.5mm }
.contact { color: #555; font-size: 8.8pt; border-bottom: .6pt solid #bbb; padding-bottom: 3mm } a { color: inherit; text-decoration: none }
article { display: grid; grid-template-columns: 1fr 58mm; gap: 6mm; padding: 5mm 0; border-bottom: .4pt solid #ddd; break-inside: avoid }
h2 { font-size: 13pt; margin: 0 } .when { color: #666; font-size: 8.8pt; margin: 0 0 2mm }
dl { margin: 0; display: grid; grid-template-columns: 24mm 1fr; gap: 1.1mm 3mm } dt { color: #7a5c14; font-weight: 700; font-size: 8.8pt; padding-top: .2mm } dd { margin: 0 }
dd.res { font-weight: 700 } img { width: 58mm; height: 50mm; object-fit: contain; background: #f5f5f3 } .foot { color: #444; padding-top: 4mm; font-size: 9pt }
"""


def load(path: Path = SOURCE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def choose(projects: list[dict], job: Job | None) -> list[dict]:
    """The projects sharing the most with the ad. Two at least; a third only if it has something to say about this ad."""
    tags = cvgen.job_tags(job)
    variant = cvgen.pick(job)["variant"] if job else "tasarim"
    boost = cvgen.VARIANT_BOOST.get(variant, set())
    score = lambda p: 2 * len(set(p["etiket"]) & tags) + len(set(p["etiket"]) & boost)      # noqa: E731
    ranked = sorted(projects, key=score, reverse=True)
    return ranked[:FEWEST] + [p for p in ranked[FEWEST:MOST] if score(p) > 0]


def html(chosen: list[dict], heads: dict, lang: str, name: str, title: str, contact: list[str], figures: Path = FIGURES) -> str:
    h, e = heads[lang], escape
    blocks = []
    for p in chosen:
        t, img = p[lang], figures / p["gorsel"]
        rows = "".join(f'<dt>{e(h[f])}</dt><dd{" class=res" if f == "sonuc" else ""}>{e(t[f])}</dd>' for f in FIELDS)
        pic = f'<img src="{img.as_uri()}" alt="">' if img.exists() else ""
        blocks.append(f'<article><div><h2>{e(t["baslik"])}</h2><p class="when">{e(t["tarih"])}</p><dl>{rows}</dl></div><div>{pic}</div></article>')
    link = f"{SITE}?ref=basvuru" + ("&lang=tr" if lang == "tr" else "")
    return (f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>{e(name)} - {e(h["alt"])}</title><style>{CSS}</style><div class="page">'
            f'<h1>{e(name)}</h1><p class="sub">{e(title)} | {e(h["alt"])}</p><div class="contact">{" &nbsp;|&nbsp; ".join(map(e, contact))}</div>'
            f'{"".join(blocks)}<p class="foot">{e(h["nda"])}<br>{e(h["site"])}: <a href="{e(link)}">mmerterdogan.github.io</a></p></div></html>')


def browser() -> str | None:
    places = [Path(os.environ.get(v, "")) / r"Google\Chrome\Application\chrome.exe" for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
    places += [Path(os.environ.get("ProgramFiles(x86)", "")) / r"Microsoft\Edge\Application\msedge.exe"]
    return next((str(p) for p in places if p.is_file()), None)


def to_pdf(page: str, out: Path) -> None:
    exe = browser()
    if not exe:
        raise RuntimeError("Chrome ya da Edge bulunamadı")
    tmp = Path(tempfile.mkdtemp(prefix="radar-portfoy-"))      # own profile: the user's open Chrome is not touched
    try:
        (tmp / "p.html").write_text(page, encoding="utf-8")
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp / 'profil'}", "--no-pdf-header-footer",
                        f"--print-to-pdf={tmp / 'p.pdf'}", (tmp / "p.html").as_uri()], check=True, timeout=60, capture_output=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / "p.pdf", out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_cli(args, store_jobs: dict[str, Job]) -> int:
    hits = cvgen.find_jobs(store_jobs, args.ilan)
    if len(hits) != 1:
        print("İlan bulunamadı." if not hits else "Birden çok ilan var, id ile yaz:\n" + "\n".join(f"  {j.id}  {j.title} - {j.company}" for j in hits[:10]))
        return 1
    job, data = hits[0], load()
    choice, chosen = cvgen.pick(job), choose(data["projeler"], job)
    lang = choice["lang"]
    print(f"{job.title} - {job.company}\nSeçilen projeler: " + ", ".join(p[lang]["baslik"] for p in chosen))
    if args.liste:
        return 0
    content = cvgen.load_private()
    name = content[lang].get("ad") or content.get("ad") or "Muhammet Mert Erdoğan"
    contact = [i["metin"] for i in content[lang]["iletisim"] if isinstance(i, dict) and i.get("link") and "github.io" not in i["link"]]
    page = html(chosen, data["basliklar"], lang, name, content[lang]["unvan"][choice["variant"]].split("  |  ")[0], contact)
    out = Path(content.get("cikti_klasoru") or cvgen.PRIVATE / "cikti") / cvgen.ad_folder(job) / f"{content.get('dosya_adi', 'CV').removesuffix('_CV')}_{NAME[lang]}.pdf"
    to_pdf(page, out)
    from pypdf import PdfReader
    pages = len(PdfReader(out).pages)
    print(f"{out}" + ("" if pages == 1 else f"\n(!) {pages} sayfa oldu, metni kısalt: cv/projeler.yaml"))
    return 0 if pages == 1 else 1
