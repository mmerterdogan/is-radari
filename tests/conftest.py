import pytest

from radar import uzak


@pytest.fixture(autouse=True)
def no_state_repo(monkeypatch, tmp_path):
    """Tests never reach the private state repo or the user's real pause file."""
    from radar import oto, tarayici
    monkeypatch.setattr(tarayici, "command", lambda: "playwright-mcp")      # GitHub has no browser server
    monkeypatch.setattr(uzak, "read", lambda name: {})
    monkeypatch.setattr(uzak, "write", lambda name, value: False)
    monkeypatch.setattr(oto, "STOP", tmp_path / "DUR")
