"""Calendar files (.ics) for tests and interviews found in the mail. Times are the ones written in the mail."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "cv" / "ozel" / "takvim"


def when(event: dict) -> datetime | None:
    try:
        return datetime.strptime(str(event.get("zaman", ""))[:16].replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def ics(event: dict, label: str, now: datetime) -> str | None:
    """None when the mail gives no time or the time has passed. No time zone: the phone shows the hour as written."""
    start = when(event)
    if start is None or start < now:
        return None
    esc = lambda s: re.sub(r"([\\;,])", r"\\\1", " ".join(str(s).split()))      # noqa: E731
    deadline = event["tur"] in ("test", "video", "belge")
    if deadline:                                  # a last date: show the hour before it
        start -= timedelta(hours=1)
    stamp = lambda d: d.strftime("%Y%m%dT%H%M%S")                                  # noqa: E731
    uid = hashlib.sha256(f"{event['sirket']}|{event['tur']}|{event['zaman']}".encode()).hexdigest()[:16]
    title = f"{'Son saat: ' if deadline else ''}{label}, {event['sirket']}"
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//is-radari//TR", "BEGIN:VEVENT", f"UID:{uid}@is-radari",
                        f"DTSTAMP:{stamp(now)}Z", f"DTSTART:{stamp(start)}", f"DTEND:{stamp(start + timedelta(hours=1))}",
                        f"SUMMARY:{esc(title)}", f"DESCRIPTION:{esc(event.get('pozisyon', ''))}",
                        "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{esc(title)}", "TRIGGER:-P1D", "END:VALARM",
                        "END:VEVENT", "END:VCALENDAR", ""])


def write(event: dict, label: str, now: datetime) -> Path | None:
    text = ics(event, label, now)
    if text is None:
        return None
    FOLDER.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w-]+", "-", f"{event['zaman'][:10]}-{event['sirket']}-{event['tur']}")[:80]
    path = FOLDER / f"{name}.ics"
    path.write_bytes(text.encode("utf-8"))
    return path
