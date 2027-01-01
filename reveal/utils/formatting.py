"""Formatting utilities for reveal."""

import os
import re
import shlex
import textwrap
from typing import Any, List, Tuple


def lines_label(count: Any, grouped: bool = False) -> str:
    """'1 line', '12 lines' -- a line count with its noun (BACK-1631).

    grouped=True writes thousands separators ('1,204 lines').
    """
    shown = f"{count:,}" if grouped and isinstance(count, int) else count
    return f"{shown} line" if count == 1 else f"{shown} lines"


_IRREGULAR_PLURALS = {'child': 'children'}


def pluralize(word: str) -> str:
    """The plural of a regular English noun: ``enum`` is ``enums``, ``query`` is ``queries``, ``class`` is ``classes``;
    and of the irregular ones reveal meets (``child``, an element inside an XML element)."""
    if word in _IRREGULAR_PLURALS:
        return _IRREGULAR_PLURALS[word]
    if re.search(r'[^aeiou]y$', word):
        return word[:-1] + 'ies'
    if re.search(r'(s|x|z|ch|sh)$', word):
        return word + 'es'
    return word + 's'


def singularize(word: str) -> str:
    """The singular of a plural, ``pluralize`` read backwards; a word without a plural ending is returned as it is."""
    for one, many in _IRREGULAR_PLURALS.items():
        if word == many:
            return one
    if word.endswith('ies') and len(word) > 3:
        return word[:-3] + 'y'
    if re.search(r'(ss|x|z|ch|sh|us)es$', word):
        return word[:-2]
    if word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def category_spellings(word: str) -> Tuple[str, ...]:
    """The categories of elements a kind *word* can name, in any case: the word itself and its plural. The word as it is
    typed is read too: a plugin's category may have a capital letter (``dataClasses``)."""
    return tuple(dict.fromkeys(name for spelled in (word.lower(), word) for name in (spelled, pluralize(spelled))))


def format_size(size: int) -> str:
    """Format file size in human-readable form.

    Args:
        size: Size in bytes

    Returns:
        Human-readable size string (e.g., "1.5 KB", "3.2 MB")
    """
    size_float = float(size)
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_float < 1024.0:
            return f"{size_float:.1f} {unit}"
        size_float /= 1024.0
    return f"{size_float:.1f} TB"


_BARE_URI = re.compile(r'^[a-z][a-z0-9+]*://\S*')


def shell_command(example: str) -> str:
    """Render a help example as a paste-safe `reveal ...` command line.

    Help data stores examples either as full commands ("reveal src/ --grep x")
    or as bare URIs ("ast://src?complexity>10"). A bare URI gets the `reveal`
    prefix, and a URI with shell metacharacters (? & > < | * [ ~) is
    single-quoted: unquoted, `>10` redirects into a file and `&` backgrounds
    the command. Hand-written commands are returned unchanged.
    """
    m = _BARE_URI.match(example)
    if not m:
        return example
    uri, rest = example[:m.end()], example[m.end():]
    return f'reveal {shlex.quote(uri)}{rest}'


def dot_id(name: str) -> str:
    """*name* as a quoted Graphviz (DOT) ID: a double quote or a backslash in it is escaped, so a call text such as
    ``require("x").go`` leaves the graph valid. Every DOT view writes its names through here."""
    return '"' + name.replace('\\', '\\\\').replace('"', '\\"') + '"'


def cwd_path(root: str, name: str) -> str:
    """A path a next-step hint can print: `name` is relative to the scanned
    `root`, the hint runs from the cwd. `reveal overview://reveal` printed
    `→ reveal treesitter.py`, which fails outside reveal/ (BACK-1508).
    Relative to the cwd when the file is under it, else absolute."""
    path = name if os.path.isabs(name) or not root else os.path.join(root, name)
    path = os.path.normpath(path)
    try:
        rel = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return path if rel.startswith('..') else rel


def command_entry(command: str, text: str, column: int = 36, width: int = 120) -> List[str]:
    """One help entry: a command in its column, then what it answers wrapped to ``width`` (BACK-1055).

    A command longer than the column takes its own line and its text starts on the next, so no line passes
    ``width``. ``--agent-help`` and ``help://quick`` print their command entries through this one layout.
    """
    indent = ' ' * (column + 4)
    parts = textwrap.wrap(text, width - len(indent)) or ['']
    if len(command) > column:
        return [f'  {command}'] + [indent + part for part in parts]
    return [f'  {command:<{column}}  {parts[0]}'] + [indent + part for part in parts[1:]]
