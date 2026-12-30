// The "Gelişim ve akademik" tab. akademik.json is public; the candidate profile stays in this browser.
// Saved status lives in the tracker state as "akademik:<id>", like before.
import { assess, isPast, nextDeadline, unlock, STATUS, DEGREES } from "./uygun.js";

const SECTIONS = [["basvur", "Başvur"], ["takvim", "Takvim"], ["hazirlik", "Hazırlık"], ["ogrenme", "Öğrenme ve avantajlar"], ["fon", "Fonlar"]];
const APPLY = ["Yüksek lisans programı", "Doktora", "Burs ve program", "Araştırma ve bursiyer"];
const LEARN = ["Eğitim ve sertifika", "Etkinlik ve yarışma", "Yayın ve bildiri", "Öğrenci avantajı"];
const GOALS = [["", "Tümü"], ["yl2027", "2027 güz yüksek lisans"], ["simdi", "Yüksek lisans sırasında"], ["doktora", "Doktora"]];
const STAGES = [["", "Durum…"], ["kaydedildi", "⭐ Kaydedildi"], ["basvuruldu", "📨 Başvuruldu"], ["gizli", "🙈 İlgilenmiyorum"]];
const BADGE = { uygun: "dogrudan", kosullu: "stretch", dogrulanmali: "belirsiz", ileride: "uygun", uygun_degil: "dusuk" };
const MONEY = { tam: "Tam burs", kismi: "Kısmi burs", maasli: "Maaşlı", ucretli: "Ücretli", ucretsiz: "Ücretsiz", bilinmiyor: "Finansman belirsiz" };
const PROFILE = [["gno_lisans", "Lisans ortalaması (4'lük)"], ["gno_yl", "YL ortalaması (henüz yoksa boş)"], ["ales", "ALES"], ["ielts", "IELTS"],
  ["toefl", "TOEFL iBT"], ["yds", "YDS / YÖKDİL"], ["gre", "GRE"], ["yas", "Yaş"], ["yayin", "Yayın sayısı"], ["deneyim_yil", "Tam zamanlı deneyim (yıl)"]];
// days before the deadline
const STEPS = [[45, "Dil sınavı sonucu elde olsun", (a) => a.eksik.length], [30, "Referans mektupları istenmiş olsun"],
  [21, "Transkript, diploma ve tercümeler hazır"], [14, "Niyet mektubu ve CV son hali"], [3, "Başvuruyu gönder"]];
const ALARMS = [30, 14, 7, 3, 1];

export function createAcademic({ esc, entry, fmtDate, today, addDays, icsFile, icsEvent, ls, render }) {
  let data = null;
  let funds = null;
  const ui = { sec: "basvur", hedef: "", durum: "", kat: "", tablo: false, gecmis: false, ...ls.get("akademik-ui", {}) };
  const set = (patch) => { Object.assign(ui, patch); ls.set("akademik-ui", ui); };
  const profile = () => ls.get("aday", null);
  const stage = (o) => entry(`akademik:${o.id}`).stage || "";

  async function load() {
    try { data = await (await fetch("akademik.json", { cache: "no-store" })).json(); }
    catch { data = { items: [], error: true }; }
    render();
  }

  const openItems = () => (data?.items || []).filter((o) => !isPast(o, today()));
  const count = () => (data && !data.error ? openItems().length : null);

  const daysLeft = (d) => Math.round((new Date(d) - new Date(today())) / 864e5);
  function dueText(o) {
    const next = nextDeadline(o, today());
    if (next) {
      const left = daysLeft(next.tarih);
      const at = next.tarih === o.son_basvuru && o.son_basvuru_saat ? ` ${o.son_basvuru_saat} ${o.saat_dilimi || ""}` : "";
      return `<span class="${left <= 14 ? "soon" : ""}">⏳ ${next.tur === "Burs" ? "Burs: " : ""}${esc(fmtDate(next.tarih))}${esc(at)} (${left} gün)${o.tarih_tahmini ? " · yıl teyitsiz" : ""}</span>`;
    }
    if (isPast(o, today())) return "<span>⏳ Kapandı</span>";
    return `<span>⏳ ${esc(o.son_basvuru_metin || (o.tahmini_donem ? `Tahmini dönem: ${o.tahmini_donem}` : "Tarih belirtilmemiş"))}</span>`;
  }

  function verdict(o) {
    const p = profile();
    if (!p) return null;
    return assess(o, p);
  }

  function card(o) {
    const key = `akademik:${o.id}`, st = stage(o), a = verdict(o), f = o.finansman || {};
    const why = a ? [...a.engeller.map((t) => `✕ ${t}`), ...a.eksik.map((t) => `△ ${t}`), ...a.bilinmeyen.map((t) => `? ${t}`)] : [];
    const row = (icon, text) => (text ? `<div class="hint">${icon} ${esc(text)}</div>` : "");
    return `<article class="qrow ${st === "gizli" ? "hidden-job" : ""}" data-acad="${esc(key)}"><div class="qmain">
      <a class="title" href="${esc(o.link)}" target="_blank" rel="noopener">${esc(o.baslik)}</a>
      <div class="company">${esc([o.kurum, o.ulke, o.tur].filter(Boolean).join(" · "))} · ${dueText(o)}</div>
      <div class="company">${a ? `<span class="badge ${BADGE[a.durum]}">${esc(STATUS[a.durum])}</span> · ` : ""}${esc(MONEY[f.durum] || "Finansman belirsiz")}${o.uygunluk ? ` · alan uyumu: ${esc(o.uygunluk)}` : ""}</div>
      ${why.length ? row("", why.join(" · ")) : ""}
      <details><summary class="hint">Ayrıntı${o.kontrol ? ` · kontrol ${esc(fmtDate(o.kontrol))}` : ""}${o.resmi === true ? "" : " · resmî sayfadan doğrulanmadı"}</summary>
        ${row("💶", f.metin)}${row("🧾", o.basvuru_ucreti ? `Başvuru ücreti: ${o.basvuru_ucreti}` : "")}${row("⚠️", o.zorunlu_hizmet)}
        ${row("📋", o.sartlar)}${row("💡", o.gerekce)}
        ${o.kaynak ? `<div class="hint"><a href="${esc(o.kaynak)}" target="_blank" rel="noopener">Kaynak sayfa</a></div>` : ""}</details>
      <div class="actions"><a class="btn primary" href="${esc(o.link)}" target="_blank" rel="noopener">Sayfayı aç</a>
        <select data-acad-stage="${esc(key)}" aria-label="Durum">${STAGES.map(([v, l]) => `<option value="${v}" ${v === st ? "selected" : ""}>${l}</option>`).join("")}</select>
        ${nextDeadline(o, today()) ? `<button class="btn" data-acad-ics="${esc(o.id)}">Takvime ekle</button>` : ""}</div>
    </div></article>`;
  }

  const sortKey = (o) => nextDeadline(o, today())?.tarih || "9999";
  const byDeadline = (a, b) => sortKey(a).localeCompare(sortKey(b));

  function table(items) {
    return `<div style="overflow-x:auto"><table class="runs"><thead><tr><th>Fırsat</th><th>Ülke</th><th>Finansman</th><th>Son tarih</th><th>Uygunluk</th></tr></thead><tbody>${
      items.map((o) => { const a = verdict(o), n = nextDeadline(o, today()); return `<tr><td><a href="${esc(o.link)}" target="_blank" rel="noopener">${esc(o.baslik)}</a></td>
        <td>${esc(o.ulke || "")}</td><td>${esc(MONEY[o.finansman?.durum] || "?")}</td><td>${n ? esc(n.tarih) : esc(o.tahmini_donem || "-")}</td>
        <td>${a ? esc(STATUS[a.durum]) : "-"}</td></tr>`; }).join("")}</tbody></table></div>`;
  }

  const chips = (name, options, value) => `<div class="chips recsub">${options.map(([v, l, n]) =>
    `<button class="chip" data-acad-ui="${name}" data-val="${esc(v)}" aria-pressed="${v === value}">${esc(l)}${n === undefined ? "" : ` (${n})`}</button>`).join("")}</div>`;

  function listSection(cats, q) {
    const base = (ui.gecmis ? data.items : openItems()).filter((o) => cats.includes(o.kategori));
    const match = (o, patch = {}) => {
      const f = { ...ui, ...patch };
      return (!f.hedef || (o.hedef || "simdi") === f.hedef) && (!f.kat || o.kategori === f.kat) && (!f.durum || verdict(o)?.durum === f.durum);
    };
    const kat = cats.includes(ui.kat) ? ui.kat : "";
    const found = base.filter((o) => match(o, { kat }) && (!q || [o.baslik, o.kurum, o.ulke, o.tur, o.alan, o.alan_grubu, o.sartlar].join(" ").toLocaleLowerCase("tr").includes(q)));
    const shown = found.filter((o) => stage(o) !== "gizli").sort(byDeadline);
    const n = (patch) => base.filter((o) => match(o, { kat, ...patch })).length;
    const filters = [
      chips("kat", [["", "Tüm türler", n({ kat: "" })], ...cats.map((c) => [c, c, n({ kat: c })])], kat),
      chips("hedef", GOALS.map(([v, l]) => [v, l, n({ hedef: v })]), ui.hedef),
      profile() ? chips("durum", [["", "Her uygunluk", n({ durum: "" })], ...Object.entries(STATUS).map(([v, l]) => [v, l, n({ durum: v })])], ui.durum)
        : `<div class="hint">Uygunluğu görmek için Hazırlık bölümünde profilini gir.</div>`,
    ].join("");
    const dated = shown.filter((o) => nextDeadline(o, today())), rest = shown.filter((o) => !nextDeadline(o, today()));
    const group = (title, g) => (g.length ? `<div class="group">${esc(title)} (${g.length})</div>${g.map(card).join("")}` : "");
    const body = !shown.length ? `<div class="empty">Bu seçimde fırsat yok.</div>`
      : ui.tablo ? table(shown) : group("Son tarihi belli", dated) + group("Tarih açıklanmadı ya da sürekli", rest);
    return `${filters}<div class="actions"><button class="btn link" data-acad-toggle="tablo">${ui.tablo ? "Kart görünümü" : "Tablo görünümü"}</button>
      <button class="btn link" data-acad-toggle="gecmis">${ui.gecmis ? "Süresi geçenleri gizle" : "Süresi geçenleri göster"}</button></div>${body}`;
  }

  function calendarSection() {
    const dated = openItems().filter((o) => nextDeadline(o, today()) && stage(o) !== "gizli").sort(byDeadline);
    const mine = dated.filter((o) => stage(o));
    const tasks = mine.flatMap((o) => {
      const due = nextDeadline(o, today()).tarih, a = verdict(o) || { eksik: [] };
      return STEPS.filter(([, , when]) => !when || when(a)).map(([days, text]) => ({ gun: addDays(due, -days), text, o }));
    }).sort((a, b) => a.gun.localeCompare(b.gun));
    const line = (o) => { const n = nextDeadline(o, today()); return `<li><b>${esc(fmtDate(n.tarih))}</b> (${daysLeft(n.tarih)} gün) <a href="${esc(o.link)}" target="_blank" rel="noopener">${esc(o.baslik)}</a>${n.tur === "Burs" ? " · burs tarihi" : ""}${o.tarih_tahmini ? " · yıl teyitsiz" : ""}</li>`; };
    return `<div class="actions"><button class="btn" data-acad-ics="*">${mine.length ? "Kaydettiklerimin" : "Tüm"} son tarihlerini takvime ekle</button></div>
      <div class="group">Hazırlık sırası (kaydettiklerin)</div>
      ${tasks.length ? `<ul>${tasks.map((t) => `<li>${t.gun < today() ? "⚠️ " : ""}<b>${esc(fmtDate(t.gun))}</b> ${esc(t.text)} · ${esc(t.o.baslik)}</li>`).join("")}</ul>`
        : `<div class="hint">Bir fırsatı "Kaydedildi" yapınca geriye doğru plan burada çıkar.</div>`}
      <div class="group">Son tarihler (${dated.length})</div><ul>${dated.map(line).join("")}</ul>`;
  }

  function prepSection() {
    const p = profile() || {};
    const field = (k, l) => `<label class="hint">${esc(l)}<br><input type="number" step="any" data-aday="${k}" value="${esc(p[k] ?? "")}"></label>`;
    const select = (k, l, options) => `<label class="hint">${esc(l)}<br><select data-aday="${k}">${["", ...options].map((v) =>
      `<option value="${v}" ${v === (p[k] ?? "") ? "selected" : ""}>${esc(v.replace(/_/g, " ") || "-")}</option>`).join("")}</select></label>`;
    const rows = profile() ? unlock(data.items, p, today()).filter((r) => r.acilan || r.iyilesen) : [];
    return `<div class="qhead"><b>Profilin</b> <span class="hint">· yalnız bu tarayıcıda saklanır, siteye ya da repoya yazılmaz.</span>
        <div class="fgrid">${PROFILE.map(([k, l]) => field(k, l)).join("")}
        ${select("ingilizce", "İngilizce seviyesi", ["A2", "B1", "B2", "C1", "C2"])}${select("almanca", "Almanca seviyesi", ["A1", "A2", "B1", "B2", "C1"])}
        ${select("derece", "Şu anki derece", DEGREES)}</div></div>
      <div class="group">Neyi alırsan ne açılır</div>
      ${rows.length ? `<table class="runs"><thead><tr><th>Değişiklik</th><th>Tam uygun hale gelen</th><th>Bir eksiği kapanan</th></tr></thead><tbody>${
        rows.map((r) => `<tr><td>${esc(r.ad)}</td><td>${r.acilan}</td><td>${r.iyilesen}</td></tr>`).join("")}</tbody></table>
        <div class="hint">Listedeki ${rows[0].toplam} açık kayda göre sayım. Kabul ya da burs olasılığı değildir.</div>`
        : `<div class="hint">${profile() ? "Bu listede şartı değişecek kayıt yok." : "Profilini girince burada sayılar çıkar."}</div>`}`;
  }

  async function loadFunds() {
    try { funds = await (await fetch("fonlar.json", { cache: "no-store" })).json(); }
    catch { funds = { items: [] }; }
    render();
  }

  function fundSection(q) {
    if (!funds) { loadFunds(); return `<div class="empty">Yükleniyor…</div>`; }
    const rows = (funds.items || []).filter((f) => !q || [f.baslik, f.yurutucu, f.kurum, f.konu].join(" ").toLocaleLowerCase("tr").includes(q));
    return `<div class="hint">Yeni fonlanan ABD (NSF) projeleri. Fon, o grubun öğrenci alabileceğine işarettir, açık pozisyon değildir${funds.updated ? ` · ${esc(fmtDate(funds.updated))}` : ""}.</div>${
      rows.map((f) => `<article class="qrow"><div class="qmain"><a class="title" href="${esc(f.link)}" target="_blank" rel="noopener">${esc(f.baslik)}</a>
        <div class="company">${esc([f.yurutucu, f.kurum].filter(Boolean).join(" · "))}</div>
        <div class="hint">${esc(f.konu)}${f.bitis ? ` · bitiş ${esc(f.bitis.slice(0, 7))}` : ""}</div></div></article>`).join("") || `<div class="empty">Kayıt yok.</div>`}`;
  }

  function view(search) {
    if (!data) { load(); return `<div class="empty">Yükleniyor…</div>`; }
    if (data.error) return `<div class="empty">Akademik fırsatlar yüklenemedi (akademik.json).</div>`;
    const q = search.trim().toLocaleLowerCase("tr");
    const head = `<div class="qhead"><b>Gelişim ve akademik fırsatlar</b> <span class="hint">· son güncelleme ${esc(fmtDate(data.updated))}</span>
      ${chips("sec", SECTIONS.map(([v, l]) => [v, l]), ui.sec)}</div>`;
    const body = ui.sec === "fon" ? fundSection(q) : ui.sec === "takvim" ? calendarSection() : ui.sec === "hazirlik" ? prepSection() : listSection(ui.sec === "ogrenme" ? LEARN : APPLY, q);
    return head + body;
  }

  function exportIcs(id) {
    const open = openItems().filter((o) => nextDeadline(o, today()));
    let picked = open.filter((o) => o.id === id);
    if (id === "*") {
      const saved = open.filter((o) => stage(o) && stage(o) !== "gizli");
      picked = saved.length ? saved : open;
    }
    const events = picked.flatMap((o) => {
      const n = nextDeadline(o, today());
      const lines = icsEvent({ uid: `${o.id}@is-radari`, allDay: true, start: n.tarih, title: `Son başvuru: ${o.baslik}`, desc: o.link });
      const alarms = ALARMS.flatMap((d) => ["BEGIN:VALARM", `TRIGGER:-P${d}D`, "ACTION:DISPLAY", `DESCRIPTION:${d} gün kaldı`, "END:VALARM"]);
      return [...lines.slice(0, -1), ...alarms, "END:VEVENT"];
    });
    if (events.length) icsFile(id === "*" ? "akademik-son-tarihler.ics" : `son-basvuru-${id}.ics`, events);
  }

  // returns true when the click belonged to this tab
  function click(t) {
    const d = t.dataset || {};
    if (d.acadUi) set({ [d.acadUi]: d.val });
    else if (d.acadToggle) set({ [d.acadToggle]: !ui[d.acadToggle] });
    else if (d.acadIcs) { exportIcs(d.acadIcs); return true; }
    else return false;
    render();
    return true;
  }

  function change(t) {
    const key = t.dataset?.aday;
    if (!key) return false;
    const value = t.value.trim();
    const p = { ...(profile() || {}) };
    if (value === "") delete p[key];
    else p[key] = t.type === "number" ? Number(value) : value;
    ls.set("aday", p);
    render();
    return true;
  }

  return { load, view, count, click, change, get loaded() { return data !== null; } };
}
