"""PyInstaller entry point for the standalone `rage` core."""

from rage.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
