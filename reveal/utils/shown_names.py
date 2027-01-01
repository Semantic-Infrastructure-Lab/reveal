"""How a file's name is printed: as it is, or in git's quoted form when it could pass for something else (BACK-3315).

A name may hold any byte but ``/`` and NUL. Printed raw, an ESC reaches the terminal, a newline begins a line that reads as a
row of its own, a text-direction character shows ``exe.txt`` for ``txt.exe``, and a first ``"`` reads as a name quoted here.
:func:`quoted_name` is the one escaper. ``to_posix`` (``utils.posix``), which every path of an answer passes, returns such a
name as a :class:`_NotedName`, and that type is what an answer's printer goes by: a value of a file that is spelled like a name
is content and is printed as it is.

- :func:`shown_names` gives the view of a result that a text or grep renderer prints (``rendering.base.emit_rendered``): its
  ``_NotedName`` values and keys quoted;
- a sentence (an error, a warning) was composed with a name and holds no type, so :func:`names_quoted_in` looks in it for the
  names this request noted. Only the answer's own sentences are read so (:func:`_speakers`), and what goes to stderr;
- a printer that holds the path itself (a listing, an outline, ``--grep``) calls ``utils.posix.shown_path``.

JSON holds the name itself: its strings escape already, and the Python API returns it as a plain ``str`` (:func:`plain_strings`).
A run that meets no such name notes nothing, and its text is printed as it was given. This module imports nothing of reveal's.
"""
import logging
import re
from enum import Enum
from itertools import chain
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, TypeVar

# C0, DEL and C1; the characters that embed, override or isolate a text direction; and a byte that is not UTF-8 (which Python
# holds as a lone surrogate, PEP 383).
_CONTROLS = '\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\udc80-\udcff'
_UNSAFE = re.compile(f'[{_CONTROLS}]')
_ESCAPED = re.compile(f'[{_CONTROLS}"\\\\]')
_LETTERS = {'\a': 'a', '\b': 'b', '\t': 't', '\n': 'n', '\v': 'v', '\f': 'f', '\r': 'r', '"': '"', '\\': '\\'}

# An answer's own sentences: these fields of the answer itself and of its ``meta`` (OUTPUT_CONTRACT). Anywhere else the same
# word may be a file's: a key of a JSON document, a column, a commit's message.
_SENTENCE_FIELDS = frozenset({'message', 'error', 'hint', 'next_steps'})

# Every such name this request met, by first character and length, with the form it is printed in: what a sentence is
# searched for, at a cost that does not grow with the number of names. ``request_masking`` registers its reset.
_noted: Dict[str, Dict[int, Dict[str, str]]] = {}

_T = TypeVar('_T')


class _NotedName(str):
    """A name that is quoted when printed. Making one notes it, so one a pool worker found is noted again where the row
    it is in is unpickled."""
    __slots__ = ()

    def __new__(cls, name: str) -> '_NotedName':
        _note(name)
        return super().__new__(cls, name)


class ShownName(str):
    """A name in the quoted form. It begins with a quote, so without this mark a second printer would quote it again.
    ``name`` is the name itself, for a printer that decides on the file (:func:`name_of`)."""
    name: str


def _is_quoted(name: str) -> bool:
    return name.startswith('"') or _UNSAFE.search(name) is not None


def noted_name(name: str) -> str:
    """*name* itself, noted when it is one that is printed quoted."""
    # str.isprintable is a C scan and settles nearly every path; it is False for all the characters looked for.
    if name.isprintable() and '"' not in name or isinstance(name, ShownName):
        return name
    # ``d/"a.py`` needs no quotes, and an answer that names the file alone does.
    return _NotedName(name) if _UNSAFE.search(name) or any(part.startswith('"') for part in name.split('/')) else name


def _note(name: str) -> None:
    """Remember *name* for the sentences of this request, and each part of it: one may name the file alone, or a module by its stem."""
    _note_word(name)
    for part in name.split('/'):
        for word in (part, part.rpartition('.')[0]):
            if _is_quoted(word):
                _note_word(word)


def _note_word(word: str) -> None:
    of_length = _noted.setdefault(word[0], {}).setdefault(len(word), {})
    if word not in of_length and not word.isspace():
        printed = of_length[word] = quoted_name(word)
        _noted.setdefault(printed[0], {}).setdefault(len(printed), {})[printed] = printed  # one quoted already is passed over, whole


def forget_names() -> None:
    """A request starts with none noted and leaves none."""
    _noted.clear()


def _escape(match: 're.Match[str]') -> str:
    char = match.group()
    if char in _LETTERS:
        return '\\' + _LETTERS[char]
    return ''.join(f'\\{byte:03o}' for byte in char.encode('utf-8', 'surrogateescape'))


def quoted_name(name: str) -> str:
    """*name* as it is printed: itself, or ``"esc\\033[31mred.py"`` when it holds a character of ``_CONTROLS`` or begins with
    a quote. As in git, the escapes are C's, an octal for each byte where C has no letter; other text beyond ASCII stays as it is."""
    if name.isprintable() and not name.startswith('"') or isinstance(name, ShownName) or not _is_quoted(name):
        return name
    shown = ShownName(f'"{_ESCAPED.sub(_escape, name)}"')
    shown.name = name
    return shown


def name_of(shown: str) -> str:
    """The name a printer was handed as *shown*, quoted or not."""
    return shown.name if isinstance(shown, ShownName) else shown


def shown_names(value: _T) -> _T:
    """*value* (a result, or a part of one) with every name in it, a field or a key, as :func:`quoted_name` prints it."""
    _note_again(value)
    if not _noted:
        return value
    view: _T = _copied(value, _shown)
    for speaker in _speakers(view):
        speaker.update({field: _sentences(speaker[field]) for field in _SENTENCE_FIELDS & speaker.keys()})
    return view


def plain_strings(value: Any) -> Any:
    """A copy of *value*, an answer that leaves reveal (the Python API), in which every text is exactly a ``str``: a name's mark, and
    any other a text carries inside (``causes.EnvironmentalCause``), is a subclass, which YAML refuses to write."""
    return _copied(value, _plain)


def _plain(value: Any) -> Any:
    if type(value) is str or not isinstance(value, str) or isinstance(value, Enum):
        return value
    return value[:]  # a slice is a plain str


def _shown(value: Any) -> Any:
    return quoted_name(value) if isinstance(value, _NotedName) else value


def _copied(value: Any, leaf: Callable[[Any], Any]) -> Any:
    """*value* with each dict, list and tuple in it copied and ``leaf(item)`` for every key and every other item.

    It does not call itself for a level: a JSON value may nest 900 deep, and Python's own stack holds 1,000 calls."""
    answer: List[Any] = [value]
    part: Any
    unfilled: List[Any] = [answer]  # copies that still hold the items of what they copy
    tuples: List[Tuple[Any, Any, List[Any]]] = []  # (the copy it is in, its key or index there, its items)
    while unfilled:
        copy = unfilled.pop()
        for at, item in copy.items() if isinstance(copy, dict) else enumerate(copy):
            kind = type(item)
            if isinstance(item, dict):
                copy[at] = part = {_copied(key, leaf) if type(key) is tuple else leaf(key): held for key, held in item.items()}
                unfilled.append(part)
            elif kind is list or kind is tuple:
                copy[at] = part = list(item)
                unfilled.append(part)
                if kind is tuple:
                    tuples.append((copy, at, part))
            else:
                copy[at] = leaf(item)
    for copy, at, items in reversed(tuples):  # the innermost first: a tuple is made once its own items are
        copy[at] = tuple(items)
    return answer[0]


def _note_again(value: Any) -> None:
    """Note the names *value* holds: a row an earlier request cached brings them to this one's sentences."""
    unread: List[Any] = [(value,)]
    while unread:
        held = unread.pop()
        for item in chain(held, held.values()) if isinstance(held, dict) else held:
            kind = type(item)
            if kind is str or kind is int:  # nearly every one: an answer with no such name is read through for nothing
                continue
            if kind is _NotedName:
                _note(item)
            elif kind is list or kind is tuple or isinstance(item, dict):
                unread.append(item)


def _speakers(answer: Any) -> List[Dict[Any, Any]]:
    """The parts of *answer* whose ``_SENTENCE_FIELDS`` are reveal's own words: the answer, and the entries of its ``meta``."""
    if not isinstance(answer, dict):
        return []
    meta = answer.get('meta')
    lists = [meta.get(name) for name in ('warnings', 'errors')] if isinstance(meta, dict) else []
    return [answer, *(entry for entries in lists if isinstance(entries, list) for entry in entries if isinstance(entry, dict))]


def _sentences(value: Any) -> Any:
    if isinstance(value, str):
        return names_quoted_in(value)
    return [_sentences(item) for item in value] if isinstance(value, list) else value


def names_quoted_in(text: str) -> str:
    """*text*, a message, with each noted name in it quoted. The longest first: a path is quoted whole, not the name it ends with."""
    if not _noted or not ('"' in text or _UNSAFE.search(text)):
        return text
    parts, done, at = [], 0, 0
    while at < len(text):
        found = _name_at(text, at) if text[at] in _noted else None
        if found is None:
            at += 1
            continue
        name, printed = found
        parts += [text[done:at], printed]
        done = at = at + len(name)
    return ''.join([*parts, text[done:]])


def _name_at(text: str, at: int) -> Optional[Tuple[str, str]]:
    """The longest noted name that begins at *at*, and its printed form."""
    by_length = _noted.get(text[at], {})
    for length in sorted(by_length, reverse=True):
        name = text[at:at + length]
        printed = by_length[length].get(name)
        if printed is not None and (printed == name or _stands_alone(text, at, name)):
            return name, printed
    return None


def _stands_alone(text: str, at: int, name: str) -> bool:
    """Whether *name* is meant at *at*. One that is only told by its first quote is taken as a word of its own: ``"b`` also begins ``"bin"``."""
    return _UNSAFE.search(name) is not None or not (
        re.match(r'[\w/\\]', text[at - 1:at]) or re.match(r'\w', text[at + len(name):at + len(name) + 1]))


class MessageStream:
    """stderr, where a run writes only messages: each is written as :func:`names_quoted_in` gives it."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._stream.write(names_quoted_in(text))
        return len(text)

    def writelines(self, lines: Iterable[str]) -> None:
        for line in lines:
            self.write(line)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


class QuotedNames(logging.Filter):
    """Quotes a hostile file name in a log record: the SDK's handler folds a record to the width of a terminal, and a name that is
    folded is found by nothing that reads the text afterwards (``mcp_server._capture``)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg, record.args = names_quoted_in(record.getMessage()), ()
        except Exception:  # boundary-ok: broad-except -- any library's record, whose arguments may not fit its format or have no text: left as it is, and the handler, which formats it next, reports it
            return True
        return True
