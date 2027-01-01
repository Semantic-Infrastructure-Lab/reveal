"""Plain text: a file reveal has no analyzer for, read as lines (BACK-3027).

``reveal notes.txt``, ``reveal LICENSE`` and ``reveal guide.adoc`` exited 2 "No analyzer found". A text file you name
is still readable: its lines, a ``:N-M`` range and ``--grep`` work, and its outline says it has no structure. This is
a read, not an analysis (plan rule 6): it is never registered for an extension, so a directory walk (``check``,
``metrics``, ``overview``) still skips such files and counts them as before. A binary file keeps the refusal.
"""

from pathlib import Path
from typing import Any, Dict, List

from ..base import FileAnalyzer

# The bytes sniffed to tell text from binary: a NUL in them, or bytes that are not UTF-8, is binary.
_SNIFF_BYTES = 8192


def is_plain_text(path: str) -> bool:
    """Whether the file at *path* ``reads_as_text``. A read error is not text: the caller's own read reports it."""
    try:
        with open(path, 'rb') as handle:
            return reads_as_text(handle.read(_SNIFF_BYTES))
    except OSError:
        return False


def reads_as_text(data: bytes) -> bool:
    """Whether a file's bytes are UTF-8 text (BOM allowed) with no NUL byte in the first 8 KB."""
    head = data[:_SNIFF_BYTES]
    if b'\x00' in head:
        return False
    try:
        head.decode('utf-8')
    except UnicodeDecodeError as error:
        # A multi-byte character cut by the sniff window is still text.
        return error.start >= len(head) - 3 and error.reason == 'unexpected end of data'
    return True


class PlainTextAnalyzer(FileAnalyzer):
    """Lines without structure. Chosen only for a file named directly, by ``file_handler``; never registered."""

    type_name = 'Text'
    icon = ''
    CATEGORY = 'doc'

    def get_structure(self, **kwargs: Any) -> Dict[str, List[Dict[str, Any]]]:
        return {}

    @classmethod
    def for_path(cls, path: str) -> 'PlainTextAnalyzer':
        return cls(str(Path(path)))
