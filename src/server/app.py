#!/usr/bin/env python3
"""RemotelyDEX server entrypoint (supports running directly or as a package)."""
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

if __name__ == "__main__":
    if "--version" in sys.argv:
        from server.config import VERSION
        print(VERSION)
        sys.exit(0)
    from server.db import get_db
    get_db()
    if "--show-setup-secret" in sys.argv:
        from server.security import show_setup_secret
        sys.exit(show_setup_secret())
    from server.main import main
    main()
else:
    from server.db import get_db
    from server.main import app, main  # noqa: F401
