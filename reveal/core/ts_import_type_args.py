"""TypeScript import types the grammar cannot read: ``f<typeof import("x")>()`` (BACK-3075),
``import("x").T`` followed by ``[...]`` or ``<...>`` (BACK-3077), and ``export type * from "x"``
(BACK-3095)."""

import re

# A call whose one type argument is an import type. The grammar reads ``<`` and ``>``
# as comparisons: an error when the call has no arguments, and a silently lost call
# when it has some.
_CALL = re.compile(
    r'(?<=[\w$\])])<'
    r'(?P<type>\s*(?:typeof\s+)?import\(\s*(?:\'[^\'\n]*\'|"[^"\n]*")\s*\)'
    r'(?:\.[A-Za-z_$][\w$]*)*\s*(?P<comma>,)?\s*)'
    r'>\((?P<empty>\s*\))?'
)


def _as_argument(match: 're.Match[str]') -> str:
    empty = match.group('empty')
    if empty is not None:
        return f"({match.group('type')}){empty[:-1]}  "
    return f"({match.group('type')}{'  ' if match.group('comma') else ', '}"


def normalize_ts_import_type_args(source: str) -> str:
    """Pass the import type as the call's first argument, at the same width.

    What is parsed only: the ``import()`` node stays, so it is read as the same edge
    as in any other type position, and the call keeps its name.
    """
    if 'import(' not in source:
        return source
    return _CALL.sub(_as_argument, source)


# ``import('x')`` and its qualified name, after an optional ``readonly``.
_IMPORT_TYPE = re.compile(
    r'(?P<readonly>\breadonly\s+(?=\(?\s*import\())?'
    r'(?P<type>\bimport\(\s*(?:\'[^\'\n]*\'|"[^"\n]*")\s*\)(?:\s*\.\s*[A-Za-z_$][\w$]*)*)'
)
_TYPE_STAR = re.compile(r'^(?P<export>[ \t]*export[ \t]+)type(?=[ \t]*\*)', re.MULTILINE)
_CLOSING = re.compile(r'\s*\)')
_PAIRS = {'[': ']', '<': '>'}


def _suffix_end(source: str, start: int) -> int:
    """Where the ``[...]`` and ``<...>`` groups starting at *start* end (*start* if none do).

    A group that holds another ``import(`` is kept: blanking it would lose that edge.
    """
    end = start
    while end < len(source) and source[end] in _PAIRS:
        opener, depth = source[end], 0
        for i in range(end, len(source)):
            if source[i] == opener:
                depth += 1
            elif source[i] == _PAIRS[opener] and source[i - 1] != '=':  # not the > of =>
                depth -= 1
                if not depth:
                    break
        if depth or 'import(' in source[end:i]:
            break
        end = i + 1
    return end


def blank_ts_type_syntax(source: str) -> str:
    """Blank what the grammar cannot read around an import type or in ``export type *``, at the same width.

    For a second parse only, of source the first one could not read: the caller keeps that
    tree only when it has no error, so code that parses is never rewritten.
    """
    source = _TYPE_STAR.sub(lambda match: match.group('export') + '    ', source)
    if 'import(' not in source:
        return source
    chars = list(source)

    def blank(start: int, end: int) -> None:
        chars[start:end] = [c if c in '\r\n' else ' ' for c in chars[start:end]]

    for match in _IMPORT_TYPE.finditer(source):
        if match.group('readonly'):
            blank(*match.span('readonly'))
        end = match.end('type')
        blank(end, _suffix_end(source, end))
        closing = _CLOSING.match(source, end)
        opening = source[:match.start()].rstrip()
        if closing and opening.endswith('('):
            after = _suffix_end(source, closing.end())
            if after > closing.end():  # ``(import('x').T)[]``: the grammar reads neither bracket
                blank(len(opening) - 1, len(opening))
                blank(closing.end() - 1, after)
    return ''.join(chars)
