"""TypeScript: ``f<typeof import("x")>()``, a call the grammar cannot read (BACK-3075)."""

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
