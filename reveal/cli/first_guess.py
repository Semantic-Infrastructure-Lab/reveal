"""Teaching errors for first guesses that are not reveal commands (BACK-2990).

An agent's first try at "who calls X" or "where does this text occur" is often a word reveal never had
(``reveal callers X``, ``reveal grep X DIR``) or a ``calls`` control given to a path read
(``reveal FILE FUNC --callers``). These used to fail as a missing path or as argparse's bare
"unrecognized arguments", which name no working command. Each still exits 2; the message now names the
command that answers. One table, read by the two places such a guess fails: the missing-path check of a
path read and the main parser's unrecognized-arguments error. These words were never reveal spellings, so
they are not RETIREMENTS rows.
"""
from __future__ import annotations

import os
import shlex
from typing import Callable, Dict, Optional, Sequence

_CALLS_FLAG = {'callers': '--callers', 'usages': '--callers', 'references': '--callers', 'callees': '--callees'}
_CALLS_FLAGS = ('--callers', '--callees')


def _q(word: str) -> str:
    return shlex.quote(word)


def _calls(word: str, rest: Sequence[str]) -> str:
    flag = _CALLS_FLAG[word]
    if not rest:
        return f'reveal {word} is not a command; use: reveal calls PATH {flag} NAME'
    return f'reveal {word} is not a command; use: reveal calls {_q(rest[1] if len(rest) > 1 else ".")} {flag} {_q(rest[0])}'


def _grep(word: str, rest: Sequence[str]) -> str:
    if not rest:
        return f'reveal {word} is not a command; use: reveal PATH --grep PATTERN'
    return f'reveal {word} is not a command; use: reveal {_q(rest[1] if len(rest) > 1 else ".")} --grep {_q(rest[0])}'


# The guessed first word -> the teaching message, given the positionals typed after it.
FIRST_WORDS: Dict[str, Callable[[str, Sequence[str]], str]] = {
    **{word: _calls for word in _CALLS_FLAG},
    'grep': _grep,
    'search': _grep,
}


def first_word_teaching(word: Optional[str], rest: Sequence[str] = ()) -> Optional[str]:
    """The teaching message when *word*, read as a path that does not exist, is a guessed command; else None."""
    if not word or word not in FIRST_WORDS or os.path.exists(word):
        return None
    return FIRST_WORDS[word](word, [token for token in rest if token])


def calls_flag_teaching(path: Optional[str], element: Optional[str], extras: Sequence[str]) -> Optional[str]:
    """The teaching message when a path read was given ``--callers``/``--callees``, which are ``reveal calls``
    controls; else None. *extras*: the unrecognized tokens, in order (``--callers NAME`` leaves NAME there when the
    element positional is already taken). Callers come from the whole project, so a file names ``.``; a file's
    callees name it as ``FILE:NAME`` (one file's definitions)."""
    at = next((i for i, token in enumerate(extras) if token.partition('=')[0] in _CALLS_FLAGS), None)
    if at is None or not path or '://' in path:
        return None
    flag, _, value = extras[at].partition('=')
    following = extras[at + 1] if at + 1 < len(extras) and not extras[at + 1].startswith('-') else None
    name = value or following or element or 'NAME'
    is_file = os.path.isfile(path)
    if flag == '--callees' and is_file:
        target, scope = f'{path}:{name}', '.'
    else:
        target, scope = name, '.' if is_file else path
    return (f'{flag} is not an option of a path read; it belongs to reveal calls: '
            f'reveal calls {_q(scope)} {flag} {_q(target)}')


def unrecognized_teaching(args, message: str) -> Optional[str]:
    """The teaching message for argparse's "unrecognized arguments" error of the main parser, or None: a guessed first
    word with more positionals than a path read takes, or a ``calls`` control given to a path read."""
    if not message.startswith('unrecognized arguments:'):
        return None
    extras = message.partition(':')[2].split()
    path, element = getattr(args, 'path', None), getattr(args, 'element', None)
    positionals = [element] if element else []
    return (first_word_teaching(path, positionals + [t for t in extras if not t.startswith('-')])
            or calls_flag_teaching(path, element, extras))
