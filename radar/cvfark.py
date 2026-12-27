"""What a CV built for an ad left out, added or changed, compared with everything cv/ozel/cv.yaml knows.

    python -m radar cvfark [klasor]       # every CV under the folder (default: the output folder)

Removing a line to fit one page is fine and is written down with its reason. Losing the only evidence for a
skill the ad demands is not: such a CV is not used.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import cvgen, cvkontrol, match, uygunluk
from .models import Job

SECTIONS = ("egitim", "deneyim", "projeler", "uyelikler")
REPORT = "degisiklik.txt"


def _u(s: str) -> str:
    return cvkontrol.upper(s)


def diff(text: str, content: dict, lang: str, drop: int = 0) -> dict:
    """{"cikan": [(item, reason)], "degisen": [(item, what)], "eklenen": [line]}"""
    c, got = content[lang], _u(text)
    has = lambda s: _u(s) in got                                            # noqa: E731
    removed, changed = [], []

    def why(item) -> str:
        level = int(item.get("opsiyonel") or 0) if isinstance(item, dict) else 0
        return f"tek sayfaya sığsın diye (opsiyonel {level})" if level and level <= drop else "nedeni kayıtlı değil"

    for section in SECTIONS:
        for e in c.get(section) or []:
            name = f"{section}: {e['baslik']}"
            if not has(e["baslik"]):
                removed.append((name, why(e)))
                continue
            if e.get("tarih") and not has(e["tarih"]):
                changed.append((name, f"tarih farklı (kaynakta {e['tarih']})"))
            line = e.get("madde") or e.get("alt")
            if line and not has(line) and not (e.get("uzun") and has(e["uzun"])):
                removed.append((f"{name} / açıklama", why(e)))
    removed += [(f"sertifika: {s}", "nedeni kayıtlı değil") for s in c.get("sertifikalar") or [] if not has(s)]
    removed += [(f"uzmanlık: {m['metin']}", "nedeni kayıtlı değil") for m in c["uzmanlik"]["maddeler"] if not has(m["metin"])]
    for k in ("yazilim", "dil"):
        if not has(c[k]["metin"]):
            changed.append((k, f"satır farklı (kaynakta {c[k]['metin']})"))
    if c.get("ilgi") and not has(c["ilgi"]["metin"]):
        removed.append(("ilgi alanları", why(c["ilgi"])))
    source = _u(" ".join([content["ad"], *cvkontrol._strings(c)]))
    added = [line for line in (cvkontrol.flat(x) for x in text.split("\n")) if len(line) > 25 and not _covered(line, source)]
    return {"cikan": removed, "degisen": changed, "eklenen": added}


def _covered(line: str, source: str) -> bool:
    """A printed line may join several source strings ("label: a, b" or contact items)."""
    parts = [p.strip() for p in _u(line).replace("\t", "|").replace(":", "|").replace(",", "|").split("|")]
    return all(not p or p in source for p in parts)


def lost_evidence(text: str, content: dict, lang: str, job: Job | None) -> list[str]:
    """Skills the ad demands, backed by cv.yaml, that this CV no longer shows."""
    if job is None:
        return []
    everything = match._lite(" ".join(cvkontrol._strings(content[lang])))
    shown = match._lite(cvkontrol.flat(text))
    wanted = uygunluk.demand(f"{job.title}\n{job.description}")
    return [match.SKILLS[k][0] for k, need in wanted.items() if need == "zorunlu" and k != "ingilizce"
            and cvkontrol.re.search(match.SKILLS[k][1], everything) and not cvkontrol.re.search(match.SKILLS[k][1], shown)]


def render(d: dict, lost: list[str]) -> str:
    out = ["CV değişiklik raporu (kaynak: cv/ozel/cv.yaml)", ""]
    out.append("Çıkarılan:" + ("" if d["cikan"] else " yok"))
    out += [f"  - {item}  ({reason})" for item, reason in d["cikan"]]
    out.append("Değişen:" + ("" if d["degisen"] else " yok"))
    out += [f"  - {item}: {what}" for item, what in d["degisen"]]
    out.append("Eklenen:" + ("" if d["eklenen"] else " yok"))
    out += [f"  - {line}" for line in d["eklenen"]]
    if lost:
        out += ["", "İLANIN ZORUNLU İSTEDİĞİ KANIT KAYBOLDU: " + ", ".join(lost)]
    return "\n".join(out)


def language(text: str, content: dict) -> str:
    return "en" if content["en"]["bolum"]["deneyim"] in text else "tr"


def run_cli(args) -> int:
    content = cvgen.load_private()
    root = Path(args.klasor) if args.klasor else Path(content.get("cikti_klasoru") or cvgen.PRIVATE / "cikti")
    files = sorted(root.rglob(f"{content.get('dosya_adi', 'CV')}.docx"))
    tally, bad = Counter(), 0
    for f in files:
        text = cvkontrol._docx(f)
        d = diff(text, content, language(text, content))
        for item, _ in d["cikan"]:
            tally[f"çıkan  {item[:80]}"] += 1
        for item, what in d["degisen"]:
            tally[f"değişen  {item[:40]}: {what[:40]}"] += 1
        bad += bool(d["eklenen"])
    print(f"{len(files)} CV tarandı. Kaynakta olmayan satır içeren: {bad} (eski sürümlerde kaynak metin değişmiş olabilir).")
    for item, n in tally.most_common(12):
        print(f"  {n:>4}  {item}")
    return 0
