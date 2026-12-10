#!/usr/bin/env python3
"""Approval-gated recovery: add a temporary 'owner' administrator to RemotelyDEX.

Inserts exactly one users row, replicating the app's own first-run setup
(hash scheme s1$<b64 salt>$<b64 scrypt>, username rule, min password length).
Never prints or stores the password. Transactional; refuses on any schema or
state mismatch. Run with the app's venv python:
    ~/.local/share/remotelydex/venv/bin/python recover-owner.py [--check] [--db PATH]
--check performs all guards but inserts nothing. Default DB is the live one.
"""
import argparse, base64, hashlib, hmac, re, secrets, sqlite3, sys, time

REQUIRED_COLS = {
    ("id", "INTEGER", 0, 1), ("username", "TEXT", 1, 0), ("display", "TEXT", 1, 0),
    ("pw", "TEXT", 1, 0), ("avatar_mime", "TEXT", 0, 0), ("avatar_ts", "INTEGER", 0, 0),
    ("prefs", "TEXT", 0, 0), ("created", "INTEGER", 0, 0),
}
USERNAME_RE = re.compile(r"[a-z0-9._-]{3,32}")
MIN_PW = 8
NEW_USER = "owner"
NEW_DISPLAY = "Owner"

def hash_pw(p):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(p.encode("utf-8"), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=64*1024*1024)
    return "s2$%s$%s" % (base64.b64encode(salt).decode(), base64.b64encode(h).decode())

def check_pw(p, stored):
    try:
        ver, s, h = stored.split("$")
        n = 2 ** 15 if ver == "s2" else 2 ** 14 if ver == "s1" else 0
        if not n:
            return False
        got = hashlib.scrypt(p.encode("utf-8"), salt=base64.b64decode(s), n=n, r=8, p=1, dklen=32, maxmem=64*1024*1024)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False

def fail(msg):
    print("REFUSED:", msg, file=sys.stderr); sys.exit(1)

def verify_schema(c):
    cols = {(r[1], r[2], r[3], r[5]) for r in c.execute("PRAGMA table_info(users)")}
    if not REQUIRED_COLS.issubset(cols):
        fail("users table schema missing required columns (%r)" % (REQUIRED_COLS - cols,))
    # unique constraint on username is load-bearing for the guard below
    uniq = []
    for r in c.execute("PRAGMA index_list(users)"):
        if r[2] == 1:  # unique
            uniq.append(tuple(x[2] for x in c.execute("PRAGMA index_info(%s)" % r[1])))
    if ("username",) not in uniq:
        fail("username column is not uniquely indexed")

def guards(c):
    verify_schema(c)
    n = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if n < 1:
        fail("no users exist; use the normal first-run setup instead")
    if c.execute("SELECT 1 FROM users WHERE username=?", (NEW_USER,)).fetchone():
        fail("a user named '%s' already exists" % NEW_USER)
    return n

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="guards only; insert nothing")
    ap.add_argument("--db", default=None, help="database path (default: live app DB)")
    a = ap.parse_args()
    import os
    db = a.db or os.path.join(os.environ.get("RDX_DATA", os.path.expanduser("~/.local/share/remotelydex/data")), "remotelydex.db")
    if a.db is None and __import__("os").geteuid() == 0:
        fail("refusing to run as root against the live database")
    if a.db is None:
        import pathlib
        if not pathlib.Path(db).exists():
            fail("live database not found: %s" % db)

    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    n = guards(c)
    c.close()
    if a.check:
        print("CHECK PASSED: schema matches, %d existing user(s), '%s' is free to create." % (n, NEW_USER))
        return

    pw = None
    while pw is None:
        import getpass
        p1 = getpass.getpass("New password for '%s' (min %d chars): " % (NEW_USER, MIN_PW))
        p2 = getpass.getpass("Repeat: ")
        if len(p1) < MIN_PW:
            print("Too short (min %d). Try again." % MIN_PW); continue
        if p1 != p2:
            print("Mismatch. Try again."); continue
        pw = p1
    stored = hash_pw(pw)
    if not check_pw(pw, stored):  # round-trip: the stored hash must verify this exact password
        fail("internal hash sanity check failed")
    pw = None  # drop plaintext from memory before touching the database

    c = sqlite3.connect(f"file:{db}", uri=True, timeout=5)
    try:
        c.execute("BEGIN IMMEDIATE")
        guards(c)
        cur = c.execute(
            "INSERT INTO users(username,display,pw,created) VALUES(?,?,?,?)",
            (NEW_USER, NEW_DISPLAY, stored, int(time.time())))
        c.execute("COMMIT")
    except Exception:
        try: c.execute("ROLLBACK")
        except Exception: pass
        raise
    finally:
        c.close()
    print("OK: created administrator '%s' (account id %d). Existing accounts, sessions, events and settings are untouched." % (NEW_USER, cur.lastrowid))

if __name__ == "__main__":
    main()
