// One round: read commands and button presses, record them, then send a new approval list if there is one.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { openStore, telegram } from './lib.mjs';
import { command, press, pressAll, prune, approvalMessages, waiting, COMMANDS, esc } from './commands.mjs';

export const istNow = (d = new Date()) => new Date(d.getTime() + 3 * 36e5).toISOString().slice(0, 16); // same clock as radar/uzak.py

const published = () => {
  try { return JSON.parse(readFileSync(new URL('../site/akademik.json', import.meta.url), 'utf8')); } catch { return { items: [] }; }
};

export async function run({ tg, store, chatId, date = new Date(), akademik = published() }) {
  const now = istNow(date);
  const updates = await tg.call('getUpdates', { timeout: 0, allowed_updates: ['message', 'callback_query'] });
  const confirm = async () => { if (updates.length) await tg.call('getUpdates', { offset: updates.at(-1).update_id + 1, limit: 1, timeout: 0 }); };
  if (!chatId) { // setup only: tell whoever writes their own chat id, do nothing else
    for (const u of updates) if (u.message) await tg.send(u.message.chat.id, { text: `Chat id: <code>${esc(u.message.chat.id)}</code>` });
    await confirm();
    return { updates: updates.length, handled: 0, notified: 0 };
  }
  const [digest, saved, bot] = await Promise.all([store.read('ozet.json', null), store.read('istekler.json', null), store.read('bot.json', null)]);
  const requests = { dur: null, cevaplar: {}, ...saved };
  const before = JSON.stringify(requests);
  const ctx = { digest, requests, now, akademik };
  const after = []; // what to show once the answers are safely stored
  let handled = 0;

  for (const { message, callback_query: query } of updates) {
    const chat = String((message ?? query?.message)?.chat?.id ?? '');
    const person = String((message ?? query)?.from?.id ?? '');
    if (chat !== String(chatId) || person !== String(chatId)) continue; // not the owner: stay silent
    handled += 1;
    if (query) {
      const rows = query.message.reply_markup?.inline_keyboard ?? [];
      const labels = query.data === 'h' ? pressAll(rows, ctx) : new Map([[query.data, press(query.data, ctx)]]);
      after.push(async () => {
        await tg.call('answerCallbackQuery', { callback_query_id: query.id }).catch(() => {}); // usually too old by now
        if ([...labels.values()].some(Boolean)) {
          for (const row of rows) {
            const label = row.map((b) => labels.get(b.callback_data)).find(Boolean);
            if (label) row.splice(0, row.length, { text: `${row[0].text.match(/\d+/)?.[0] ?? ''} ${label}`.trim(), callback_data: 'x' });
          }
          await tg.call('editMessageReplyMarkup', { chat_id: chat, message_id: query.message.message_id, reply_markup: { inline_keyboard: rows } });
        }
      });
    } else if (message.text) {
      const replies = command(message.text, ctx);
      after.push(async () => { for (const r of replies) await tg.send(chat, r); });
    }
  }
  prune(requests, now);
  if (JSON.stringify(requests) !== before) await store.write('istekler.json', requests);
  await confirm();
  for (const show of after) await show().catch((error) => console.error(`yanıt gönderilemedi: ${error.message}`));

  let notified = 0;
  const next = { ...bot, son: date.toISOString() };
  if (digest && digest.zaman !== bot?.ozet) {
    if (waiting(ctx).length || digest.elle.length) {
      const list = waiting(ctx).length ? approvalMessages(ctx) : [];
      for (const m of [...command('/bugun', ctx), ...list]) { await tg.send(chatId, m); notified += 1; }
    }
    next.ozet = digest.zaman;
  }
  if (bot?.komut !== COMMANDS.length) {   // send the menu again when a command was added
    await tg.call('setMyCommands', { commands: COMMANDS.map(([c, description]) => ({ command: c, description })) });
    next.komut = COMMANDS.length;
  }
  // the heartbeat only needs to be hourly; fewer commits in the state repo
  if (next.ozet !== bot?.ozet || next.komut !== bot?.komut || Date.parse(bot.son) < date.getTime() - 36e5) await store.write('bot.json', next);
  return { updates: updates.length, handled, notified };
}

async function main() {
  const store = openStore();
  if (!process.env.TELEGRAM_TOKEN || !store) {
    console.log('Bot kurulu değil (python bot/kur.py), atlandı.');
    return;
  }
  const r = await run({ tg: telegram(), store, chatId: process.env.TELEGRAM_CHAT_ID || '' });
  console.log(`bot: ${r.updates} güncelleme, ${r.handled} işlendi, ${r.notified} bildirim`);
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => { console.error(error.message); process.exit(1); });
}
