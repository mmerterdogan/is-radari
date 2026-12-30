import { test } from "node:test";
import assert from "node:assert/strict";
import { assess, isPast, nextDeadline, unlock } from "../../site/js/uygun.js";

// synthetic candidate, not a real profile
const me = { gno_lisans: 2.95, gno_yl: null, ales: 70, ielts: null, ingilizce: "B2", almanca: null, derece: "yl_ogrencisi", yas: 24, yayin: 0, deneyim_yil: 0 };
const rec = (...sartlar_liste) => ({ resmi: true, sartlar_liste });
const req = (alan, deger, tur = "zorunlu", extra = {}) => ({ tur, alan, deger, metin: alan, ...extra });

test("GPA is never rounded up", () => {
  assert.equal(assess(rec(req("gno_lisans", 3.0)), me).durum, "uygun_degil");
  assert.equal(assess(rec(req("gno_lisans", 2.95)), me).durum, "uygun");
});

test("an exam not taken is a condition, not eligibility", () => {
  const a = assess(rec(req("ielts", 6.5)), me);
  assert.equal(a.durum, "kosullu");
  assert.deepEqual(a.eksik, ["ielts"]);
  assert.equal(assess(rec(req("ingilizce", "C1")), me).durum, "kosullu");
  assert.equal(assess(rec(req("ingilizce", "B2")), me).durum, "uygun");
});

test("unknown is never treated as met", () => {
  assert.equal(assess(rec(), me).durum, "dogrulanmali");
  assert.equal(assess({ sartlar_liste: [req("ingilizce", "B2")] }, me).durum, "dogrulanmali");   // not on an official page
  assert.equal(assess(rec(req("gno_yl", 3.0)), me).durum, "dogrulanmali");
  assert.equal(assess(rec(req("uyruk", "AB", "zorunlu", { tr_acik: null })), me).durum, "dogrulanmali");
  assert.equal(assess(rec(req("ales", 80, "muaf")), me).durum, "dogrulanmali");
  assert.equal(assess(rec(req("ingilizce", "B2", "bilinmiyor")), me).durum, "dogrulanmali");
});

test("later eligibility, hard blocks and preferences", () => {
  assert.equal(assess(rec(req("derece", "yl_mezunu")), me).durum, "ileride");
  assert.equal(assess(rec(req("derece", "lisans_mezunu")), me).durum, "uygun");
  assert.equal(assess(rec(req("uyruk", "AB", "zorunlu", { tr_acik: false }), req("ielts", 6)), me).durum, "uygun_degil");
  assert.equal(assess(rec(req("yayin", 2, "tercih")), me).durum, "uygun");
});

test("programme and scholarship dates stay separate", () => {
  const item = { son_basvuru: "2027-03-01", burs_son_basvuru: "2027-01-10" };
  assert.deepEqual(nextDeadline(item, "2026-12-28"), { tur: "Burs", tarih: "2027-01-10" });
  assert.deepEqual(nextDeadline(item, "2027-02-01"), { tur: "Başvuru", tarih: "2027-03-01" });
  assert.equal(isPast(item, "2027-04-01"), true);
  assert.equal(isPast({ son_basvuru: "" }, "2027-04-01"), false);
});

test("unlock counts what a change opens", () => {
  const items = [rec(req("ielts", 6.5)), rec(req("gno_lisans", 3.0)), rec(req("ielts", 7))];
  const got = unlock(items, me, "2026-12-28", [["IELTS 6.5", { ielts: 6.5 }]]);
  assert.deepEqual(got, [{ ad: "IELTS 6.5", acilan: 1, iyilesen: 1, toplam: 3 }]);
});
