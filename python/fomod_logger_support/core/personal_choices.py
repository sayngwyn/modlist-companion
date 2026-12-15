"""Personal recollections and plans, separate from recorded installation evidence."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

_STATES = {"unknown", "picked", "skipped"}


def _connect(database: Path) -> sqlite3.Connection:
    # Never create a separate empty database due to a wrong path.
    return sqlite3.connect(Path(database).resolve().as_uri() + "?mode=rw", uri=True)


def load(database: Path, event_id: str, profile: str) -> dict:
    with closing(_connect(database)) as db, db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_choices'").fetchone()
        row = db.execute("SELECT payload, updated_at FROM personal_choices WHERE event_id=? AND profile=?",
                         (event_id, profile)).fetchone() if exists else None
    if not row:
        return {"remembered": "", "next_time": "", "options": [], "updated_at": ""}
    data = json.loads(row[0])
    data["updated_at"] = row[1]
    return data


def save(database: Path, event_id: str, profile: str, remembered: str, next_time: str, options: list[dict]) -> None:
    if not all(isinstance(x, str) for x in (event_id, profile, remembered, next_time)) or not event_id or not profile:
        raise ValueError("Invalid event or profile")
    if len(remembered) > 10000 or len(next_time) > 10000:
        raise ValueError("Text is too long")
    clean = []
    seen = set()
    for item in options:
        required = {"fingerprint", "key", "label", "remembered", "next_time"}
        if set(item) not in (required, required | {"context"}):
            raise ValueError("Invalid option")
        if "context" in item:
            context = item["context"]
            if (not isinstance(context, dict) or set(context) != {"step", "group", "option", "destination"}
                    or any(not isinstance(value, str) or len(value) > 4000 for value in context.values())):
                raise ValueError("Invalid option context")
        fp, key, label = (item[k] for k in ("fingerprint", "key", "label"))
        if not all(isinstance(x, str) for x in (fp, key, label)) or len(fp) != 64 or any(c not in '0123456789abcdef' for c in fp) or not key or len(key) > 1000 or len(label) > 4000:
            raise ValueError("Invalid option identity")
        if item["remembered"] not in _STATES or item["next_time"] not in _STATES:
            raise ValueError("Invalid option state")
        if (fp, key) in seen:
            raise ValueError("Duplicate option")
        seen.add((fp, key))
        if item["remembered"] != "unknown" or item["next_time"] != "unknown":
            clean.append(dict(item))
    payload = json.dumps({"remembered": remembered, "next_time": next_time, "options": clean}, ensure_ascii=False)
    with closing(_connect(database)) as db, db:
        if db.execute("SELECT 1 FROM events WHERE event_id=?", (event_id,)).fetchone() is None:
            raise ValueError("Original record not found")
        db.execute("""CREATE TABLE IF NOT EXISTS personal_choices (
            event_id TEXT NOT NULL, profile TEXT NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY (event_id, profile))""")
        if not remembered and not next_time and not clean:
            db.execute("DELETE FROM personal_choices WHERE event_id=? AND profile=?", (event_id, profile))
        else:
            db.execute("""INSERT INTO personal_choices VALUES (?, ?, ?, ?)
                ON CONFLICT(event_id, profile) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at""",
                (event_id, profile, payload, datetime.now(timezone.utc).isoformat(timespec="seconds")))
