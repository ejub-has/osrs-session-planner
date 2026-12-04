"""Loads the trimmed real wiki pages in tools/tests/real/."""
from pathlib import Path

_DIR = Path(__file__).parent / "real"


def page(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")
