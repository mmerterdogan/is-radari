"""One submission = one transaction with its own number, written to disk before the browser opens.

If the computer goes off or the run dies, the transaction is still "basladi" the next time. Its result file decides;
without one the outcome is unknown ("belirsiz") and the ad is never sent again until a receipt mail settles it or the
user approves it once more.
"""
from __future__ import annotations

import secrets
from contextlib import contextmanager
from pathlib import Path

from . import defter

OPEN, DONE = "basladi", "bitti"
UNSURE = {"belirsiz", "teyitsiz"}
# the only answers that say for certain what happened in a submission run; anything else, "hata" included, may have sent
CLEAR = {"gonderildi", "teyitsiz", "eksik", "sende", "atlandi", "dogrulama"}
NO_ANSWER = "koşu yarıda kaldı"


class Busy(RuntimeError):
    """Another run holds the lock."""


@contextmanager
def lock(path: Path):
    """Only one run at a time. The system releases the lock when the process dies, so it cannot get stuck."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as f:
        f.seek(0)
        try:
            try:
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except ImportError:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Busy from error
        yield


def start(state: dict, job_id: str, day: str) -> str:
    no = secrets.token_hex(4)
    state.setdefault("islemler", {})[no] = {"id": job_id, "tarih": day, "durum": OPEN}
    return no


def finish(state: dict, no: str, result: str) -> None:
    state["islemler"][no].update(durum=DONE, sonuc=result)


def result_name(no: str) -> str:
    return f"sonuc_{no}.json"


def outcome(results, job_id: str) -> dict:
    """The run's own answer for this ad, or "belirsiz" when there is none."""
    rows = [r for r in results if isinstance(r, dict) and r.get("id") == job_id and r.get("durum")] if isinstance(results, list) else []
    if not rows:
        return {"id": job_id, "durum": "belirsiz", "not": f"{NO_ANSWER}, gönderilip gönderilmediği bilinmiyor"}
    row = rows[-1]
    if row["durum"] not in CLEAR:
        return {**row, "durum": "belirsiz", "not": f"koşu '{str(row['durum'])[:30]}' dedi, gönderilmiş olabilir. {row.get('not', '')}"}
    return row


def unfinished(state: dict) -> list[tuple[str, dict]]:
    return [(no, t) for no, t in state.get("islemler", {}).items() if t["durum"] == OPEN]


def receipts(state: dict, events: list[dict], jobs: dict) -> list[str]:
    """Unsure ads that a receipt mail has settled. A mail without a position counts only when it can mean one ad."""
    unsure = {i: t for i, t in state.get("ilanlar", {}).items() if t.get("durum") in UNSURE and i in jobs}
    out = []
    for i, t in unsure.items():
        key = defter.company_key(jobs[i].company)
        alone = sum(defter.company_key(jobs[k].company) == key for k in unsure) == 1
        if any(e["tur"] == "basvuru" and not str(e.get("kaynak", "")).startswith("radar:") and e["tarih"][:10] >= t["tarih"]
               and defter.company_key(e["sirket"]) == key
               and (defter.same_title(e["pozisyon"], jobs[i].title) if e.get("pozisyon") else alone) for e in events):
            out.append(i)
    return out
