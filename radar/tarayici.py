"""The browser of the unattended runs: the user's Playwright profile, with LinkedIn unreachable.

The written rule ("never open LinkedIn with the account") must not depend on a model following it: a form's "Apply
with LinkedIn" button or a redirect would be enough. The host names are made unresolvable inside Chrome, which also
covers redirects (Playwright MCP's own blocked-origins does not).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

HOSTS = ("linkedin.com", "*.linkedin.com", "licdn.com", "*.licdn.com", "lnkd.in")
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PROFILE = Path.home() / ".claude" / "playwright-profile"
NAME = "tarayici"       # tool prefix mcp__tarayici; the user's own "playwright" server is denied in these runs


def command() -> str:
    """The installed Playwright MCP server, or what the user's Claude settings start."""
    found = shutil.which("playwright-mcp")
    if found:
        return found
    try:
        settings = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))
        return settings["mcpServers"]["playwright"]["command"]
    except (OSError, ValueError, KeyError):
        raise RuntimeError("Playwright MCP bulunamadı, tarayıcı açılmadı") from None


def write_config(folder: Path, profile: Path = PROFILE, headless: bool = False) -> Path:
    """Write both settings files and return the one for `claude --mcp-config`."""
    folder.mkdir(parents=True, exist_ok=True)
    rules = ", ".join(f"MAP {h} ~NOTFOUND" for h in HOSTS)
    browser = {"browser": {"browserName": "chromium", "userDataDir": str(profile), "launchOptions": {
        "executablePath": str(CHROME), "headless": headless, "args": [f"--host-resolver-rules={rules}"]}}}
    config = folder / "tarayici.json"
    config.write_text(json.dumps(browser, indent=1), encoding="utf-8")
    mcp = folder / "tarayici-mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {NAME: {"command": command(), "args": ["--config", str(config)]}}}, indent=1),
                   encoding="utf-8")
    return mcp
