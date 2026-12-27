import os
import sys
from pathlib import Path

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


# The tests once wrote fake ads and counts into the user's private files. Point the writers at tmp, and fail any test
# that still tries to write under cv/ozel.
PRIVATE = os.path.normcase(str(Path(__file__).resolve().parents[1] / "cv" / "ozel"))
LEAKS: list[str] = []


def _guard(event, args):
    if event == "open" and isinstance(args[0], str) and (set(str(args[1])) & set("wax+")):
        target = args[0]
    elif event in ("os.rename", "os.remove", "os.mkdir"):
        target = str(args[1] if event == "os.rename" else args[0])
    else:
        return
    if os.path.normcase(os.path.abspath(target)).startswith(PRIVATE):
        if event == "os.mkdir" and os.path.isdir(target):
            return
        LEAKS.append(target)
        raise PermissionError(f"test tried to write private data: {target}")


sys.addaudithook(_guard)


@pytest.fixture(autouse=True)
def no_private_writes(monkeypatch, tmp_path):
    from radar import deney, gecmis, oto
    private = tmp_path / "ozel"
    monkeypatch.setattr(oto, "STATE_DIR", private / "oto")
    monkeypatch.setattr(gecmis, "PRIVATE", private)
    monkeypatch.setattr(gecmis, "ADS", private / "basvuru_ilanlari.json")
    monkeypatch.setattr(deney, "PRIVATE", private / "deney")
    LEAKS.clear()
    yield
    assert not LEAKS, f"tests must not write private data: {LEAKS}"
