"""Five independent financial research tools."""

import json
from pathlib import Path

DATA = Path(__file__).parent / "data"


def sample(name: str):
    """Read a bundled research fixture. Callers choose the file, never upload paths."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))
