"""Check the generated CV files the way an applicant-tracking system would see them: as extracted text.

    python -m radar cvkontrol            # the base CVs
    python -m radar cvkontrol <klasor>   # any folder (searched recursively)

Each PDF is read with several independent readers, the Word file with python-docx. A problem seen by one reader is
a warning, by two or more a failure (then the CV is not used). What must survive: name, contact
details, schools, employers, dates, section order, Turkish letters. A second check looks the other way: numbers and
skills in the file that cv/ozel/cv.yaml does not contain stop the CV. No real ATS is emulated, this only shows
whether the text can be read. The readers are optional local packages (requirements-local.txt).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

from . import cvgen, match


def _pypdf(p):
    from pypdf import PdfReader
    return "\n".join(pg.extract_text() or "" for pg in PdfReader(p).pages)


def _pdfplumber(p):
    import pdfplumber
    with pdfplumber.open(p) as d:
        return "\n".join(pg.extract_text() or "" for pg in d.pages)


def _pymupdf(p):
    import pymupdf
    with pymupdf.open(p) as d:
        return "\n".join(pg.get_text() for pg in d)


def _pdftotext(p):
    exe = shutil.which("pdftotext")
    if not exe:
        raise ImportError("pdftotext")
    return subprocess.run([exe, "-enc", "UTF-8", str(p), "-"], capture_output=True, timeout=30, check=True).stdout.decode("utf-8")


def _docx(p):
    from docx import Document
    body = Document(str(p)).element.body
    return "\n".join("".join(t.text or ("\t" if t.tag.endswith("}tab") else "") for t in par.iter()
                             if t.tag.endswith(("}t", "}tab")))
                     for par in body.iter() if par.tag.endswith("}p"))


PDF_READERS = {"pypdf": _pypdf, "pdfplumber": _pdfplumber, "pymupdf": _pymupdf, "pdftotext": _pdftotext}
MIN_READERS = 3


def flat(s: str) -> str:
    """Same letters, single spaces; ligatures and composed/decomposed letters are unified."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s)).strip()


def upper(s: str) -> str:
    return flat(s).replace("i", "İ").replace("ı", "I").upper()


def expected(content: dict, lang: str) -> dict[str, list[str]]:
    c = content[lang]
    contact = [i["metin"] if isinstance(i, dict) else i for i in c["iletisim"] if not (isinstance(i, dict) and i.get("satir"))]
    return {"iletişim": contact,
            "okul": [x for e in c["egitim"] for x in (e["baslik"], e["alt"])],
            "işveren": [e["baslik"] for e in c["deneyim"]],
            "tarih": [e["tarih"] for e in c["egitim"] + c["deneyim"]],
            "yazılım": [c["yazilim"]["metin"]], "dil": [c["dil"]["metin"]]}


def missing_fields(text: str, content: dict, lang: str) -> list[str]:
    t = flat(text)
    lost = [f"{k}: {v}" for k, vals in expected(content, lang).items() for v in vals if flat(v) not in t]
    if upper(content["ad"]) not in upper(text):        # the template prints the name in capitals
        lost.append(f"ad: {content['ad']}")
    b = content[lang]["bolum"]
    pos = [t.find(b[k]) for k in ("egitim", "deneyim", "projeler", "yetkinlikler")]
    if -1 in pos:
        lost.append("bölüm başlığı okunamadı")
    elif pos != sorted(pos):
        lost.append("bölüm sırası bozuk")
    return lost


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", flat(text)))


def unsupported(text: str, content: dict, lang: str) -> list[str]:
    """Numbers and skills in the CV that the source file does not have."""
    source = f"{content['ad']} " + " ".join(_strings(content[lang]))
    lite = match._lite
    bad = [f"sayı: {n}" for n in sorted(numbers(text) - numbers(source))]
    return bad + [f"yetkinlik: {lbl}" for lbl, rx in match.SKILLS.values()
                  if re.search(rx, lite(flat(text))) and not re.search(rx, lite(source))]


def _strings(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)
    elif x is not None:
        yield str(x)


def check(pdf: Path, content: dict, lang: str) -> dict:
    """{"hazir": bool, "sorun": [...], "uyari": [...], "okuyucu": n}"""
    problems, n, seen = [], 0, {}
    files = [(name, fn, pdf) for name, fn in PDF_READERS.items()]
    if pdf.with_suffix(".docx").exists():
        files.append(("python-docx", _docx, pdf.with_suffix(".docx")))
    for name, fn, path in files:
        try:
            text = fn(path)
        except ImportError:
            continue
        except Exception as e:                       # a reader that cannot open the file is a finding
            problems.append(f"{name}: açamadı ({type(e).__name__})")
            continue
        n += 1
        for m in missing_fields(text, content, lang) + [f"kaynakta olmayan {u}" for u in unsupported(text, content, lang)]:
            seen.setdefault(m, []).append(name)
    problems += [f"{m} ({', '.join(r)})" for m, r in seen.items() if len(r) > 1]
    warnings = [f"{m} ({r[0]})" for m, r in seen.items() if len(r) == 1]
    if n < MIN_READERS:
        problems.append(f"yalnız {n} okuyucu çalıştı, en az {MIN_READERS} gerekli (pip install -r requirements-local.txt)")
    return {"hazir": not problems, "sorun": problems, "uyari": warnings, "okuyucu": n}


def run_cli(args) -> int:
    content = cvgen.load_private()
    root = Path(args.klasor) if args.klasor else Path(content["cikti_klasoru"]) / "_temel"
    pdfs = sorted(root.rglob("*.pdf"))
    bad = 0
    for p in pdfs:
        text = flat(_docx(p.with_suffix(".docx")) if p.with_suffix(".docx").exists() else _pypdf(p))
        lang = "en" if content["en"]["bolum"]["deneyim"] in text else "tr"
        r = check(p, content, lang)
        bad += not r["hazir"]
        print(f"{'✓' if r['hazir'] else '✗'} {p.parent.name} ({lang}, {r['okuyucu']} okuyucu)")
        for s in r["sorun"][:12]:
            print(f"    {s}")
        for s in r["uyari"][:5]:
            print(f"    uyarı: {s}")
    print(f"{len(pdfs)} CV, {bad} sorunlu.")
    return 1 if bad or not pdfs else 0
