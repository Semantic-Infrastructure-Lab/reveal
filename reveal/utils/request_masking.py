"""A password in the address someone asked about is not printed back (BACK-3276).

``reveal health mysql://bob:PASSWORD@db`` names its target in the row, in ``source``, in the error line, in a
``--provenance`` manifest and in the next-step hints, each written by its own view: 274 of 334 commands tried printed
the password. So it is masked once, where a run's output leaves the process, and a view has nothing to remember.

Only what the request itself spelled is replaced, as ``user:password``: a file that holds other passwords is
printed as it is.
"""
import json
import sys
from contextlib import contextmanager
from typing import Any, FrozenSet, Iterable, Iterator, Set
from urllib.parse import unquote

from .secrets import url_logins

_logins: FrozenSet[str] = frozenset()  # the ``user:password`` spellings of the requests now running


def _spellings(login: str) -> Set[str]:
    """*login* as an answer can spell it: as typed, percent-decoded, and either one inside JSON or a ``repr``."""
    end = '@' if login.startswith(':') else ''  # with no user, the '@' is what tells it from any other ':word'
    plain = {login + end, unquote(login) + end}
    return plain | {json.dumps(text, ensure_ascii=ascii)[1:-1] for text in plain for ascii in (True, False)}


def note_request(text: str) -> None:
    """Mask the passwords in *text*, a request read after the run began (a line of stdin, a configured target)."""
    global _logins
    for login in url_logins(text):
        _logins |= _spellings(login)


def masked(text: str) -> str:
    """*text* with every password the running requests spelled replaced by ``***``."""
    for login in sorted(_logins, key=len, reverse=True):
        text = text.replace(login, login.split(':', 1)[0] + ':***' + ('@' if login.endswith('@') else ''))
    return text


class _MaskedStream:
    """A text stream that writes what :func:`masked` leaves; everything else is the stream's own."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._stream.write(masked(text) if _logins else text)
        return len(text)

    def writelines(self, lines: Iterable[str]) -> None:
        for line in lines:
            self.write(line)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


@contextmanager
def masked_file(stream: Any) -> Iterator[Any]:
    """A file the caller asked for beside the answer (``--also-json``), written as stdout is."""
    with stream:
        yield _MaskedStream(stream)


@contextmanager
def request_masking(request: Iterable[str], late: bool = False) -> Iterator[None]:
    """Mask the passwords *request* (a command line's words) spells in all that is written to stdout and stderr meanwhile.

    *late*: more of the request is still to be read, by :func:`note_request`. A request with no password in it
    leaves the streams alone."""
    global _logins
    before = _logins
    for word in request:
        note_request(word)
    streams = sys.stdout, sys.stderr
    wrap = late or _logins != before
    if wrap:
        sys.stdout, sys.stderr = _MaskedStream(sys.stdout), _MaskedStream(sys.stderr)  # type: ignore[assignment]
    try:
        yield
    finally:
        if wrap:
            sys.stdout, sys.stderr = streams
        _logins = before
