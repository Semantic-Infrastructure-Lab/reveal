"""The row of ``--format grep``: ``path:line:text``, one to a line of stdout (BACK-3554).

Every view that takes the format prints its rows with these, so text that holds a newline (an import over several lines, a code
span that wraps) cannot begin a line that is no row. A heading has no place there, and a notice goes to stderr.
"""
import re
from typing import Any

_BREAK = re.compile(r'\s*\n\s*')


def one_line(text: Any) -> str:
    """*text* with each line break, and the blanks around it, as one space."""
    words = str(text)
    return _BREAK.sub(' ', words).strip() if '\n' in words else words


def grep_row(shown: str, line: Any, text: Any) -> str:
    """The row: *shown* is the path as it is printed (``shown_path``), *line* 0 for what is at no line of the file."""
    return f'{shown}:{line if isinstance(line, int) else 0}:{one_line(text)}'
