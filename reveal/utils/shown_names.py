"""How a file's name is printed: as it is, or in git's quoted form when it could pass for something else (BACK-3315).

A name may hold any byte but ``/`` and NUL. Printed raw, an ESC reaches the terminal, a newline begins a line that reads as a
row of its own, a text-direction character shows ``exe.txt`` for ``txt.exe``, and a first ``"`` reads as a name quoted here.
:func:`quoted_name` is the one escaper. ``to_posix`` (``utils.posix``), which every path of an answer
passes, notes each such name here, so what prints an answer finds them without knowing which of its fields are paths:

- :func:`shown_names` gives the view of a result that a text or grep renderer prints (``rendering.base.emit_rendered``);
- :func:`names_quoted_in` quotes them inside a sentence (an error, a warning), whose words a message was composed with;
- a printer that holds the path itself (a listing, an outline, ``--grep``) calls ``utils.posix.shown_path``.

JSON holds the name itself: its strings escape already. A run that meets no such name notes nothing, and all of these
return what they were given. It imports nothing of reveal's.
"""
import re
from typing import Any, Iterable, Set, TypeVar

# C0, DEL and C1; the characters that embed, override or isolate a text direction; and a byte that is not UTF-8 (which Python
# holds as a lone surrogate, PEP 383).
_CONTROLS = '\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\udc80-\udcff'
_UNSAFE = re.compile(f'[{_CONTROLS}]')
_ESCAPED = re.compile(f'[{_CONTROLS}"\\\\]')
_LETTERS = {'\a': 'a', '\b': 'b', '\t': 't', '\n': 'n', '\v': 'v', '\f': 'f', '\r': 'r', '"': '"', '\\': '\\'}

# The answer's own sentences, which may be composed with a name (OUTPUT_CONTRACT): quoted inside, not only when equal to one.
_SENTENCE_FIELDS = frozenset({'message', 'error', 'hint', 'next_steps'})

_noted: Set[str] = set()  # every such name this request met (``request_masking`` registers its reset)
_any_met = False  # whether this process ever met one: a row that an earlier request cached still holds its _NotedName

_T = TypeVar('_T')


class _NotedName(str):
    """A name that is quoted when printed. Making one notes it, so one a pool worker found is noted again where the row
    it is in is unpickled."""
    __slots__ = ()

    def __new__(cls, name: str) -> '_NotedName':
        global _any_met
        _any_met = True
        _noted.add(name)
        for part in name.split('/'):  # an answer may name the file alone, or a module by the file's stem
            _noted.update(word for word in (part, part.rpartition('.')[0]) if _is_quoted(word))
        return super().__new__(cls, name)


class ShownName(str):
    """A name in the quoted form. It begins with a quote, so without this mark a second printer would quote it again."""
    __slots__ = ()


def _is_quoted(name: str) -> bool:
    return name.startswith('"') or _UNSAFE.search(name) is not None


def noted_name(name: str) -> str:
    """*name* itself, noted when it is one that is printed quoted."""
    # str.isprintable is a C scan and settles nearly every path; it is False for all the characters looked for.
    if name.isprintable() and '"' not in name or isinstance(name, ShownName):
        return name
    # ``d/"a.py`` needs no quotes, and an answer that names the file alone does.
    return _NotedName(name) if _UNSAFE.search(name) or any(part.startswith('"') for part in name.split('/')) else name


def forget_names() -> None:
    """A new request starts with none noted."""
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
    return ShownName(f'"{_ESCAPED.sub(_escape, name)}"')


def shown_names(value: _T) -> _T:
    """*value* (a result, or a part of one) with every noted name in it, a field or a key, as :func:`quoted_name` prints it."""
    view: _T = _view(value) if _any_met else value
    return view


def _view(value: Any) -> Any:
    if isinstance(value, str):
        return quoted_name(value) if isinstance(value, _NotedName) or value in _noted else value
    if isinstance(value, dict):
        return {_view(key): _sentences(item) if key in _SENTENCE_FIELDS else _view(item) for key, item in value.items()}
    if type(value) in (list, tuple):
        return type(value)(_view(item) for item in value)
    return value


def _sentences(value: Any) -> Any:
    if isinstance(value, str):
        return names_quoted_in(value)
    return [_sentences(item) for item in value] if isinstance(value, list) else _view(value)


def names_quoted_in(text: str) -> str:
    """*text*, a message, with each noted name in it quoted. The longest first: a path is quoted whole, not the name it ends with."""
    if not _noted or not ('"' in text or _UNSAFE.search(text)):
        return text
    met = sorted((name for name in _noted if name in text and not name.isspace()), key=lambda name: (-len(name), name))
    if not met:
        return text
    shown = {quoted_name(name) for name in met}  # one that is quoted already is passed over, whole
    words = '|'.join([*map(re.escape, sorted(shown, key=len, reverse=True)), *map(_in_a_sentence, met)])
    return re.sub(words, lambda match: match.group() if match.group() in shown else quoted_name(match.group()), text)


def _in_a_sentence(name: str) -> str:
    """The pattern of *name*. One that is only told by its first quote is taken as a word of its own: ``"b`` also begins ``"bin"``."""
    return re.escape(name) if _UNSAFE.search(name) else rf'(?<![\w/\\]){re.escape(name)}(?!\w)'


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
