"""One-time Telegram setup, run by the owner: python bot/kur.py

Secrets are typed into this window only. They go to `gh secret set` over stdin; the bot token is also kept in
cv/ozel/bot.env (gitignored) for the runs on this computer. Nothing is printed back.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

REPO = "mmerterdogan/is-radari"
STATE_REPO = "mmerterdogan/is-radari-state"
ROOT = Path(__file__).resolve().parents[1]
PAT_PAGE = ("https://github.com/settings/personal-access-tokens/new"
            "?name=is-radari-state&expires_in=365&contents=write")


def get_json(url, token=None):
    headers = {"User-Agent": "is-radari-setup"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
            return json.load(response)
    except (urllib.error.URLError, ValueError):
        return None  # never show the error: the URL can contain the token


def set_secret(name, value):
    done = subprocess.run(["gh", "secret", "set", name, "-R", REPO], input=value, text=True)
    if done.returncode:
        sys.exit(f"{name} kaydedilemedi. Yukarıdaki hatayı Claude'a gönder.")


def clear():
    os.system("cls" if os.name == "nt" else "clear")


def main():
    clear()
    print("ADIM 1/3: Bot token'ı\n")
    print("Telegram'da BotFather'ın mesajındaki token'a tıkla (kopyalanır).")
    print("Sonra bu pencerede sağ tıkla (yapıştırır) ve Enter'a bas.\n")
    while True:
        token = input("Token: ").strip()
        api = f"https://api.telegram.org/bot{token}"
        me = get_json(f"{api}/getMe") if re.fullmatch(r"\d+:[\w-]{30,}", token) else None
        if me and me.get("ok"):
            break
        print("Bu token çalışmadı. Tekrar kopyalayıp dene.\n")
    set_secret("BASVURU_BOT_TOKEN", token)
    bot = me["result"]["username"]

    clear()
    print(f"Token tamam.\n\nADIM 2/3: Telegram'da @{bot} sohbetini aç ve 'merhaba' yaz.")
    webbrowser.open(f"https://t.me/{bot}")
    while True:
        input("Yazdıktan sonra burada Enter'a bas... ")
        updates = (get_json(f"{api}/getUpdates") or {}).get("result", [])
        chats = [u["message"]["chat"] for u in updates if "message" in u]
        private = [c for c in chats if c.get("type") == "private"]
        if private:
            break
        print("Mesaj henüz görünmüyor. Bota bir şey daha yazıp tekrar dene.\n")
    set_secret("BASVURU_BOT_CHAT_ID", str(private[-1]["id"]))
    (ROOT / "cv" / "ozel" / "bot.env").write_text(f"TELEGRAM_TOKEN={token}\nTELEGRAM_CHAT_ID={private[-1]['id']}\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "bot" / "yerel.py")], capture_output=True)

    clear()
    print("Bot sana bağlandı.\n\nBilgisayarın açıkken çalışıyor.\n\nADIM 3/3 (isteğe bağlı): bilgisayar kapalıyken de çalışması için GitHub anahtarı.")
    print("Açılan sayfada yalnız şunları yap:")
    print("  1. 'Only select repositories' seç, listeden is-radari-state'i işaretle")
    print("  2. En alttaki yeşil 'Generate token' düğmesine bas")
    print("  3. Çıkan anahtarı kopyala (github_pat_ ile başlar)")
    print("Ad, süre ve yetki hazır gelir. 'Contents: Read and write' yazdığını kontrol et.")
    print("Şimdi yapmak istemiyorsan boş bırakıp Enter'a bas.\n")
    webbrowser.open(PAT_PAGE)
    while True:
        pat = input("GitHub anahtarı: ").strip()
        if not pat:
            break
        info = get_json(f"https://api.github.com/repos/{STATE_REPO}", pat)
        if info and info.get("permissions", {}).get("push"):
            set_secret("STATE_PAT", pat)
            break
        print("Bu anahtar is-radari-state'e yazamıyor. Seçimleri kontrol et.\n")

    if pat:
        subprocess.run(["gh", "workflow", "run", "bot.yml", "-R", REPO, "--ref", "main"])
    clear()
    print("Kurulum bitti. Claude'a 'bitti' yaz, gerisini o kontrol edecek.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nİptal edildi.")
