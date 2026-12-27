"""Compare job offers with the user's own scores and weights (weighted sum plus sensitivity).

    python -m radar teklif      # first run writes the template cv/ozel/teklifler.yaml

Scores (0-10) are the user's. A criterion that is not scored for every offer is left out and named, never guessed.
The salary score comes from the net amount: 50.000 TL = 5, 80.000 = 8, 100.000 and above = 10.
"""
from __future__ import annotations

import random
from pathlib import Path

import yaml

FILE = Path(__file__).resolve().parents[1] / "cv" / "ozel" / "teklifler.yaml"
NAMES = {"maas": "Maaş", "muhendislik": "Mühendislik içeriği", "ogrenme": "Öğrenme ve mentorluk",
         "yurtdisi": "Yurt dışına giden yol", "lokasyon": "Şehir ve ulaşım", "yuksek_lisans": "Yüksek lisansla uyum"}
TEMPLATE = """# Teklifleri buraya yaz, sonra: python -m radar teklif
# Puanlar 0-10 ve senin. Bilmediğin puanı yazma: o ölçüt hesaba katılmaz.
# Ağırlıklar bir başlangıç önerisi, kendine göre değiştir.
agirliklar: {maas: 25, muhendislik: 25, ogrenme: 20, yurtdisi: 15, lokasyon: 10, yuksek_lisans: 5}
teklifler: []
# teklifler:
#   - ad: Birinci şirket
#     net_maas_tl: 65000      # yurt dışı teklifinde kendi hesapladığın net TL karşılığı
#     puan: {muhendislik: 7, ogrenme: 6, yurtdisi: 4, lokasyon: 8, yuksek_lisans: 9}
"""
TRIALS = 2000


def scores(offer: dict) -> dict:
    out = {k: float(v) for k, v in (offer.get("puan") or {}).items() if v is not None}
    bad = [k for k, v in out.items() if k not in NAMES or not 0 <= v <= 10]
    if bad:
        raise ValueError(f"{offer.get('ad')}: bilinmeyen ölçüt ya da 0-10 dışı puan: {', '.join(bad)}")
    if offer.get("net_maas_tl"):
        out["maas"] = min(10.0, float(offer["net_maas_tl"]) / 10000)
    return out


def total(s: dict, weights: dict, used: list[str]) -> float:
    weight = sum(weights[k] for k in used)
    return sum(weights[k] * s[k] for k in used) / weight if weight else 0.0


def compare(offers: list[dict], weights: dict, seed: int = 1) -> dict:
    unknown = [k for k in weights if k not in NAMES]
    if unknown:
        raise ValueError(f"bilinmeyen ağırlık: {', '.join(unknown)}")
    table = {o["ad"]: scores(o) for o in offers}
    used = [k for k in weights if weights[k] > 0 and all(k in s for s in table.values())]
    left_out = [k for k in weights if weights[k] > 0 and k not in used]
    if not used:
        return {"kullanilan": [], "disarida": left_out, "puan": {}, "donen": [], "kazanma": {}}
    best = lambda w: max(table, key=lambda n: total(table[n], w, used))      # noqa: E731
    winner = best(weights)
    flips = [(k, label, best({**weights, k: weights[k] * factor})) for k in used
             for factor, label in ((0, "yok sayılırsa"), (2, "iki katı olursa")) if factor or len(used) > 1]
    r = random.Random(seed)
    wins = dict.fromkeys(table, 0)
    for _ in range(TRIALS):
        wins[best({k: w * r.uniform(0, 2) for k, w in weights.items()})] += 1
    return {"kullanilan": used, "disarida": left_out,
            "puan": {n: round(total(s, weights, used), 2) for n, s in table.items()},
            "donen": [(k, label, who) for k, label, who in flips if who != winner],
            "kazanma": {n: round(100 * c / TRIALS) for n, c in wins.items()}}


def report(result: dict) -> str:
    if not result["puan"]:
        return "Her teklifte ortak puanlanmış ölçüt yok."
    ranked = sorted(result["puan"], key=lambda n: -result["puan"][n])
    out = [f"{'Teklif':<30}{'puan':>6}{'rastgele ağırlıkta birinci':>30}"]
    out += [f"{n:<30}{result['puan'][n]:>6}{'%' + str(result['kazanma'][n]):>30}" for n in ranked]
    out.append("Hesaba giren: " + ", ".join(NAMES[k] for k in result["kullanilan"]))
    if result["disarida"]:
        out.append("Her teklifte puanı olmadığı için girmeyen: " + ", ".join(NAMES[k] for k in result["disarida"]))
    out += [f"Dikkat: {NAMES[k]} {label}, birinci {who} olur." for k, label, who in result["donen"]]
    if not result["donen"]:
        out.append("Tek bir ölçütü yok saymak ya da ikiye katlamak birinciyi değiştirmiyor.")
    return "\n".join(out)


def run_cli(args) -> int:
    if not FILE.exists():
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(TEMPLATE, encoding="utf-8")
        print(f"Şablon yazıldı: {FILE}")
        return 0
    data = yaml.safe_load(FILE.read_text(encoding="utf-8")) or {}
    if len(data.get("teklifler") or []) < 2:
        print(f"Karşılaştırma için {FILE} içinde en az iki teklif olmalı.")
        return 1
    print(report(compare(data["teklifler"], data["agirliklar"])))
    return 0
