"""Open an SQLite database file read-only, by its path, whatever characters the path holds."""
import sqlite3
from pathlib import Path
from typing import Callable, Optional


def connect_readonly(path: Path, connector: Optional[Callable[..., sqlite3.Connection]] = None) -> sqlite3.Connection:
    """A read-only connection to the file at *path*, rows as ``sqlite3.Row``.

    SQLite reads ``file:`` text as a URI, so the path goes in escaped (``Path.as_uri``): pasted in raw, ``#`` cut it
    at a fragment and dropped ``?mode=ro`` (SQLite then created the file before ``#``), ``%41`` was decoded and a
    leading ``//`` read as a URI authority (BACK-2953). *connector* stands in for ``sqlite3.connect`` in tests.
    """
    conn = (connector or sqlite3.connect)(Path(path).absolute().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    return conn
