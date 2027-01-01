"""A password in the address someone asked about is not printed back (BACK-3276).

``reveal health mysql://bob:PASSWORD@db`` names its target in the row, in ``source``, in the error line, in a
``--provenance`` manifest and in the next-step hints, each written by its own view: 274 of 334 commands tried printed
the password. So it is masked once, where a run's output leaves the process, and a view has nothing to remember.

Only what the request itself spelled is replaced: a file that holds other passwords is printed as it is. A view that
splits the address prints a piece of it (``Invalid port number: PASSWORD@db``), so the pieces are masked too: anywhere
when the piece looks like nothing else, and beside its ``user:`` or its ``@`` when it could be a word or a number of the
answer.
"""
import json
import re
import sys
from contextlib import contextmanager
from typing import Any, FrozenSet, Iterable, Iterator, Tuple
from urllib.parse import unquote

from .request_cache import register_request_cache
from .secrets import url_logins
from .shown_names import MessageStream, forget_names, noted_name

register_request_cache('shown_names', forget_names, last=True)

_spelled: FrozenSet[Tuple[str, str]] = frozenset()  # what the requests now running spell, and what is printed for it

_SEPARATORS = re.compile(r'[/?#@:]')
_DISTINCTIVE_LENGTH = 6


def _is_distinctive(piece: str) -> bool:
    """Whether *piece* can be masked wherever it stands: no key or number of an answer is spelled like it."""
    return (len(piece) >= _DISTINCTIVE_LENGTH and re.search(r'[^\W\d_]', piece) is not None
            and re.fullmatch('[a-z_]+', piece) is None)


def _masks(login: str) -> Iterator[Tuple[str, str]]:
    """What to look for, and what to print instead, for one ``user:password``."""
    user, _, password = login.partition(':')
    end = '' if user else '@'  # with no user, the '@' is what tells it from any other ':word'
    yield f'{user}:{password}{end}', f'{user}:***{end}'
    pieces = [piece for piece in _SEPARATORS.split(password) if piece]
    if not pieces:
        return
    if user or (len(pieces[0]) >= _DISTINCTIVE_LENGTH and not pieces[0].isdigit()):
        yield f'{user}:{pieces[0]}', f'{user}:***'
    for piece in {password, *pieces}:
        if _is_distinctive(piece):
            yield piece, '***'
    for piece in {password, pieces[-1]}:
        if len(piece) > 1:
            yield f'{piece}@', '***@'


def _spellings(login: str) -> Iterator[Tuple[str, str]]:
    """:func:`_masks` as an answer can spell them: as typed or percent-decoded, its ``@`` escaped in a DNS name or not,
    and any of them inside JSON or a ``repr``."""
    for text in {login, unquote(login)}:
        for plain in _masks(text):
            for find, shown in (plain, tuple(part.replace('@', '\\@') for part in plain)):
                yield find, shown
                for ascii in (True, False):
                    yield json.dumps(find, ensure_ascii=ascii)[1:-1], json.dumps(shown, ensure_ascii=ascii)[1:-1]


def note_request(text: str) -> None:
    """Mask the passwords in *text*, a word of the request, also one read after the run began (a line of stdin, a configured
    target), and note the name it may be: an error prints it back before any path is made of it (``shown_names``)."""
    global _spelled
    name = text.strip().lstrip('@')  # ``@FILE`` is a list to read
    for part in (name, name.rpartition('@')[0]):  # and ``git://FILE@REF`` a file at a revision
        noted_name(part)
    for login in url_logins(text):
        _spelled |= frozenset(_spellings(login))


def masked(text: str) -> str:
    """*text* with every password the running requests spelled replaced by ``***``."""
    for find, shown in sorted(_spelled, key=lambda entry: (-len(entry[0]), entry)):
        text = text.replace(find, shown)
    return text


class _MaskedStream:
    """A text stream that writes what :func:`masked` leaves; everything else is the stream's own."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._stream.write(masked(text) if _spelled else text)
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
    leaves stdout alone. stderr always quotes a name that holds a control character (``MessageStream``, BACK-3315)."""
    global _spelled
    before = _spelled
    for word in request:
        note_request(word)
    streams = sys.stdout, sys.stderr
    wrap = late or _spelled != before
    sys.stderr = MessageStream(sys.stderr)  # type: ignore[assignment]
    if wrap:
        sys.stdout, sys.stderr = _MaskedStream(sys.stdout), _MaskedStream(sys.stderr)  # type: ignore[assignment]
    try:
        yield
    finally:
        sys.stdout, sys.stderr = streams
        _spelled = before
