"""A local PostgreSQL server for development and the browser checks, with no system install.

pgserver ships the real PostgreSQL binaries as a Python package (installed into .venv only).

    .venv/bin/python devdb.py start state/pg     # prints the DATABASE_URL; the server keeps running
    .venv/bin/python devdb.py stop state/pg
"""
import sys
from pathlib import Path

import pgserver


def main() -> None:
    cmd, folder = sys.argv[1], Path(sys.argv[2]).resolve()
    if cmd == "start":
        folder.mkdir(parents=True, exist_ok=True)
        print(pgserver.get_server(folder, cleanup_mode=None).get_uri())
    elif cmd == "stop":
        if (folder / "postmaster.pid").exists():
            pgserver.pg_ctl(["stop", "-m", "fast"], pgdata=folder)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
