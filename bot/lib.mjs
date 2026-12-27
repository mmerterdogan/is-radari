// I/O for the bot: the private state repo and Telegram.
// Logs of a public repository are public: never print message text, company names or ids of people.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import path from 'node:path';

const env = process.env;

/** Private GitHub repo, or a folder for local testing. */
export function openStore() {
  if (env.STATE_DIR) return fileStore(env.STATE_DIR);
  if (env.STATE_PAT && env.STATE_REPO) return githubStore(env.STATE_REPO, env.STATE_PAT);
  return null;
}

export function fileStore(dir) {
  return {
    async read(name, fallback) {
      try { return JSON.parse(await readFile(path.join(dir, name), 'utf8')); } catch (error) {
        if (error.code === 'ENOENT') return fallback;
        throw error;
      }
    },
    async write(name, value) {
      await mkdir(dir, { recursive: true });
      await writeFile(path.join(dir, name), JSON.stringify(value, null, 1));
    },
  };
}

export function githubStore(repo, token, fetcher = fetch) {
  const shas = {};
  const call = (name, init = {}) => fetcher(`https://api.github.com/repos/${repo}/contents/${name}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json', 'User-Agent': 'is-radari' },
  });
  return {
    async read(name, fallback) {
      const r = await call(name);
      if (r.status === 404) return fallback;
      if (!r.ok) throw new Error(`durum reposu okunamadı: HTTP ${r.status}`);
      const body = await r.json();
      shas[name] = body.sha;
      return JSON.parse(Buffer.from(body.content, 'base64').toString('utf8'));
    },
    // a conflict (another run wrote first) fails the run: Telegram then delivers the same updates again
    async write(name, value) {
      const content = Buffer.from(JSON.stringify(value, null, 1)).toString('base64');
      const r = await call(name, { method: 'PUT', body: JSON.stringify({ message: 'bot', content, ...(shas[name] && { sha: shas[name] }) }) });
      if (!r.ok) throw new Error(`durum reposu yazılamadı: HTTP ${r.status}`);
      shas[name] = (await r.json()).content?.sha;
    },
  };
}

export function telegram(token = env.TELEGRAM_TOKEN, fetcher = fetch) {
  const call = async (method, body) => {
    const r = await fetcher(`https://api.telegram.org/bot${token}/${method}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const out = await r.json().catch(() => ({}));
    if (!out.ok) throw new Error(`Telegram ${method}: ${r.status} ${out.description ?? ''}`); // never the URL (token)
    return out.result;
  };
  return {
    call,
    send: (chatId, message) => call('sendMessage', {
      chat_id: chatId, text: message.text, parse_mode: 'HTML', link_preview_options: { is_disabled: true },
      ...(message.keyboard?.length && { reply_markup: { inline_keyboard: message.keyboard } }),
    }),
  };
}
