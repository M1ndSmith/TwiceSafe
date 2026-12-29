"""Print the matching ticket count for an oncecall command probe."""

from __future__ import annotations

import sys
from pathlib import Path

from count_effects import count_tickets


def main(argv: list[str]) -> None:
    if len(argv) != 3:
        raise SystemExit("usage: count_probe.py DB_PATH TITLE")
    print(count_tickets(Path(argv[1]), title=argv[2]))


if __name__ == "__main__":
    main(sys.argv)
