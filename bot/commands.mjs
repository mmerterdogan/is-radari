// Commands and button presses -> messages and requests. No I/O here.
// The bot only records what was pressed. radar/uzak.py checks every code again before anything is submitted.
import { assess, nextDeadline, STATUS } from '../site/js/uygun.js';

export const COMMANDS = [
  ['bugun', 'Bugünün özeti'], ['onay', 'Onayını bekleyen ilanlar'], ['basvurular', 'Son başvurular'],
  ['tarihler', 'Akademik son tarihler'], ['uygun', 'Uygun olabileceğin burs ve programlar'],
  ['temas', 'Bağlantı isteği önerileri'], ['mulakat', 'Test, video ve görüşmeler'], ['rapor', 'Görüşme oranı'], ['dur', 'Her şeyi durdur'], ['devam', 'Durdurmayı kaldır'],
];

export const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const say = (text, keyboard = []) => ({ text, keyboard });
const link = (j) => (/^https?:\/\//i.test(j.url ?? '') ? `<a href="${esc(j.url)}">${esc(j.sirket)} - ${esc(j.baslik)}</a>` : `${esc(j.sirket)} - ${esc(j.baslik)}`);

export const help = () => say(`<b>Komutlar</b>\n${COMMANDS.map(([c, d]) => `/${c} – ${d}`).join('\n')}\n\nOnay düğmeleri 3 gün geçerli ve tek kullanımlık. Onayladıkların, bilgisayarındaki bir sonraki günlük koşuda gönderilir.`);

/** Ads that can still be answered. */
export const waiting = ({ digest, requests, now }) => (digest?.onay ?? []).filter((j) => j.son > now && !requests.cevaplar[j.kod]);

export function approvalMessages(ctx) {
  const list = waiting(ctx);
  if (!list.length) return [say('Onayını bekleyen ilan yok.')];
  const out = [];
  // ads that need a single decision come first and never share a message with a "hepsini onayla" button
  const groups = [list.filter((j) => j.mod !== 'toplu'), list.filter((j) => j.mod === 'toplu')];
  const parts = groups.flatMap((g) => Array.from({ length: Math.ceil(g.length / 5) }, (_, k) => g.slice(k * 5, k * 5 + 5)));
  let i = 0;
  for (const part of parts) {
    const all = part.length > 1 && part[0].mod === 'toplu';
    const text = part.map((j, n) => `<b>${i + n + 1}.</b> ${link(j)}\n${esc([`Sınıf ${j.sinif}`, j.kol, j.yer].filter(Boolean).join(' · '))}${j.risk ? `\n<i>${esc(j.risk)}</i>` : ''}`).join('\n\n');
    out.push(say(`${i ? '' : '<b>Onayını bekleyen ilanlar</b>\n\n'}${text}`,
      part.map((j, n) => [{ text: `✓ ${i + n + 1} Onayla`, callback_data: `o:${j.kod}` }, { text: `✕ ${i + n + 1} İstemiyorum`, callback_data: `g:${j.kod}` }]).concat(all ? [[{ text: '✓ Bu mesajda kalanların hepsini onayla', callback_data: 'h' }]] : [])));
    i += part.length;
  }
  return out;
}

/** People to send a plain connection request to. Never a message text; the user clicks on LinkedIn. */
export function contactMessages({ digest, requests }) {
  const list = (digest?.temas ?? []).filter((t) => !requests.temas?.[t.kod]);
  if (!list.length) return [say('Bu hafta bağlantı isteği önerisi yok.')];
  return list.map((t) => say([
    `<b>${esc(t.ad)}</b>, ${esc(t.sirket)}${t.unvan ? `\n${esc(t.unvan)}` : ''}`,
    esc([t.neden, t.pozisyon].filter(Boolean).join(' · ')),
    t.dogrulandi ? '' : '⚠️ Doğrulanmadı, önce profilinde hâlâ orada çalıştığına bak.',
  ].filter(Boolean).join('\n\n'), [[
    ...(/^https:\/\/www\.linkedin\.com\/in\//.test(t.linkedin ?? '') ? [{ text: 'Profili aç', url: t.linkedin }] : []),
    { text: '✓ İstek attım', callback_data: `y:${t.kod}` }]]));
}

const APPLY = ['Yüksek lisans programı', 'Doktora', 'Burs ve program', 'Araştırma ve bursiyer'];

/** Open things one applies to, nearest date first. */
const dated = ({ akademik, now }) => (akademik?.items ?? []).filter((x) => APPLY.includes(x.kategori))
  .map((x) => ({ x, next: nextDeadline(x, now.slice(0, 10)) })).filter((r) => r.next)
  .sort((a, b) => a.next.tarih.localeCompare(b.next.tarih));

const academicLine = ({ x, next }) => `• <b>${next.tarih.slice(8)}.${next.tarih.slice(5, 7)}</b>${x.tarih_tahmini ? ' (yıl teyitsiz)' : ''} <a href="${esc(x.link)}">${esc(String(x.baslik).slice(0, 80))}</a>`;

function academicMessage(name, ctx) {
  if (name === 'tarihler') {
    const rows = dated(ctx).filter((r) => r.x.uygunluk !== 'Stretch').slice(0, 12);
    return say(rows.length ? `<b>Akademik son tarihler</b>\n${rows.map(academicLine).join('\n')}` : 'Tarihi belli açık bir fırsat yok.');
  }
  const profile = ctx.digest?.aday;
  if (!profile) return say('Profilin henüz gelmedi. Bilgisayarındaki günlük koşudan sonra çalışır.');
  const rows = dated(ctx).map((r) => ({ ...r, a: assess(r.x, profile) })).filter((r) => r.a.durum === 'uygun' || r.a.durum === 'kosullu').slice(0, 10);
  return say(rows.length ? `<b>Uygun olabileceklerin</b>\n${rows.map((r) => `${academicLine(r)}\n${esc(STATUS[r.a.durum])}${r.a.eksik.length ? `: ${esc(r.a.eksik.join(', ').slice(0, 160))}` : ''}`).join('\n\n')}\n\n<i>Şartları başvurmadan önce sayfadan kontrol et.</i>` : 'Tarihi belli, uygun görünen bir fırsat yok. Sitedeki listede tarihsiz olanlar da var.');
}

export function command(text, ctx) {
  const { digest, requests, now } = ctx;
  const name = text.trim().split(/\s+/)[0].toLocaleLowerCase('tr').replace(/^\//, '').split('@')[0]
    .replace(/ü/g, 'u').replace(/ı/g, 'i').replace(/ş/g, 's');
  if (name === 'dur') {
    requests.dur = now;
    return [say('Durduruldu. Mail okuma, CV hazırlama ve gönderim yapılmayacak. Başlamış bir form yarıda kesilmez, sonrakine geçilmez. Sürdürmek için /devam')];
  }
  if (name === 'devam') {
    const was = requests.dur;
    requests.dur = null;
    return [say(was ? 'Durdurma kaldırıldı, bir sonraki günlük koşu normal çalışır.' : 'Zaten çalışıyor.')];
  }
  if (name === 'start' || name === 'yardim' || name === 'help') return [help()];
  if (!COMMANDS.some(([c]) => c === name)) return [say('Bu komutu bilmiyorum. /yardim yazarak listeyi görebilirsin.')];
  if (name === 'tarihler' || name === 'uygun') return [academicMessage(name, ctx)];
  if (!digest) return [say('Bilgisayarındaki günlük koşu henüz veri göndermedi.')];

  const asOf = `\n\n<i>Veri: ${esc(digest.zaman.replace('T', ' '))}${requests.dur ? ', sistem durdurulmuş' : ''}</i>`;
  if (name === 'onay') return approvalMessages(ctx);
  if (name === 'temas') return contactMessages(ctx);
  if (name === 'bugun') {
    const hand = digest.elle.map((j) => `• ${link(j)} (${esc(j.neden)})`).join('\n');
    const b = digest.basvuru;
    return [say(`<b>Bugün</b>\nOnayını bekleyen: ${waiting(ctx).length} (/onay)\nAçık başvuru: ${b.acik}, toplam ${b.toplam}\nBağlantı isteği önerisi: ${(digest.temas ?? []).filter((t) => !requests.temas?.[t.kod]).length} (/temas)${hand ? `\n\n<b>En uygunlar, sen göndereceksin</b>\n${hand}` : ''}${asOf}`)];
  }
  if (name === 'basvurular') {
    return [say(`<b>Son hareketler</b>\n${digest.basvuru.son.map((a) => `• ${esc(a.sirket)}${a.pozisyon ? ` - ${esc(a.pozisyon)}` : ''}: ${esc(a.durum)}${a.tarih ? ` (başvuru ${esc(a.tarih)})` : ''}`).join('\n') || 'Kayıt yok.'}${asOf}`)];
  }
  if (name === 'mulakat') {
    return [say(`<b>Test, video ve görüşmeler</b>\n${digest.adim.map((s) => `• ${esc(s.sirket)}${s.pozisyon ? ` - ${esc(s.pozisyon)}` : ''}: ${esc(s.tur)}, ${s.zaman ? `<b>${esc(s.zaman)}</b>` : `mail ${esc(s.tarih)}, zaman mailde yok`}`).join('\n') || 'Açık bir davet yok.'}${asOf}`)];
  }
  const r = digest.rapor;
  return [say(`<b>Görüşme oranı</b>\nSüresi dolan ${r.olgun} başvurudan ${r.gorusme} görüşme. Gerçek oran büyük ihtimalle %${esc(String(r.ust).replace('.', ','))} altında.\nHenüz erken: ${r.bekleyen} başvuru.${asOf}`)];
}

/** Record a button press once. Returns the text the pressed row should show. */
export function press(data, { digest, requests, now }) {
  const [code, kod] = String(data).split(':');
  if (code === 'y') {
    if (!(digest?.temas ?? []).some((t) => t.kod === kod)) return 'Eski liste, /temas yaz';
    requests.temas = { ...requests.temas, [kod]: requests.temas?.[kod] ?? { zaman: now } };
    return '✓ İstek atıldı';
  }
  if ((code !== 'o' && code !== 'g') || !kod) return null;
  if (requests.cevaplar[kod]) return 'Bu düğme kullanılmış';
  const job = (digest?.onay ?? []).find((j) => j.kod === kod);
  if (!job || job.son <= now) return 'Süresi dolmuş, /onay yaz';
  requests.cevaplar[kod] = { karar: code === 'o' ? 'onay' : 'gec', zaman: now, son: job.son };
  return code === 'o' ? '✓ Onayladın' : '✕ İstemedin';
}

/** "Approve the rest of this message": exactly the unanswered codes whose buttons are in that message. */
export function pressAll(rows, ctx) {
  const codes = rows.flat().map((b) => b.callback_data).filter((d) => d?.startsWith('o:'));
  return new Map(codes.filter((d) => (ctx.digest?.onay ?? []).some((j) => `o:${j.kod}` === d && j.mod === 'toplu')).map((d) => [d, press(d, ctx)]));
}

/** Answers are kept for a week after their code ends, then dropped. */
export function prune(requests, now) {
  const limit = new Date(Date.parse(`${now}Z`) - 7 * 864e5).toISOString().slice(0, 16);
  for (const [kod, a] of Object.entries(requests.cevaplar)) if (a.son < limit) delete requests.cevaplar[kod];
  const old = new Date(Date.parse(`${now}Z`) - 60 * 864e5).toISOString().slice(0, 16);
  for (const [kod, t] of Object.entries(requests.temas ?? {})) if (t.zaman < old) delete requests.temas[kod];
}
