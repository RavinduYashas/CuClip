"""Module entry point (`python -m cuclip`)."""

from __future__ import annotations

import sys

from cuclip.app import run_app


def main() -> int:
    return run_app(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
