import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(os.getenv("LABLENS_DB", Path(__file__).resolve().parents[1] / "data" / "sessions.sqlite3"))


def _connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS turns (
        id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, messages TEXT NOT NULL)""")
    return db


def initialize():
    with closing(_connect()) as db, db:
        db.execute("CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id, id)")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, updated INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS traces (
            turn_id INTEGER PRIMARY KEY, events TEXT NOT NULL, model TEXT NOT NULL)""")
        db.execute("""INSERT OR IGNORE INTO sessions
            SELECT session_id, COALESCE(substr(json_extract(messages, '$[0].content'),1,48),'历史会话'), 0
            FROM turns ORDER BY id""")


def sessions() -> list[dict]:
    with closing(_connect()) as db:
        return [dict(row) for row in db.execute(
            """SELECT s.* FROM sessions s
               WHERE EXISTS (SELECT 1 FROM turns t WHERE t.session_id=s.id)
               ORDER BY s.updated DESC, s.rowid DESC""")]


def exists(sid: str) -> bool:
    with closing(_connect()) as db:
        return db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is not None


def set_title(sid: str, title: str, *, create: bool = False):
    with closing(_connect()) as db, db:
        if create:
            db.execute("INSERT INTO sessions VALUES (?, ?, unixepoch())", (sid, title))
        else:
            db.execute("UPDATE sessions SET title=? WHERE id=?", (title, sid))


def delete_session(sid: str):
    with closing(_connect()) as db, db:
        db.execute("DELETE FROM traces WHERE turn_id IN (SELECT id FROM turns WHERE session_id=?)", (sid,))
        db.execute("DELETE FROM turns WHERE session_id=?", (sid,))
        db.execute("DELETE FROM sessions WHERE id=?", (sid,))


def transcripts(sid: str) -> list[dict]:
    with closing(_connect()) as db:
        rows = db.execute("""SELECT id, messages, events, model FROM turns
            LEFT JOIN traces ON turn_id=id WHERE session_id=? ORDER BY id""", (sid,))
        turns = []
        for row in rows:
            messages = json.loads(row["messages"])
            turns.append(dict(id=row["id"], question=messages[0]["content"],
                              answer=messages[-1].get("content") or "", model=row["model"],
                              events=json.loads(row["events"]) if row["events"] else []))
        return turns


def load_history(session_id: str) -> list[dict]:
    with closing(_connect()) as db:
        rows = db.execute("SELECT messages FROM turns WHERE session_id=? ORDER BY id",
                          (session_id,))
        return [msg for (payload,) in rows for msg in json.loads(payload)]


def save_turn(session_id: str, messages: list[dict], *,
              events: list[dict] | None = None, model: str = "") -> int:
    if (not messages or messages[0]["role"] != "user"
            or messages[-1]["role"] != "assistant" or messages[-1].get("tool_calls")):
        raise ValueError("只保存完整轮次")
    payload = json.dumps(messages, ensure_ascii=False)
    with closing(_connect()) as db, db:
        turn_id = db.execute("INSERT INTO turns(session_id, messages) VALUES (?, ?)",
                             (session_id, payload)).lastrowid
        if events is not None:
            db.execute("INSERT INTO traces VALUES (?, ?, ?)",
                       (turn_id, json.dumps(events, ensure_ascii=False), model))
            db.execute("UPDATE sessions SET updated=unixepoch() WHERE id=?", (session_id,))
        return turn_id
