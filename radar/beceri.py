"""What should the user learn next? Counted from the open ads, no opinion.

    python -m radar beceri [--saat 40]

For every skill the CV does not have: how many realistic ads name it, how many call it mandatory, and in how many it is
the only mandatory skill missing. Also what really keeps ads out of A/B, because that is rarely a tool.
"""
from __future__ import annotations

import copy
import re
from collections import Counter

from . import match, uygunluk
from .models import Job

# Rough hours to a level one can show in an interview, given SolidWorks and ANSYS experience. Estimates, not measured.
HOURS = {"autocad": 12, "inventor": 12, "nx": 25, "catia": 25, "creo": 25, "sap": 6, "plm": 6, "fmea": 6, "apqp": 6, "sixsigma": 16,
         "cfd": 30, "abaqus": 20, "nastran": 20, "hypermesh": 20, "lsdyna": 25, "python": 20, "plc": 25, "cpp": 40, "kaynak": 10, "sac": 10, "fusion": 8}
KEY = {label: key for key, (label, _) in match.SKILLS.items()}
LANGUAGE = "Zorunlu dil: "
FEWEST_ADS = 3      # fewer mandatory mentions than this is noise


# what-if list the user asked about; GD&T is already in the CV ("tolerans") and is reported as such
SCENARIOS = ("hypermesh", "abaqus", "lsdyna", "catia", "nx", "cfd", "python", "sap", "fmea", "tolerans")
LANGUAGES = ("Almanca",)
FLUENT = (r"(fluen\w*|advanced|excellent)[^.;\n]{0,30}english|english[^.;\n]{0,30}(fluen|advanced|\bc1\b|\bc2\b)|"
          r"ingilizce[^.;\n]{0,30}(ileri|cok iyi|akici)|(ileri|cok iyi) (duzey|seviye|derecede)[^.;\n]{0,15}ingilizce")


def scenarios(jobs: list[Job], own: frozenset | None = None) -> dict:
    """How many more open ads would be A or B with one thing added. More ads to apply to, not a promise of a job.

    The matcher is run again on a copy of each ad with the changed profile, because a skill or a language changes the
    category too, not only the list of missing requirements."""
    own = uygunluk.cv_skills() if own is None else own

    def queued(job: Job, skill: str = "", speaks: str = "", proof: bool = False) -> bool:
        profile = match.Profile(skills=set(own) | ({skill} if skill else set()))
        profile.languages |= {code for code, name in match.LANG_NAME.items() if name == speaks}
        ad = match.analyze(copy.deepcopy(job), profile)
        return uygunluk.assess(ad, profile.skills, frozenset({speaks}), proof)["sinif"] in uygunluk.QUEUE

    texts = [(j, match._lite(f"{j.title}\n{j.description}")) for j in jobs]
    now = {j.id: uygunluk.assess(j, own)["sinif"] in uygunluk.QUEUE for j in jobs}
    before: dict[str, bool] = {}            # the matcher is slow: only run it for ads the change can touch

    def gained(candidates, **change) -> int:
        n = 0
        for j in candidates:
            if now[j.id]:
                continue
            if j.id not in before:
                before[j.id] = queued(j)
            n += not before[j.id] and queued(j, **change)
        return n

    rows = [{"ad": match.SKILLS[k][0], "var": k in own,
             "kazanc": 0 if k in own else gained([j for j, text in texts if re.search(match.SKILLS[k][1], text)], skill=k)}
            for k in SCENARIOS]
    for lang in LANGUAGES:
        asking = [j for j, text in texts if lang in match.language_gaps(text) or match.LANG_NAME.get(match.ad_language(j)) == lang]
        rows.append({"ad": f"{lang} (ilanın istediği düzey)", "var": False, "kazanc": gained(asking, speaks=lang)})
    certificate = [j for j in jobs if "B2" in uygunluk.permit_note(j)]
    rows.append({"ad": "İngilizce B2 belgesi", "var": False, "kazanc": gained(certificate, proof=True)})
    fluent = [j for j, text in texts if re.search(FLUENT, text)]
    return {"ab": sum(now.values()), "satirlar": sorted(rows, key=lambda r: -r["kazanc"]),
            "akici": len(fluent), "akici_ab": sum(now[j.id] for j in fluent)}


STRUCTURAL = ("+0 çoğunlukla kuralın yapısından: tek bir zorunlu becerisi eksik ilan zaten B sayılır. "
              "Öğrenmenin işe yaramadığı anlamına gelmez.")


def scenario_report(s: dict) -> str:
    out = [f"Senaryo: bugün A/B {s['ab']} ilan. Tek bir şey eklenseydi kaç ilan daha A/B olurdu (işe alınma vaadi değil):"]
    out += [f"  {r['ad']:<34}{'CV\'de zaten var' if r['var'] else '+' + str(r['kazanc'])}" for r in s["satirlar"]]
    out.append(f"  {STRUCTURAL}")
    out.append("  CATIA, NX, HyperMesh, Abaqus gibi araçlar kurallarda 'aktarılabilir' sayılır, sınıfı zaten düşürmez: "
               "+0, işverenin de öyle gördüğü anlamına gelmez.")
    out.append(f"  Akıcı ya da ileri İngilizce isteyen ilan: {s['akici']} ({s['akici_ab']} tanesi A/B). Kurallar bunu engel saymıyor.")
    return "\n".join(out)


def short(reason: str) -> str:
    return re.split(r"[:(,]", reason)[0].strip()


def measure(jobs: list[Job], own: frozenset | None = None) -> dict:
    own = uygunluk.cv_skills() if own is None else own
    named, must, only = Counter(), Counter(), Counter()
    classes, held, blocked, languages = Counter(), Counter(), Counter(), Counter()
    for j in jobs:
        a = uygunluk.assess(j, own)
        classes[a["sinif"]] += 1
        if a["sinif"] == "E" and len(a["engel"]) == 1:             # nothing else stands in the way
            blocked[short(a["engel"][0])] += 1
            if a["engel"][0].startswith(LANGUAGE):
                languages[a["engel"][0].removeprefix(LANGUAGE)] += 1
        if a["sinif"] not in "ABC":
            continue
        if a["sinif"] == "C":
            held.update({short(r) for r in a["risk"]})
        missing = [r for r in a["sartlar"] if r["durum"] != "var"]
        named.update(KEY[r["sart"]] for r in missing)
        hard = [KEY[r["sart"]] for r in missing if r["onem"] == "zorunlu"]
        must.update(hard)
        if len(hard) == 1:
            only[hard[0]] += 1
    rows = [{"beceri": k, "ad": match.SKILLS[k][0], "gecen": n, "zorunlu": must[k], "tek": only[k], "saat": HOURS.get(k, 20)}
            for k, n in named.items()]
    return {"ilan": sum(classes[c] for c in "ABC"), "siniflar": dict(classes), "tutan": held.most_common(5), "engeller": blocked.most_common(5),
            "diller": languages.most_common(6), "satirlar": sorted(rows, key=lambda r: (-r["zorunlu"], -r["tek"], -r["gecen"]))}


def plan(rows: list[dict], hours: int) -> list[dict]:
    """Fill the hours with the skills that are mandatory most often per hour of study."""
    out = []
    for r in sorted(rows, key=lambda r: -(r["zorunlu"] + r["tek"]) / r["saat"]):
        if r["saat"] <= hours and r["zorunlu"] >= FEWEST_ADS:
            out.append(r)
            hours -= r["saat"]
    return out


def report(m: dict, hours: int) -> str:
    out = [f"{m['ilan']} gerçekçi açık ilan (A, B, C). 'Tek eksik' = zorunlu şartlardan yalnız bunun eksik olduğu ilan.", "",
           f"{'Beceri':<34}{'geçen':>7}{'zorunlu':>9}{'tek eksik':>11}{'~saat':>7}"]
    out += [f"{r['ad']:<34}{r['gecen']:>7}{r['zorunlu']:>9}{r['tek']:>11}{r['saat']:>7}" for r in m["satirlar"][:15]]
    out += ["", f"{hours} saat için (saatler tahmin):"] + [f"  {r['saat']:>3} sa  {r['ad']}" for r in plan(m["satirlar"], hours)]
    out += ["", f"C sınıfındaki {m['siniflar'].get('C', 0)} ilanın riskleri (bir ilanda birden çok olabilir):"] + [f"  {n:>4}  {k}" for k, n in m["tutan"]]
    out += ["", "Tek engeli bu olan elenmiş ilanlar:"] + [f"  {n:>4}  {k}" for k, n in m["engeller"]]
    if m["diller"]:
        out += ["  Diller: " + ", ".join(f"{k} {n}" for k, n in m["diller"])]
    return "\n".join(out)


def run_cli(args) -> int:
    from . import oto
    jobs = [j for j in oto.all_jobs() if not j.closed]
    print(report(measure(jobs), args.saat))
    print()
    print(scenario_report(scenarios(jobs)))
    return 0
