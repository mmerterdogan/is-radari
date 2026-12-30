// Eligibility for academic opportunities, shared by the site, the Telegram bot and the tests.
// Pure functions. The candidate profile is never in this repo: the site keeps it in localStorage.

export const STATUS = {
  uygun: "Uygun", kosullu: "Koşullu", dogrulanmali: "Doğrulanmalı", ileride: "İleride uygun", uygun_degil: "Uygun değil",
};
const RANK = ["uygun", "kosullu", "dogrulanmali", "ileride", "uygun_degil"];   // the worst requirement wins
export const DEGREES = ["lisans_ogrencisi", "lisans_mezunu", "yl_ogrencisi", "yl_mezunu", "doktora_ogrencisi"];
const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];

export const FIELDS = {
  gno_lisans: "Lisans ortalaması", gno_yl: "YL ortalaması", ales: "ALES", ielts: "IELTS", toefl: "TOEFL", yds: "YDS/YÖKDİL",
  ingilizce: "İngilizce", almanca: "Almanca", gre: "GRE", derece: "Derece", uyruk: "Uyruk", yas: "Yaş",
  deneyim_yil: "Deneyim (yıl)", yayin: "Yayın", diger: "Diğer",
};

const num = (v) => (v === null || v === undefined || v === "" || Number.isNaN(Number(v)) ? null : Number(v));
const level = (v) => LEVELS.indexOf(String(v || "").toUpperCase());

// One requirement against the profile. Returns the status it forces.
function judge(req, p) {
  const need = req.deger, have = p[req.alan];
  switch (req.alan) {
    case "gno_lisans":                       // fixed once graduated, never rounded
      if (num(need) === null || num(have) === null) return "dogrulanmali";
      return num(have) >= num(need) ? "uygun" : "uygun_degil";
    case "gno_yl":
      if (num(need) === null || num(have) === null) return "dogrulanmali";
      return num(have) >= num(need) ? "uygun" : "uygun_degil";
    case "ales": case "ielts": case "toefl": case "yds":   // an exam can still be taken
      if (num(need) === null) return num(have) === null ? "kosullu" : "dogrulanmali";
      return num(have) !== null && num(have) >= num(need) ? "uygun" : "kosullu";
    case "gre":
      if (num(have) === null) return "kosullu";
      return num(need) === null || num(have) >= num(need) ? "uygun" : "kosullu";
    case "ingilizce": case "almanca":
      if (level(need) < 0) return "dogrulanmali";
      return level(have) >= level(need) ? "uygun" : "kosullu";
    case "derece":
      if (!DEGREES.includes(need) || !DEGREES.includes(have)) return "dogrulanmali";
      return DEGREES.indexOf(have) >= DEGREES.indexOf(need) ? "uygun" : "ileride";
    case "uyruk":
      if (req.tr_acik === true) return "uygun";
      return req.tr_acik === false ? "uygun_degil" : "dogrulanmali";
    case "yas":
      if (num(need) === null || num(have) === null) return "dogrulanmali";
      return num(have) <= num(need) ? "uygun" : "uygun_degil";
    case "deneyim_yil": case "yayin":
      if (num(need) === null) return "dogrulanmali";
      return (num(have) || 0) >= num(need) ? "uygun" : "ileride";
    default:
      return "kosullu";                      // free text condition the user has to check
  }
}

export function assess(item, profile) {
  const out = { durum: "uygun", engeller: [], eksik: [], bilinmeyen: [] };
  const worse = (s) => { if (RANK.indexOf(s) > RANK.indexOf(out.durum)) out.durum = s; };
  const list = item.sartlar_liste || [];
  if (!list.length) { worse("dogrulanmali"); out.bilinmeyen.push("Şartlar çıkarılmadı"); }
  if (item.resmi !== true) { worse("dogrulanmali"); out.bilinmeyen.push("Resmî sayfadan doğrulanmadı"); }
  for (const req of list) {
    if (req.tur === "tercih") continue;
    const text = req.metin || FIELDS[req.alan] || req.alan;
    let s = req.tur === "bilinmiyor" ? "dogrulanmali" : judge(req, profile || {});
    if (req.tur === "muaf" && s !== "uygun") s = "dogrulanmali";       // an exemption may apply
    if (s === "uygun") continue;
    worse(s);
    (s === "uygun_degil" ? out.engeller : s === "dogrulanmali" ? out.bilinmeyen : out.eksik).push(text);
  }
  return out;
}

// The next date that can still be missed: programme and scholarship dates are separate.
export function nextDeadline(item, today) {
  const dates = [["Başvuru", item.son_basvuru], ["Burs", item.burs_son_basvuru]]
    .filter(([, d]) => d && d >= today).sort((a, b) => a[1].localeCompare(b[1]));
  return dates.length ? { tur: dates[0][0], tarih: dates[0][1] } : null;
}

export const isPast = (item, today) => !!(item.son_basvuru || item.burs_son_basvuru) && !nextDeadline(item, today);

export const SCENARIOS = [
  ["IELTS 6.5", { ielts: 6.5 }], ["IELTS 7.0", { ielts: 7 }], ["IELTS 7.5", { ielts: 7.5 }], ["TOEFL 90", { toefl: 90 }],
  ["ALES 80", { ales: 80 }], ["ALES 90", { ales: 90 }], ["GRE girilmiş", { gre: 320 }], ["YL ortalaması 3.50", { gno_yl: 3.5 }],
  ["1 yayın", { yayin: 1 }], ["Almanca B1", { almanca: "B1" }], ["1 yıl deneyim", { deneyim_yil: 1 }], ["YL mezunu", { derece: "yl_mezunu" }],
];

// How many open records get better if one thing about the profile changed. A count, not a probability.
export function unlock(items, profile, today, scenarios = SCENARIOS) {
  const open = items.filter((i) => !isPast(i, today));
  const before = open.map((i) => assess(i, profile));
  const missing = (a) => a.engeller.length + a.eksik.length + a.bilinmeyen.length;
  return scenarios.map(([ad, change]) => {
    const after = open.map((i) => assess(i, { ...profile, ...change }));
    return {
      ad,
      acilan: after.filter((a, n) => a.durum === "uygun" && before[n].durum !== "uygun").length,
      iyilesen: after.filter((a, n) => missing(a) < missing(before[n])).length,
      toplam: open.length,
    };
  }).sort((a, b) => b.acilan - a.acilan || b.iyilesen - a.iyilesen);
}
