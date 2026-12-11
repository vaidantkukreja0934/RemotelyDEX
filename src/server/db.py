"""SQLite database initialization, safe migrations, and query helpers."""
import sqlite3
import time
from .config import DB_PATH

_db = None


def get_db() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = sqlite3.connect(str(DB_PATH), check_same_thread=False, isolation_level=None)
        _db.row_factory = sqlite3.Row
        _db.execute("PRAGMA journal_mode=WAL")
        _db.execute("PRAGMA synchronous=NORMAL")
        _db.execute("PRAGMA foreign_keys=ON")
        _init_schema(_db)
    return _db


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        display TEXT NOT NULL,
        pw TEXT NOT NULL,
        avatar_mime TEXT,
        avatar_ts INTEGER DEFAULT 0,
        prefs TEXT DEFAULT '{}',
        created INTEGER,
        totp_secret TEXT,
        totp_enabled INTEGER DEFAULT 0,
        totp_last_step INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS sess (
        id TEXT PRIMARY KEY,
        uid INTEGER NOT NULL,
        tok TEXT UNIQUE NOT NULL,
        created INTEGER,
        seen INTEGER,
        exp INTEGER,
        ip TEXT,
        ua TEXT,
        label TEXT,
        trusted_id TEXT
    );

    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER,
        kind TEXT,
        msg TEXT
    );

    CREATE TABLE IF NOT EXISTS backup_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER NOT NULL,
        code_hash TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        created INTEGER
    );

    CREATE TABLE IF NOT EXISTS webauthn_creds (
        id TEXT PRIMARY KEY,
        uid INTEGER NOT NULL,
        name TEXT NOT NULL,
        public_key_pem TEXT NOT NULL,
        sign_count INTEGER DEFAULT 0,
        transports TEXT DEFAULT '[]',
        created INTEGER,
        last_used INTEGER
    );

    CREATE TABLE IF NOT EXISTS trusted_devices (
        id TEXT PRIMARY KEY,
        uid INTEGER NOT NULL,
        name TEXT NOT NULL,
        ua TEXT,
        ip TEXT,
        created INTEGER,
        last_seen INTEGER,
        revoked INTEGER DEFAULT 0,
        approved INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS login_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER NOT NULL,
        username TEXT NOT NULL,
        ip TEXT,
        label TEXT,
        method TEXT NOT NULL,
        outcome TEXT NOT NULL,
        conn_type TEXT DEFAULT 'private'
    );

    CREATE TABLE IF NOT EXISTS public_access (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        enabled INTEGER NOT NULL DEFAULT 0,
        mode TEXT NOT NULL DEFAULT 'auto',
        custom_domain TEXT DEFAULT '',
        ddns_provider TEXT DEFAULT 'none',
        ddns_domain TEXT DEFAULT '',
        ddns_token TEXT DEFAULT '',
        relay_url TEXT DEFAULT '',
        relay_host_id TEXT DEFAULT '',
        relay_secret TEXT DEFAULT '',
        last_check INTEGER DEFAULT 0,
        last_status TEXT DEFAULT '{}'
    );

    CREATE TABLE IF NOT EXISTS app_shortcuts (
        id TEXT PRIMARY KEY,
        uid INTEGER NOT NULL,
        name TEXT NOT NULL,
        cmd TEXT NOT NULL,
        icon TEXT DEFAULT 'cmd',
        created INTEGER
    );

    CREATE TABLE IF NOT EXISTS rate_limits (
        key TEXT PRIMARY KEY,
        fails INTEGER NOT NULL DEFAULT 0,
        t0 REAL NOT NULL DEFAULT 0,
        until REAL NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS app_settings (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        view_only INTEGER NOT NULL DEFAULT 0,
        require_approval INTEGER NOT NULL DEFAULT 0,
        trust_approved_devices INTEGER NOT NULL DEFAULT 1,
        idle_lock_min INTEGER NOT NULL DEFAULT 15,
        cursor_mode TEXT NOT NULL DEFAULT 'most',
        notify_new_device INTEGER NOT NULL DEFAULT 1,
        notify_failed_login INTEGER NOT NULL DEFAULT 1,
        ntfy_url TEXT NOT NULL DEFAULT '',
        alert_webhook TEXT NOT NULL DEFAULT '',
        desktop_locked INTEGER NOT NULL DEFAULT 0
    );
    """)

    # Safe additive column migrations for v1 -> v2 upgrades
    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "totp_secret" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN totp_secret TEXT")
    if "totp_enabled" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN totp_enabled INTEGER DEFAULT 0")
    if "totp_last_step" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN totp_last_step INTEGER DEFAULT 0")
    if "session_epoch" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN session_epoch INTEGER DEFAULT 1")

    sess_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sess)").fetchall()}
    if "trusted_id" not in sess_cols:
        conn.execute("ALTER TABLE sess ADD COLUMN trusted_id TEXT")

    td_cols = {r["name"] for r in conn.execute("PRAGMA table_info(trusted_devices)").fetchall()}
    if "approved" not in td_cols:
        conn.execute("ALTER TABLE trusted_devices ADD COLUMN approved INTEGER DEFAULT 1")

    as_cols = {r["name"] for r in conn.execute("PRAGMA table_info(app_settings)").fetchall()}
    if "desktop_locked" not in as_cols:
        conn.execute("ALTER TABLE app_settings ADD COLUMN desktop_locked INTEGER NOT NULL DEFAULT 0")

    # Ensure public_access row exists and is OFF by default
    conn.execute("INSERT OR IGNORE INTO public_access(id, enabled) VALUES(1, 0)")
    conn.execute("INSERT OR IGNORE INTO app_settings(id) VALUES(1)")


def now() -> int:
    return int(time.time())


def q(sql: str, *args):
    return get_db().execute(sql, args)


def event(kind: str, msg: str) -> None:
    q("INSERT INTO events(ts, kind, msg) VALUES(?, ?, ?)", now(), kind, msg)
    q("DELETE FROM events WHERE id < (SELECT COALESCE(MAX(id), 0) - 500 FROM events)")


def log_login(username: str, ip: str, label: str, method: str, outcome: str, conn_type: str = "private") -> None:
    q(
        "INSERT INTO login_history(ts, username, ip, label, method, outcome, conn_type) VALUES(?, ?, ?, ?, ?, ?, ?)",
        now(), username, ip, label, method, outcome, conn_type,
    )
    q("DELETE FROM login_history WHERE id < (SELECT COALESCE(MAX(id), 0) - 200 FROM login_history)")
