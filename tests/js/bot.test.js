import test from 'node:test';
import assert from 'node:assert/strict';
import { run } from '../../bot/poll.mjs';

const OWNER = '42';
const date = new Date('2026-12-27T07:30:00Z'); // 10:30 in Istanbul
const job = (kod, extra = {}) => ({ id: `x:${kod}`, kod, baslik: 'CAE <Engineer>', sirket: 'Acme', url: 'https://x/1', sinif: 'A', kol: 'İdeal', yer: 'Bursa', risk: '', son: '2026-12-30T10:00', ...extra });
const digest = (onay) => ({ zaman: '2026-12-27T10:05', onay, elle: [], basvuru: { toplam: 3, acik: 2, son: [] }, adim: [], rapor: { olgun: 2, gorusme: 0, bekleyen: 1, ust: 9.5 } });
const text = (t, id = OWNER) => ({ update_id: 1, message: { chat: { id }, from: { id }, text: t } });
const button = (data, id = OWNER, chat = OWNER) => ({ update_id: 2, callback_query: { id: 'q', data, from: { id }, message: { message_id: 9, chat: { id: chat }, reply_markup: { inline_keyboard: [[{ text: '✓ 1 Onayla', callback_data: data }]] } } } });

function world(updates, files = {}, failWrite = false) {
  const sent = []; const calls = [];
  return {
    sent, calls, files,
    args: {
      chatId: OWNER, date,
      store: { read: async (n, f) => structuredClone(files[n] ?? f), write: async (n, v) => { if (failWrite) throw new Error('409'); files[n] = structuredClone(v); } },
      tg: { call: async (m, b) => { calls.push([m, b]); return m === 'getUpdates' && b.offset === undefined ? structuredClone(updates) : true; }, send: async (id, m) => sent.push([id, m]) },
    },
  };
}
const seen = { ozet: '2026-12-27T10:05', komut: true, son: date.toISOString() };

test('owner approval is stored once', async () => {
  const w = world([button('o:abc')], { 'ozet.json': digest([job('abc')]), 'bot.json': seen });
  await run(w.args);
  assert.equal(w.files['istekler.json'].cevaplar.abc.karar, 'onay');
  const again = world([button('g:abc')], w.files);
  await run(again.args);
  assert.equal(again.files['istekler.json'].cevaplar.abc.karar, 'onay');
});

test('strangers are ignored, also when they press a button in the owner chat', async () => {
  const w = world([text('/dur', '7'), button('o:abc', '7'), button('o:abc', '7', '7')], { 'ozet.json': digest([job('abc')]), 'bot.json': seen });
  const r = await run(w.args);
  assert.equal(r.handled, 0);
  assert.equal(w.files['istekler.json'], undefined);
  assert.equal(w.sent.length, 0);
});

test('expired and unknown codes are refused', async () => {
  const w = world([button('o:old'), button('o:zzz')], { 'ozet.json': digest([job('old', { son: '2026-12-27T10:29' })]), 'bot.json': seen });
  await run(w.args);
  assert.equal(w.files['istekler.json'], undefined);
});

test('/dur and /devam', async () => {
  const w = world([text('/dur')], { 'bot.json': seen });
  await run(w.args);
  assert.ok(w.files['istekler.json'].dur);
  const next = world([text('/devam')], w.files);
  await run(next.args);
  assert.equal(next.files['istekler.json'].dur, null);
});

test('updates stay unconfirmed when the answer could not be stored', async () => {
  const w = world([button('o:abc')], { 'ozet.json': digest([job('abc')]), 'bot.json': seen }, true);
  await assert.rejects(run(w.args));
  assert.ok(!w.calls.some(([m, b]) => m === 'getUpdates' && b.offset));
  assert.ok(!w.calls.some(([m]) => m === 'editMessageReplyMarkup'));
});

test('a new list is announced once and source text is escaped', async () => {
  const w = world([], { 'ozet.json': digest([job('abc')]) });
  await run(w.args);
  assert.ok(w.sent.some(([, m]) => m.text.includes('&lt;Engineer&gt;') && m.keyboard.length === 1));
  const again = world([], w.files);
  await run(again.args);
  assert.equal(again.sent.length, 0);
});

test('every command answers within the Telegram limit', async () => {
  const many = Array.from({ length: 12 }, (_, i) => job(`k${i}`, { baslik: 'b'.repeat(90), risk: 'r'.repeat(180) }));
  const names = ['bugun', 'onay', 'basvurular', 'mulakat', 'rapor', 'yardim', 'yok'];
  const w = world(names.map((n) => text(`/${n}`)), { 'ozet.json': digest(many), 'bot.json': seen });
  await run(w.args);
  assert.equal(w.sent.length, names.length + 2);
  assert.ok(w.sent.every(([, m]) => m.text && m.text.length < 4096));
});

test('approve-all covers only batch ads of that message', async () => {
  const jobs = [job('t1', { mod: 'toplu' }), job('t2', { mod: 'toplu' }), job('t3', { mod: 'toplu' }), job('a1', { mod: 'tekil' })];
  const u = button('h');
  u.callback_query.message.reply_markup.inline_keyboard = [
    [{ text: '✓ 1', callback_data: 'o:t1' }, { text: '✕ 1', callback_data: 'g:t1' }], [{ text: '2 ✕ İstemedin', callback_data: 'x' }],
    [{ text: '✓ 4', callback_data: 'o:a1' }], [{ text: 'hepsi', callback_data: 'h' }]];
  const w = world([u], { 'ozet.json': digest(jobs), 'bot.json': seen });
  await run(w.args);
  assert.deepEqual(Object.keys(w.files['istekler.json'].cevaplar), ['t1']);
});

test('single-decision ads never share a message with the approve-all button', async () => {
  const w = world([text('/onay')], { 'ozet.json': digest([job('t1', { mod: 'toplu' }), job('a1', { mod: 'tekil' }), job('t2', { mod: 'toplu' })]), 'bot.json': seen });
  await run(w.args);
  const data = w.sent.map(([, m]) => m.keyboard.flat().map((b) => b.callback_data));
  assert.deepEqual(data, [['o:a1', 'g:a1'], ['o:t1', 'g:t1', 'o:t2', 'g:t2', 'h']]);
});

test('/temas suggests connection requests only, never a message text', async () => {
  const t = { kod: 'c1', adim: 'ilk', ad: 'Ada', sirket: 'Acme', unvan: '', neden: 'A sınıfı ilan', pozisyon: 'CAE', bag: '', dogrulandi: false, taslak: 'Merhaba <b>', linkedin: 'https://www.linkedin.com/in/ada/' };
  const files = { 'ozet.json': { ...digest([]), temas: [t, { ...t, kod: 'c2', linkedin: 'javascript:alert(1)' }] }, 'bot.json': seen };
  const w = world([text('/temas'), button('y:c1'), button('y:zz')], files);
  await run(w.args);
  assert.ok(!w.sent[0][1].text.includes('Merhaba') && w.sent[0][1].text.includes('Doğrulanmadı'));
  assert.equal(w.sent[1][1].keyboard[0].length, 1);
  assert.deepEqual(Object.keys(w.files['istekler.json'].temas), ['c1']);
  const next = world([text('/temas')], w.files);
  await run(next.args);
  assert.equal(next.sent.length, 1);
});

test('academic dates and eligibility', async () => {
  const item = (baslik, extra) => ({ baslik, link: 'https://x/a', kategori: 'Burs ve program', uygunluk: 'Uygun', resmi: true, sartlar_liste: [{ tur: 'zorunlu', alan: 'ingilizce', deger: 'B2' }], ...extra });
  const akademik = { items: [item('Geçmiş', { son_basvuru: '2026-01-01' }), item('Yakın', { son_basvuru: '2027-01-15' }),
    item('Ortalama ister', { son_basvuru: '2027-01-10', sartlar_liste: [{ tur: 'zorunlu', alan: 'gno_lisans', deger: 3 }] })] };
  const w = world([text('/tarihler'), text('/uygun')], { 'ozet.json': { ...digest([]), aday: { gno_lisans: 2.95, ingilizce: 'B2' } }, 'bot.json': seen });
  await run({ ...w.args, akademik });
  const [dates, fit] = w.sent.map(([, m]) => m.text);
  assert.ok(dates.includes('Yakın') && dates.includes('Ortalama ister') && !dates.includes('Geçmiş'));
  assert.ok(fit.includes('Yakın') && !fit.includes('Ortalama ister'));
});
