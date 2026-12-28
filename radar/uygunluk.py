"""Should the user spend an application on this ad? Class A-E or U, with the reasons.

    A  apply, tailored package        D  weak fit, skip
    B  apply                          E  a hard requirement the user cannot meet (citizenship, language, 5+ years ...)
    C  only with a referral or a       U  the ad does not say enough to judge; not a negative
       strong personal reason

Works on top of the fields radar/match.py fills; the ad text is data, only searched with fixed patterns.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from . import match
from .models import Job, _norm

CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"
LABEL = {"A": "Öncelikli başvur", "B": "Başvur", "C": "Yalnız referansla ya da özel nedenle", "D": "Zayıf eşleşme",
         "E": "Kesin engel", "U": "Bilgi eksik"}
QUEUE = ("A", "B")

# A tool the ad wants -> tools in the CV that make learning it short. Shown as "aktarılabilir", never as "var".
TRANSFER = {"catia": ("solidworks",), "nx": ("solidworks",), "creo": ("solidworks",), "inventor": ("solidworks",),
            "autocad": ("solidworks", "teknik_resim"), "fusion": ("solidworks",),
            "abaqus": ("ansys",), "nastran": ("ansys",), "hypermesh": ("ansys",), "lsdyna": ("ansys",),
            "python": ("matlab",), "fmea": ("rca",), "sixsigma": ("rca",)}

REQUIRED = (r"\bmust\b|required|requirement|mandatory|essential|minimum|zorunlu|\bsart(tir|i)?\b|gerekli|gerekmektedir|aranan nitelik|"
            r"\biyi derecede|hakim|proficien|qualifications")
OPTIONAL = (r"\bplus\b|advantage|desirable|preferred|preferabl|ideally|bonus|beneficial|nice to have|\basset\b|appreciated|"
            r"tercih (sebebi|edilir|edilen|nedeni)|tercihen|\barti\b|avantaj")
OPTIONAL_HEAD = r"(preferred|desired|desirable|bonus|additional) (qualifications?|skills?|requirements?)|nice[- ]to[- ]haves?|tercih edilen (nitelikler|ozellikler)"
REQUIRED_HEAD = r"(basic|minimum|required|key) (qualifications?|skills?|requirements?)|^requirements?\b|aranan nitelikler|genel nitelikler"

MILITARY = (r"askerli\w*[^.;\n]{0,40}(tamamla|yapmis|bitirmis|ilisigi (olmayan|bulunmayan|kalmamis)|engeli (olmayan|bulunmayan))|"
            r"military (service|obligations?)[^.;\n]{0,25}(complete|fulfil|done|no (obligation|restriction))|"
            r"(completed?|fulfilled|finished|no) (\w+ ){0,3}military (service|obligation)")
MILITARY_OK = r"tecil|muaf|ertele|postpone|deferr|exempt"
UNPAID = r"\bunpaid\b|ucretsiz[^.;\n]{0,25}staj|gonullu staj"
# remote, but only for residents of a list of countries
RESIDENT = (r"(must|need to|required to|have to) (be )?(based|located|reside|live|living|residing)( and [a-z ]{3,30})? in (?:the )?([^.;\n]{2,60})|"
            r"(?:remote|open)[^.;\n]{0,30}only (?:in|for|to)[^.;\n]{0,25}?((?:us|usa|uk|eu|canada|united states|united kingdom)[^.;\n]{0,40})|"
            r"\b((?:us|usa|uk|eu|canada))[- ]only\b")
# work permit facts that decide whether applying makes sense, from the official pages (read 2026-12-27; amounts change
# every year). Shown as a condition, because ads rarely state the salary.
PERMIT = (
    (r"\blondon\b|united kingdom|birlesik krallik|ingiltere|\bengland\b|scotland|\bwales\b|\buk\b", "İngiltere: çalışma vizesi B2 İngilizce belgesi ister (01/2026'dan beri), sende belge yok"),
    (r"german|deutschland|almanya|\bmunich\b|munchen|\bberlin\b", "Almanya Blue Card: 2027'de yılda en az 48.109 € brüt ve tanınan diploma, dil şartı yok"),
    (r"\bireland|irlanda", "İrlanda: mezuniyetten sonraki 12 ayda yılda en az 36.848 €, sonra 40.904 €"),
    (r"netherlands|hollanda|nederland|\bamsterdam\b", "Hollanda: şirket IND listesinde olmalı, 30 yaş altı ayda en az 4.357 € (2026)"),
)
# countries where a missing sponsorship line does not keep an ad out of the queue (user decision, 2026-12-28)
OPEN_PERMIT = ("Almanya", "İrlanda")
HOME = r"turkey|turkiye|istanbul|emea|worldwide|anywhere"
# experience asked for without a number of years; "tercihen deneyimli" does not count
EXPERIENCED = (r"(deneyimli|tecrubeli)\b|(deneyim|tecrube)(i|e|ye|si)? (olan|sahibi|sahip)\b|proven (track record|experience)|"
               r"(solid|extensive|strong|hands-on|previous|prior|good|relevant) (\w+ ){0,2}experience|experienced (\w+ ){0,2}(engineer|designer|professional)")
NEW_GRAD = r"yeni mezun|new(ly)? grad|recent grad|\bgraduate (program|scheme|engineer|trainee)|\bjunior\b|entry[- ]level|deneyimsiz|\binterns?(hips?)?\b|stajyer|trainee"
OTHER_TOOL = r"\bblender\b|3ds ?max|\bmaya\b|zbrush|\bplc\b[^.;\n]{0,40}(programlama|programming)"
# the main tool or the main work is something the CV does not have
OTHER_WORK = r"(performed|using|experience (with|in)|deneyim)[^.;\n]{0,90}(moldex|moldflow)|\bjavascript\b|\bgodot\b"
# one closed list of degrees without mechanical engineering: "Ziraat Mühendisliği bölümlerinden mezun"
OTHER_DEGREE = (r"\b(ziraat|malzeme|metalurji|insaat|elektrik|elektronik|bilgisayar|yazilim|endustri|kimya|gida|cevre|harita|maden|jeoloji|"
                r"orman|tekstil|biyomedikal|gemi|ucak|uzay)\b")
OPEN_DEGREE = r"makin|mekatronik|mekanik|mechanic|mechatronic|ilgili|benzer|muhendislik (bolum|fakulte|alan|disiplin)|tercihen|\bvb\b|related|similar"
NON_MECH_TITLE = r"\baudit|denetim|\bsales|satis|marketing|pazarlama|\bhr\b|insan kaynak|finans|muhasebe|logistic|lojistik|satin alma|purchas|haberlesme|yazilim|software"
# civil engineering posts that share the title "Structural Engineer" with aerospace and machine structures
CIVIL_DEGREE = r"(qualification|degree|beng|bsc|meng)\b[^.;\n]{0,40}\b(civil|structural engineering)\b"
CIVIL_WORK = r"reinforced concrete|civil (and|&) structural|civil (engineering|infrastructure)|structural steel|buildings? and structures|\brevit\b|built environment|building (and site development )?projects"
NOT_CIVIL_TITLE = r"mechanic|aerospace|propulsion|stress|simulat|analys"
WEAK = {"genel", "kalite", "bakim", "destek", "satis", "teknisyen", "proje"}


@lru_cache(maxsize=1)
def cv_skills() -> frozenset:
    """Skills the CV backs up: the profile list without the ones the user has not confirmed (they are not in the CV)."""
    p = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["profile"]
    return frozenset(p["skills"]) - frozenset(p.get("unconfirmed") or ())


def demand(text: str) -> dict[str, str]:
    """{skill: "zorunlu" | "tercih" | "belirsiz"} from the sentence (or the section heading) that names it."""
    out: dict[str, str] = {}
    section = ""
    rank = {"zorunlu": 2, "belirsiz": 1, "tercih": 0}
    for part in re.split(r"[.;\n•·]|\s-\s", match._lite(text)):
        if re.search(OPTIONAL_HEAD, part):
            section = "tercih"
        elif re.search(REQUIRED_HEAD, part.strip()):
            section = "zorunlu"
        kind = "tercih" if re.search(OPTIONAL, part) else "zorunlu" if re.search(REQUIRED, part) else section or "belirsiz"
        for k, (_, rx) in match.SKILLS.items():
            if re.search(rx, part) and rank[kind] >= rank.get(out.get(k, ""), -1):
                out[k] = kind
    return out


def requirements(job: Job, own: frozenset | set) -> list[dict]:
    rows = []
    for k, need in demand(f"{job.title}\n{job.description}").items():
        if k == "ingilizce":
            continue
        via = [match.SKILLS[t][0] for t in TRANSFER.get(k, ()) if t in own]
        state = "var" if k in own else "aktarilabilir" if via else "yok"
        rows.append({"sart": match.SKILLS[k][0], "onem": need, "durum": state, **({"dayanak": via} if via and state != "var" else {})})
    order = {"zorunlu": 0, "belirsiz": 1, "tercih": 2}
    return sorted(rows, key=lambda r: order[r["onem"]])


def other_degree(text: str) -> bool:
    """Every sentence that names the wanted degree names other departments only."""
    wanted = [p for p in re.split(r"[.;\n•*]", text) if re.search(r"muhendisli[gk]|bolum|fakulte", p) and re.search(r"mezun", p)]
    return bool(wanted) and all(re.search(OTHER_DEGREE, p) and not re.search(OPEN_DEGREE, p) for p in wanted) \
        and match._degree_field(text) != "makine"


def blockers(job: Job, text: str, speaks: frozenset = frozenset()) -> list[str]:
    """Requirements that cannot be met, each stated by the ad itself."""
    out = []
    if job.loc_tier == 5 and re.search(match.WORK_AUTH, text):
        out.append("Vatandaşlık ya da mevcut çalışma izni şart, sponsorluk yok")
    if re.search(match.SPECIAL_QUOTA, text):
        out.append("Özel kontenjan ilanı")
    if re.search(MILITARY, text) and not re.search(MILITARY_OK, text):
        out.append("Tamamlanmış askerlik isteniyor (seninki 07/2028'e kadar tecilli)")
    m = re.search(RESIDENT, text)
    if m and job.work_mode == "uzaktan" and not re.search(HOME, m.group(0)):
        out.append("Uzaktan ama yalnız belirli ülkelerde oturanlara açık")
    if other_degree(text):
        out.append("Yalnız başka bir bölümün mezunu isteniyor")
    out += [f"Zorunlu dil: {g}" for g in match.language_gaps(text) if g not in speaks]
    exp = job.experience or {}
    if exp.get("fit") == "uzak":
        out.append(f"Deneyim: {exp.get('label', '5+ yıl')} isteniyor")
    if (job.education or {}).get("level") == "doktora_zorunlu":
        out.append("Doktora derecesi şart")
    return out


def civil_post(title: str, text: str) -> bool:
    """The ad wants a civil engineer: by the degree sentence, or a "structural" title with building work."""
    if any(re.search(CIVIL_DEGREE, p) and not re.search(r"mechanic|aerospace|aeronautic", p) for p in re.split(r"[.;\n•*]", text)):
        return True
    return "structural" in title and bool(re.search(CIVIL_WORK, text)) and not re.search(NOT_CIVIL_TITLE, title)


def asks_experience(text: str) -> int:
    """How many sentences want an experienced person, unless the ad is open to new graduates."""
    if re.search(NEW_GRAD, text):
        return 0
    return sum(bool(re.search(EXPERIENCED, part)) and not re.search(OPTIONAL, part) for part in re.split(r"[.;\n•·*,]", text))


def permit_note(job: Job) -> str:
    if job.loc_tier != 5:
        return ""
    place = match._lite(job.location)
    if "northern ireland" in place:
        return PERMIT[0][1]
    return next((note for rx, note in PERMIT if re.search(rx, place)), "")


def permit_open(job: Job) -> bool:
    """False for an ad abroad that is silent on sponsorship, unless its country is one the user opened."""
    return job.permit != "gerekli" or permit_note(job).startswith(OPEN_PERMIT)


def assess(job: Job, own: frozenset | set | None = None, speaks: frozenset = frozenset(), proof: bool = False) -> dict:
    """{"sinif", "neden": [...], "engel": [...], "risk": [...], "sartlar": [...]}

    speaks and proof are what-if switches for radar/beceri.py: extra languages, and an English certificate."""
    own = cv_skills() if own is None else own
    text = match._lite(f"{job.title}\n{job.description}")
    title = _norm(job.title)
    engel, risk, neden = blockers(job, text, speaks), [], []
    sartlar = requirements(job, own)
    missing = [r["sart"] for r in sartlar if r["durum"] == "yok" and r["onem"] == "zorunlu"]
    learn = [r["sart"] for r in sartlar if r["durum"] == "aktarilabilir" and r["onem"] != "tercih"]
    exp = job.experience or {}

    if engel:
        cls = "E"
    elif len(job.description) < match.SHORT_TEXT or job.category == "belirsiz":
        cls = "U"
        neden.append("İlan metni yok ya da çok kısa, şartlar bilinmiyor")
    else:
        cls = {"dogrudan": "A", "uygun": "B", "stretch": "C"}.get(job.category, "D")
        worst = lambda a, b: max(a, b)      # noqa: E731  letters sort from best to worst
        if re.search(UNPAID, text) or re.search(NON_MECH_TITLE, title):
            cls = worst(cls, "D")
            neden.append("Ücretsiz staj" if re.search(UNPAID, text) else "Makine mühendisliği dışında bir görev")
        elif job.role_family in WEAK and not re.search(match.MECH_TITLE, title) and (job.education or {}).get("field") != "makine":
            cls = worst(cls, "C")
            neden.append("Görev alanı genel, makine mühendisi açıkça istenmiyor")
        elif re.search(match.DRAFTER + r"|ressam", title):
            cls = worst(cls, "C")
            neden.append("Teknik ressam kadrosu, mühendislik değil")
        if civil_post(title, text):
            cls = worst(cls, "C")
            risk.append("İnşaat/yapı mühendisliği ilanı")
        wants = asks_experience(text)
        if wants:
            cls = worst(cls, "C" if wants >= 2 else "B")
            risk.append("İlan deneyimli aday arıyor (yıl yazmıyor), tam zamanlı deneyimin yok")
        if re.search(OTHER_TOOL, text) and any(re.search(REQUIRED, part) for part in text.split(".") if re.search(OTHER_TOOL, part)):
            cls = worst(cls, "C")
            risk.append("Asıl istenen araç CV'de yok (ör. Blender, PLC)")
        if any(re.search(OTHER_WORK, p) and not re.search(OPTIONAL, p) for p in re.split(r"[.;\n•*]", text)):
            cls = worst(cls, "C")
            risk.append("Asıl istenen iş CV'de yok (ör. Moldflow simülasyonu, yazılım geliştirme)")
        if missing:
            cls = worst(cls, "C" if len(missing) >= 2 else "B")
            risk.append("CV'de olmayan zorunlu şart: " + ", ".join(missing))
        if job.permit == "gerekli":
            cls = worst(cls, "B" if permit_note(job).startswith(OPEN_PERMIT) else "C")
            risk.append("Çalışma izni gerekir, ilan destekten söz etmiyor (şirkete sor)")
        elif job.permit == "sponsor":
            neden.append("İlan vize/taşınma desteği belirtiyor")
        if permit_note(job):
            risk.append(permit_note(job))
            if "B2" in permit_note(job) and not proof:      # sponsorship does not lift the language condition
                cls = worst(cls, "C")
        if exp.get("fit") == "yakin":
            risk.append(f"{exp.get('label')} deneyim isteniyor, tam zamanlı deneyimin yok (stajların ayrı)")
        elif exp.get("fit") == "zor":
            risk.append("Deneyimli aday isteniyor")
        elif exp.get("fit") == "iyi" and not wants:
            neden.append("Yeni mezuna açık")
    if learn:
        risk.append("Aktarılabilir ama CV'de yok: " + ", ".join(learn))
    if str((job.extra or {}).get("applicants", "")).startswith("200"):
        risk.append("200'den fazla başvuru var, rekabet yüksek")
    have = [r["sart"] for r in sartlar if r["durum"] == "var"]
    if have:
        neden.append("CV'de karşılığı olan: " + ", ".join(have[:5]))
    return {"sinif": cls, "neden": neden, "engel": engel, "risk": risk, "sartlar": sartlar}
