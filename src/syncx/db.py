"""SQLite storage with versioned migrations.

One database per computer user. Every write goes through a short transaction, and the
database runs in WAL mode so the window and the background sync can share it safely.
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import paths
from .employees import EMPLOYEES, by_key

SCHEMA_VERSION = 3
CONNECTION_MODES = ("copy_new_and_changed", "whole_drive")

MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE employees (
        key TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('Owner','Member')),
        team_folder TEXT,
        active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE profiles (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        employee_key TEXT REFERENCES employees(key),
        selected_at TEXT
    );
    CREATE TABLE folder_connections (
        id TEXT PRIMARY KEY,
        employee_key TEXT NOT NULL REFERENCES employees(key),
        source_path TEXT NOT NULL,
        dest_path TEXT NOT NULL,
        shared_drive TEXT,
        mode TEXT NOT NULL DEFAULT 'copy_new_and_changed',
        paused INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        removed_at TEXT,
        last_sync_at TEXT,
        last_status TEXT NOT NULL DEFAULT 'pending',
        last_error TEXT,
        files_copied INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX folder_connections_emp ON folder_connections(employee_key, removed_at);
    CREATE TABLE sync_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        connection_id TEXT NOT NULL,
        trigger TEXT NOT NULL,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT NOT NULL DEFAULT 'running',
        files_seen INTEGER NOT NULL DEFAULT 0,
        copied INTEGER NOT NULL DEFAULT 0,
        already_synced INTEGER NOT NULL DEFAULT 0,
        conflicts INTEGER NOT NULL DEFAULT 0,
        errors INTEGER NOT NULL DEFAULT 0,
        message TEXT
    );
    CREATE INDEX sync_runs_conn ON sync_runs(connection_id, started_at);
    CREATE TABLE sync_receipts (
        connection_id TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        dest_rel_path TEXT NOT NULL,
        verified_at TEXT NOT NULL,
        PRIMARY KEY (connection_id, rel_path)
    );
    CREATE TABLE file_revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        connection_id TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        size INTEGER NOT NULL,
        dest_rel_path TEXT NOT NULL,
        outcome TEXT NOT NULL,
        at TEXT NOT NULL
    );
    CREATE INDEX file_revisions_conn ON file_revisions(connection_id, at);
    CREATE TABLE pending_operations (
        connection_id TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        kind TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (connection_id, rel_path, kind)
    );
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    2: """
    CREATE INDEX file_revisions_sha ON file_revisions(connection_id, sha256);
    """,
    # 3.1.0: whole drives keep many receipts; the same-content check must not scan them all.
    3: """
    CREATE INDEX IF NOT EXISTS sync_receipts_sha ON sync_receipts(connection_id, sha256);
    """,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Connection:
    id: str
    employee_key: str
    source_path: str
    dest_path: str
    shared_drive: str | None
    mode: str
    paused: bool
    created_at: str
    updated_at: str
    removed_at: str | None
    last_sync_at: str | None
    last_status: str
    last_error: str | None
    files_copied: int

    @property
    def active(self) -> bool:
        return self.removed_at is None

    @classmethod
    def from_row(cls, r: sqlite3.Row) -> "Connection":
        d = dict(r)
        d["paused"] = bool(d["paused"])
        return cls(**d)


@dataclass
class Receipt:
    connection_id: str
    rel_path: str
    size: int
    mtime_ns: int
    sha256: str
    dest_rel_path: str
    verified_at: str


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else paths.db_path()
        self._local = threading.local()
        self.migrate()

    # One connection per thread; sqlite3 objects must not cross threads.
    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.conn = c
        return c

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    def tx(self) -> "_Tx":
        return _Tx(self.conn)

    def migrate(self) -> None:
        c = self.conn
        c.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = c.execute("SELECT version FROM schema_version").fetchone()
        current = row["version"] if row else 0
        for v in range(current + 1, SCHEMA_VERSION + 1):
            with self.tx():
                for stmt in _split_sql(MIGRATIONS[v]):
                    c.execute(stmt)
                if current == 0 and v == 1:
                    c.execute("INSERT INTO schema_version(version) VALUES (?)", (v,))
                else:
                    c.execute("UPDATE schema_version SET version=?", (v,))
            current = v
        self.sync_employees()

    def sync_employees(self) -> None:
        """Bring the employees table in line with the registry in employees.py."""
        with self.tx():
            keys = []
            for e in EMPLOYEES:
                keys.append(e.key)
                self.conn.execute(
                    """INSERT INTO employees(key,name,role,team_folder,active) VALUES (?,?,?,?,1)
                       ON CONFLICT(key) DO UPDATE SET name=excluded.name, role=excluded.role,
                       team_folder=excluded.team_folder, active=1""",
                    (e.key, e.name, e.role, e.team_folder),
                )
            q = ",".join("?" * len(keys))
            self.conn.execute(f"UPDATE employees SET active=0 WHERE key NOT IN ({q})", keys)

    # ---------- employees and profile ----------
    def employees(self) -> list[sqlite3.Row]:
        return list(self.conn.execute("SELECT * FROM employees WHERE active=1 ORDER BY role DESC, rowid"))

    def selected_employee_key(self) -> str | None:
        row = self.conn.execute("SELECT employee_key FROM profiles WHERE id=1").fetchone()
        key = row["employee_key"] if row else None
        return key if by_key(key) else None

    def select_employee(self, key: str) -> None:
        if not by_key(key):
            raise ValueError(f"Unknown employee: {key!r}")
        with self.tx():
            self.conn.execute(
                """INSERT INTO profiles(id,employee_key,selected_at) VALUES (1,?,?)
                   ON CONFLICT(id) DO UPDATE SET employee_key=excluded.employee_key,
                   selected_at=excluded.selected_at""",
                (key, now_iso()),
            )

    # ---------- settings ----------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.tx():
            self.conn.execute(
                "INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    # ---------- connections ----------
    def add_connection(self, employee_key: str, source: str, dest: str, shared_drive: str | None,
                       mode: str = "copy_new_and_changed") -> Connection:
        """mode: "copy_new_and_changed" for a folder, "whole_drive" for a whole laptop drive."""
        if mode not in CONNECTION_MODES:
            raise ValueError(f"Unknown connection mode: {mode!r}")
        cid = uuid.uuid4().hex
        ts = now_iso()
        with self.tx():
            self.conn.execute(
                """INSERT INTO folder_connections(id,employee_key,source_path,dest_path,shared_drive,mode,
                   created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)""",
                (cid, employee_key, source, dest, shared_drive, mode, ts, ts),
            )
        c = self.connection(cid)
        assert c is not None
        return c

    def update_connection_paths(self, cid: str, source: str, dest: str, shared_drive: str | None,
                                mode: str | None = None) -> None:
        if mode is not None and mode not in CONNECTION_MODES:
            raise ValueError(f"Unknown connection mode: {mode!r}")
        with self.tx():
            old = self.connection(cid)
            if old is None or not old.active:
                raise ValueError("Connection no longer exists")
            mode = mode or old.mode
            self.conn.execute(
                """UPDATE folder_connections SET source_path=?, dest_path=?, shared_drive=?, mode=?, updated_at=?,
                   last_status='pending' WHERE id=?""",
                (source, dest, shared_drive, mode, now_iso(), cid),
            )
            if old.source_path != source or old.dest_path != dest or old.mode != mode:
                # A different mapping is a different set of copies; start its receipts fresh.
                self.conn.execute("DELETE FROM sync_receipts WHERE connection_id=?", (cid,))
                self.conn.execute("DELETE FROM pending_operations WHERE connection_id=?", (cid,))
                self.conn.execute("DELETE FROM settings WHERE key=?", (f"drive_folder:{cid}",))

    def drive_folder(self, cid: str, source: str | Path) -> str:
        """The folder inside the Inbox that holds a whole drive's copy, fixed when first used."""
        key = f"drive_folder:{cid}"
        name = self.get_setting(key)
        if not name:
            from .wholedrive import folder_name_for

            name = folder_name_for(source)
            self.set_setting(key, name)
        return name

    def remove_connection(self, cid: str) -> None:
        with self.tx():
            self.conn.execute(
                "UPDATE folder_connections SET removed_at=?, updated_at=?, last_status='removed' WHERE id=? AND removed_at IS NULL",
                (now_iso(), now_iso(), cid),
            )
            self.conn.execute("DELETE FROM pending_operations WHERE connection_id=?", (cid,))

    def set_paused(self, cid: str, paused: bool) -> None:
        with self.tx():
            self.conn.execute(
                "UPDATE folder_connections SET paused=?, updated_at=?, last_status=? WHERE id=? AND removed_at IS NULL",
                (1 if paused else 0, now_iso(), "paused" if paused else "pending", cid),
            )

    def connection(self, cid: str) -> Connection | None:
        row = self.conn.execute("SELECT * FROM folder_connections WHERE id=?", (cid,)).fetchone()
        return Connection.from_row(row) if row else None

    def connections(self, employee_key: str | None, include_removed: bool = False) -> list[Connection]:
        sql = "SELECT * FROM folder_connections WHERE employee_key=?"
        if not include_removed:
            sql += " AND removed_at IS NULL"
        sql += " ORDER BY created_at"
        return [Connection.from_row(r) for r in self.conn.execute(sql, (employee_key,))]

    def is_connection_runnable(self, cid: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM folder_connections WHERE id=? AND removed_at IS NULL AND paused=0", (cid,)
        ).fetchone()
        return row is not None

    def set_connection_status(self, cid: str, status: str, error: str | None = None, synced: bool = False,
                              copied_delta: int = 0) -> None:
        with self.tx():
            self.conn.execute(
                f"""UPDATE folder_connections SET last_status=?, last_error=?,
                    files_copied=files_copied+?{", last_sync_at=?" if synced else ""}
                    WHERE id=? AND removed_at IS NULL""",
                (status, error, copied_delta, *([now_iso()] if synced else []), cid),
            )

    # ---------- receipts ----------
    def receipt(self, cid: str, rel: str) -> Receipt | None:
        row = self.conn.execute(
            "SELECT * FROM sync_receipts WHERE connection_id=? AND rel_path=?", (cid, rel)
        ).fetchone()
        return Receipt(**dict(row)) if row else None

    def save_receipt(self, r: Receipt, outcome: str) -> None:
        with self.tx():
            self.conn.execute(
                """INSERT INTO sync_receipts(connection_id,rel_path,size,mtime_ns,sha256,dest_rel_path,verified_at)
                   VALUES (?,?,?,?,?,?,?) ON CONFLICT(connection_id,rel_path) DO UPDATE SET
                   size=excluded.size, mtime_ns=excluded.mtime_ns, sha256=excluded.sha256,
                   dest_rel_path=excluded.dest_rel_path, verified_at=excluded.verified_at""",
                (r.connection_id, r.rel_path, r.size, r.mtime_ns, r.sha256, r.dest_rel_path, r.verified_at),
            )
            if outcome != "stat_refresh":
                self.conn.execute(
                    """INSERT INTO file_revisions(connection_id,rel_path,sha256,size,dest_rel_path,outcome,at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (r.connection_id, r.rel_path, r.sha256, r.size, r.dest_rel_path, outcome, r.verified_at),
                )
            self.conn.execute(
                "DELETE FROM pending_operations WHERE connection_id=? AND rel_path=?", (r.connection_id, r.rel_path)
            )

    def known_sha(self, cid: str, sha: str) -> bool:
        """True when this exact content was already copied by this connection (any path)."""
        return (
            self.conn.execute(
                # Only content whose receipt still stands: a manual requeue clears it.
                """SELECT 1 FROM sync_receipts WHERE connection_id=? AND sha256=? LIMIT 1""",
                (cid, sha),
            ).fetchone()
            is not None
        )

    def requeue(self, cid: str, rel: str | None = None) -> int:
        """Manual resync: forget receipts so the next run checks and copies again."""
        with self.tx():
            if rel is None:
                cur = self.conn.execute("DELETE FROM sync_receipts WHERE connection_id=?", (cid,))
            else:
                cur = self.conn.execute(
                    "DELETE FROM sync_receipts WHERE connection_id=? AND rel_path=?", (cid, rel)
                )
            return cur.rowcount

    # ---------- failures ----------
    def record_failure(self, cid: str, rel: str, error: str) -> None:
        with self.tx():
            self.conn.execute(
                """INSERT INTO pending_operations(connection_id,rel_path,kind,attempts,last_error,updated_at)
                   VALUES (?,?,'copy',1,?,?) ON CONFLICT(connection_id,rel_path,kind) DO UPDATE SET
                   attempts=attempts+1, last_error=excluded.last_error, updated_at=excluded.updated_at""",
                (cid, rel, error[:500], now_iso()),
            )

    def failures(self, cid: str) -> list[sqlite3.Row]:
        return list(
            self.conn.execute("SELECT * FROM pending_operations WHERE connection_id=? ORDER BY updated_at", (cid,))
        )

    def clear_failures(self, cid: str) -> None:
        with self.tx():
            self.conn.execute("DELETE FROM pending_operations WHERE connection_id=?", (cid,))

    # ---------- runs ----------
    def start_run(self, cid: str, trigger: str) -> int:
        with self.tx():
            cur = self.conn.execute(
                "INSERT INTO sync_runs(connection_id,trigger,started_at) VALUES (?,?,?)", (cid, trigger, now_iso())
            )
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, counts: dict[str, int], message: str | None = None) -> None:
        with self.tx():
            self.conn.execute(
                """UPDATE sync_runs SET finished_at=?, status=?, files_seen=?, copied=?, already_synced=?,
                   conflicts=?, errors=?, message=? WHERE id=?""",
                (now_iso(), status, counts.get("seen", 0), counts.get("copied", 0), counts.get("already", 0),
                 counts.get("conflicts", 0), counts.get("errors", 0), message, run_id),
            )

    def history(self, employee_key: str, limit: int = 200) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                """SELECT r.*, c.source_path, c.dest_path FROM sync_runs r
                   JOIN folder_connections c ON c.id = r.connection_id
                   WHERE c.employee_key=? ORDER BY r.id DESC LIMIT ?""",
                (employee_key, limit),
            )
        )

    def totals(self, employee_key: str) -> dict[str, Any]:
        row = self.conn.execute(
            """SELECT COALESCE(SUM(r.copied),0) copied, COALESCE(SUM(r.already_synced),0) already,
                      COALESCE(SUM(r.conflicts),0) conflicts, COALESCE(SUM(r.errors),0) errors,
                      MAX(CASE WHEN r.status IN ('ok','partial') THEN r.finished_at END) last_ok
               FROM sync_runs r JOIN folder_connections c ON c.id=r.connection_id
               WHERE c.employee_key=? AND c.removed_at IS NULL""",
            (employee_key,),
        ).fetchone()
        return dict(row)


class _Tx:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._owner = False

    def __enter__(self) -> sqlite3.Connection:
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE")
            self._owner = True
        else:
            self._owner = False
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        if not self._owner:
            return
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")


def _split_sql(script: str) -> Iterator[str]:
    for stmt in script.split(";"):
        s = stmt.strip()
        if s:
            yield s
