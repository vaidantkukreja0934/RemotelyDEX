#!/usr/bin/env python3
"""Unit regressions for v1.0.3 hardening (network accounting, approval step-up)."""
import builtins
import os
import pathlib
import sys
import tempfile
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond), extra))


def test_linux_net_bond_slaves_not_double_counted():
    from server.os_adapters.linux import LinuxAdapter

    fake_net = (
        "Inter-|   Receive |  Transmit\n"
        " face |bytes    packets\n"
        "    lo: 1000 10 0 0 0 0 0 0 1000 10 0 0 0 0 0 0\n"
        "  eth0: 5000 50 0 0 0 0 0 0 2000 20 0 0 0 0 0 0\n"
        " bond0: 9000 90 0 0 0 0 0 0 4000 40 0 0 0 0 0 0\n"
        " br0: 7000 70 0 0 0 0 0 0 3000 30 0 0 0 0 0 0\n"
        "tailscale0: 888888 1 0 0 0 0 0 0 888888 1 0 0 0 0 0 0\n"
    )
    with tempfile.NamedTemporaryFile("w", delete=False) as tf:
        tf.write(fake_net)
        path = tf.name
    real_open = builtins.open
    real_exists = os.path.exists

    def fake_open(file, *a, **kw):
        return real_open(path, *a, **kw) if str(file) == "/proc/net/dev" else real_open(file, *a, **kw)

    def fake_exists(p):
        p = str(p)
        if p == "/sys/class/net/eth0/bonding_slave":
            return True
        if p == "/sys/class/net/br0/bridge":
            return True
        if p == "/sys/class/net/bond0/bonding":
            return True
        return real_exists(p) and not p.startswith("/sys/class/net/")

    try:
        with patch("builtins.open", fake_open), patch("os.path.exists", fake_exists):
            rx, tx = LinuxAdapter().net_bytes()
        check("bond slave and bridge master excluded, bond master counted once", (rx, tx) == (9000, 4000), f"got {(rx, tx)}")
    finally:
        os.unlink(path)


def test_approval_reject_requires_step_up():
    src = (ROOT / "src" / "server" / "main.py").read_text()
    start = src.index('@app.post("/api/desktop/approvals/{rid}/reject")')
    block = src[start:start + 900]
    check("approval reject calls step-up helper", "_approval_step_up(" in block)
    check("approval reject prevents untrusted approver", "approver_trusted_id" in block)


if __name__ == "__main__":
    test_linux_net_bond_slaves_not_double_counted()
    test_approval_reject_requires_step_up()
    for name, ok, extra in RESULTS:
        print(("PASS " if ok else "FAIL ") + name + ((" :: " + str(extra)) if not ok and extra else ""))
    sys.exit(0 if all(ok for _, ok, _ in RESULTS) else 1)
