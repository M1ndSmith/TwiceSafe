"""Create an empty tickets database so observers can open it before the first write."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def main(argv: list[str]) -> None:
    if len(argv) not in {2, 3}:
        raise SystemExit("usage: init_db.py DB_PATH [SEED_SQL]")
    path = Path(argv[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = Path(argv[2]) if len(argv) == 3 else None
    with sqlite3.connect(path) as conn:
        if seed is None:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
            )
        else:
            conn.executescript(seed.read_text(encoding="utf-8"))
        conn.commit()


if __name__ == "__main__":
    main(sys.argv)
