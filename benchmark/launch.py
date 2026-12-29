"""Start a fixture server with TWICESAFE_DB set, for checkers that cannot pass env."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> None:
    if len(argv) != 3:
        raise SystemExit("usage: launch.py DB_PATH SERVER_SCRIPT")
    db_path = Path(argv[1]).resolve()
    server = Path(argv[2]).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TWICESAFE_DB"] = str(db_path)
    src = str(ROOT / "src")
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src if not current else src + os.pathsep + current
    os.execve(sys.executable, [sys.executable, str(server)], env)


if __name__ == "__main__":
    main(sys.argv)
