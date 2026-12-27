// Commands and button presses -> messages and requests. No I/O here.
// The bot only records what was pressed. radar/uzak.py checks every code again before anything is submitted.
export const COMMANDS = [
  ['bugun', 'Bugünün özeti'], ['onay', 'Onayını bekleyen ilanlar'], ['basvurular', 'Son başvurular'],
  ['mulakat', 'Test, video ve görüşmeler'], ['rapor', 'Görüşme oranı'], ['dur', 'Her şeyi durdur'], ['devam', 'Durdurmayı kaldır'],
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
  for (let i = 0; i < list.length; i += 5) {
    const part = list.slice(i, i + 5);
    const text = part.map((j, n) => `<b>${i + n + 1}.</b> ${link(j)}\n${esc([`Sınıf ${j.sinif}`, j.kol, j.yer].filter(Boolean).join(' · '))}${j.risk ? `\n<i>${esc(j.risk)}</i>` : ''}`).join('\n\n');
    out.push(say(`${i ? '' : '<b>Onayını bekleyen ilanlar</b>\n\n'}${text}`,
      part.map((j, n) => [{ text: `✓ ${i + n + 1} Onayla`, callback_data: `o:${j.kod}` }, { text: `✕ ${i + n + 1} İstemiyorum`, callback_data: `g:${j.kod}` }])));
  }
  return out;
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
  if (!digest) return [say('Bilgisayarındaki günlük koşu henüz veri göndermedi.')];

  const asOf = `\n\n<i>Veri: ${esc(digest.zaman.replace('T', ' '))}${requests.dur ? ', sistem durdurulmuş' : ''}</i>`;
  if (name === 'onay') return approvalMessages(ctx);
  if (name === 'bugun') {
    const hand = digest.elle.map((j) => `• ${link(j)} (${esc(j.neden)})`).join('\n');
    const b = digest.basvuru;
    return [say(`<b>Bugün</b>\nOnayını bekleyen: ${waiting(ctx).length} (/onay)\nAçık başvuru: ${b.acik}, toplam ${b.toplam}${hand ? `\n\n<b>En uygunlar, sen göndereceksin</b>\n${hand}` : ''}${asOf}`)];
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
  if ((code !== 'o' && code !== 'g') || !kod) return null;
  if (requests.cevaplar[kod]) return 'Bu düğme kullanılmış';
  const job = (digest?.onay ?? []).find((j) => j.kod === kod);
  if (!job || job.son <= now) return 'Süresi dolmuş, /onay yaz';
  requests.cevaplar[kod] = { karar: code === 'o' ? 'onay' : 'gec', zaman: now, son: job.son };
  return code === 'o' ? '✓ Onayladın' : '✕ İstemedin';
}

/** Answers are kept for a week after their code ends, then dropped. */
export function prune(requests, now) {
  const limit = new Date(Date.parse(`${now}Z`) - 7 * 864e5).toISOString().slice(0, 16);
  for (const [kod, a] of Object.entries(requests.cevaplar)) if (a.son < limit) delete requests.cevaplar[kod];
}
