"""PyInstaller entry point (the package itself uses relative imports, so it can't be the script)."""

from wibye.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
