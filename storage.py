"""Demo storage: one SQLite file on the server.

- Survives page refreshes and new tabs.
- Shared by everyone who opens the demo.
- Wiped when the host restarts the app, and reset automatically once a day.

In production this file is replaced by a real database (see README).
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

import pandas as pd

DB_PATH = os.getenv("DB_PATH", "data/demo.db")

LEAD_COLUMNS = ["score", "name", "company", "email", "company_size", "message", "category",
                "reason", "signals", "received", "contacted", "status", "run_id"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    name TEXT, company TEXT, company_size TEXT, message TEXT,
    category TEXT, score INTEGER, reason TEXT, signals TEXT,
    received TEXT, contacted INTEGER DEFAULT 0, status TEXT, run_id TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS agent_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, time TEXT, step TEXT, detail TEXT, email TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_log_email ON agent_log(email);
"""


@contextmanager
def _conn():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db() -> None:
    with _conn() as con:
        con.executescript(SCHEMA)
        cols = [r[1] for r in con.execute("PRAGMA table_info(leads)")]
        if "signals" not in cols:  # older demo databases
            con.execute("ALTER TABLE leads ADD COLUMN signals TEXT")


def _set_meta(con, key: str, value: str) -> None:
    con.execute("INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def set_meta(key: str, value: str) -> None:
    with _conn() as con:
        _set_meta(con, key, value)


def get_meta(key: str, default: str = "") -> str:
    with _conn() as con:
        row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def get_leads() -> pd.DataFrame:
    with _conn() as con:
        df = pd.read_sql_query(f"SELECT {', '.join(LEAD_COLUMNS)} FROM leads", con)
    df = df.fillna("")
    df["contacted"] = df["contacted"].astype(bool)
    df["score"] = pd.to_numeric(df["score"], errors="coerce").fillna(0).astype(int)
    df["signals"] = df["signals"].map(lambda v: json.loads(v) if v else [])
    return df


def existing_emails() -> list[str]:
    with _conn() as con:
        return [r[0] for r in con.execute("SELECT email FROM leads")]


def save_run(out: dict) -> None:
    """Store one agent run: its scored leads and its log."""
    with _conn() as con:
        for r in out.get("results", []):
            con.execute(
                "INSERT OR IGNORE INTO leads (email, name, company, company_size, message, category, "
                "score, reason, signals, received, contacted, status, run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["email"], str(r.get("name", "")), str(r.get("company", "")), str(r.get("company_size", "")),
                 str(r.get("message", "")), r["category"], int(r["score"]), r["reason"],
                 json.dumps(r.get("signals", []), ensure_ascii=False),
                 str(r.get("received", "")), int(bool(r.get("contacted"))), r.get("status", "ok"), out["run_id"]),
            )
        con.executemany(
            "INSERT INTO agent_log (run_id, time, step, detail, email) VALUES (?,?,?,?,?)",
            [(out["run_id"], e["time"], e["step"], e["detail"], e.get("email", "")) for e in out.get("log", [])],
        )
        _set_meta(con, "last_run", out["run_id"])
        _set_meta(con, "last_counts", json.dumps(out.get("counts", {})))


def set_contacted(email: str, contacted: bool) -> None:
    with _conn() as con:
        con.execute("UPDATE leads SET contacted = ? WHERE email = ?", (int(contacted), email))


def set_contacted_many(emails: list[str], contacted: bool) -> None:
    with _conn() as con:
        con.executemany("UPDATE leads SET contacted = ? WHERE email = ?",
                        [(int(contacted), e) for e in emails])


def get_all_log() -> pd.DataFrame:
    with _conn() as con:
        return pd.read_sql_query(
            "SELECT id, run_id, time, step, detail, email FROM agent_log ORDER BY id", con)


def get_log(email: str) -> pd.DataFrame:
    with _conn() as con:
        return pd.read_sql_query(
            "SELECT time, step, detail, run_id FROM agent_log WHERE email = ? ORDER BY id", con, params=(email,))


def reset(seed_fn) -> None:
    """Empty everything, then load the sample leads again via seed_fn()."""
    with _conn() as con:
        con.executescript("DELETE FROM leads; DELETE FROM agent_log; DELETE FROM meta;")
        _set_meta(con, "last_reset", date.today().isoformat())
        _set_meta(con, "reset_at", datetime.now().strftime("%d %b %H:%M"))
    seed_fn()


def ensure_fresh(seed_fn) -> None:
    """Create the tables, and reset once a day (or when empty) so the demo stays clean."""
    init_db()
    if get_meta("last_reset") != date.today().isoformat() or not existing_emails():
        reset(seed_fn)
