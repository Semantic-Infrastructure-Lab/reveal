"""Which answer of ``reveal check`` and ``reveal health`` reads which option (BACK-3243, BACK-3247).

The two commands that are no declared noun and answer about a target. Each row says who reads an option, and the judge is
the path read's (``path_reads.first_unread``): an option the answer does not read exits 2 before a file is read, and so
does one with no row. Their options were judged after the answer, by whether code had looked at them, so
``reveal check a.py --exclude a.py`` checked a.py and exited 0. ``tests/test_check_and_health_options_back3243.py`` runs
every option of both parsers against every answer.
"""
from __future__ import annotations

import shlex
from argparse import ArgumentParser
from pathlib import Path
from typing import Any, Dict, Optional

from ..defaults import option_defaults_of, option_names_of
from ..invocation import typed_spelling
from .formats import unsupported_format
from .path_reads import PathTarget, Reader, _anywhere, _nowhere, _view, first_unread

_EVERY = Reader(_anywhere, 'every answer')
# A removed spelling: reading it says its RETIREMENTS row, which names what to write instead.
_REMOVED = Reader(_anywhere, 'nothing: it was removed')
_COSTS = 'the cost table (--profile-rules)'

# The answers of check: a file, a directory, a list (--stdin) and a directory's cost table.
_CHECK_VIEWS = {'file': 'the check of one file', 'directory': 'the check of a directory', 'list': 'the check of a list (--stdin)',
                'costs': _COSTS}
_FINDINGS = Reader(_view('file', 'directory', 'list'), 'the report of findings, not ' + _COSTS)


def _walk(flag: str) -> Reader:
    return Reader(_view('directory', 'costs'), f'a directory (reveal check DIR {flag})')


_CHECK_READERS: Dict[str, Reader] = {
    **{dest: _EVERY for dest in ('format', 'copy', 'perf', 'provenance', 'breadcrumbs', 'max_snippet_chars', 'select', 'ignore', 'profile')},
    **{dest: _REMOVED for dest in ('also_json', 'config', 'rules', 'explain')},
    'stdin': Reader(_view('list'), 'nothing: it is an answer of its own'),
    # What is checked.
    'exclude': _walk('--exclude PATTERN'), 'respect_gitignore': _walk('--respect-gitignore off'), 'recursive': _walk('--recursive'),
    'changed': _walk('--changed RANGE'), 'profile_rules': _walk('--profile-rules'),
    # What is reported, and the exit code. The cost table reports no finding, and always exits 0.
    **{dest: _FINDINGS for dest in ('output', 'fail_on', 'severity', 'group', 'snippets', 'max_items')},
    'exit_zero': _EVERY,
    'limit': Reader(_view('directory', 'list'), 'the check of a directory or a list (it counts files)'),
    'verbose': Reader(_nowhere, 'nothing: check has no detail levels'),
    'only_failures': Reader(_nowhere, 'reveal health; check prints only findings'),
    'advanced': Reader(_nowhere, 'a URI health check (reveal ssl://HOST --check --advanced)'),
}

_HEALTH_VIEWS = {'targets': 'the health check of its targets', 'list': 'the health check of a list (--stdin)'}
_HEALTH_READERS: Dict[str, Reader] = {
    **{dest: _EVERY for dest in ('format', 'output', 'copy', 'perf', 'provenance', 'breadcrumbs', 'fail_on', 'stdin', 'only_failures',
                                 'summary')},
    'also_json': _REMOVED,
    'expiring_within': _EVERY,  # an ssl:// target reads it; a list is read before one is missed
    'health_all': Reader(_view('targets'), 'the targets named and the ones .reveal.yaml lists, not a list'),
    'verbose': Reader(_nowhere, 'nothing: health has no detail levels'),
}
COMMAND_READERS = {'check': _CHECK_READERS, 'health': _HEALTH_READERS}
_NO_ROW = Reader(_nowhere, lambda target, word: 'reveal COMMAND --help lists the options')


def _answer(command: str, args: Any) -> Optional[tuple]:
    """(the answer *args* asks for, what to call it); None when the target is one the command itself refuses."""
    if getattr(args, 'stdin', False):
        view = 'list'
    elif command == 'health':
        view = 'targets'
    else:
        path = Path(getattr(args, 'path', None) or '.')
        if not path.exists():
            return None
        view = 'file' if not path.is_dir() else 'costs' if getattr(args, 'profile_rules', False) else 'directory'
    return PathTarget(view), {'check': _CHECK_VIEWS, 'health': _HEALTH_VIEWS}[command][view]


def refuse_unread_options(command: str, parser: ArgumentParser, args: Any) -> None:
    """Exit 2 when *args*, *command*'s parsed request, gives an option its answer does not read; another command's options
    are its declared parser's to judge."""
    if command not in COMMAND_READERS:
        return
    from ...utils.query_binding import verbose_without_detail
    from .declared import refuse_request
    target = getattr(args, 'path', None) or ' '.join(getattr(args, 'targets', None) or ()) or '.'
    if getattr(args, 'verbose', False) is True:  # --detail full, which neither has levels of (BACK-2961)
        refuse_request(command, target, verbose_without_detail(f"'reveal {command}'", typed_spelling('verbose', '--verbose')), args)
    asked = _answer(command, args)
    if asked is None:
        return
    readers, defaults = COMMAND_READERS[command], option_defaults_of(parser)
    reason = first_unread(defaults, lambda dest: readers.get(dest, _NO_ROW), asked[0], args, shlex.quote(target), asked[1],
                          defaults, option_names_of(parser))
    if reason is None and asked[0].view == 'costs':
        reason = unsupported_format(args, ('text',), _COSTS)
    if reason:
        refuse_request(command, target, reason.removeprefix('Error: '), args)
