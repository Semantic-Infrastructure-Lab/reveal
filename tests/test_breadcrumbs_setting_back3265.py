"""BACK-3265: a hint setting that cannot be used is refused before anything is printed.

``REVEAL_BREADCRUMBS`` and ``display.breadcrumbs`` were read where the hints are printed, after the answer: a text read or check
printed all of it and then exited 2, so a script had a whole answer on stdout and an exit code that said the request was invalid.
"""
import io
import os
import shutil

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

PY = 'import os\n\n\ndef f(a):\n    try:\n        return a\n    except:\n        return None\n'

# Every route that prints hints: the calls of print_breadcrumbs.
ROUTES = {
    'file': ('a.py',), 'outline': ('a.py', '--outline'), 'typed': ('a.py', '--typed'), 'head': ('a.py', '--head', '1'),
    'element': ('a.py', 'f'), 'section': ('a.md', 'Two'), 'line': ('a.py', ':5'), 'meta': ('a.py', '--meta'),
    'check file': ('check', 'a.py'), 'check directory': ('check', '.'),
    'stdin': ('--stdin',), 'check stdin': ('check', '--stdin'),
}
SILENT = {
    'json': ('a.py', '--format', 'json'), 'grep': ('a.py', '--format', 'grep'), 'check json': ('check', 'a.py', '--format', 'json'),
    'element grep': ('a.py', 'f', '--format', 'grep'), 'section grep': ('a.md', 'Two', '--format', 'grep'),
    'check grep': ('check', '.', '--format', 'grep'), 'overview': ('overview', '.'), 'ast': ('ast', '.'),
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name not in ('REVEAL_MAX_WORKERS', 'REVEAL_DISK_CACHE'):
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text(PY, encoding='utf-8')
    (root / 'a.md').write_text('# One\n\ntext\n\n## Two\n\nmore\n', encoding='utf-8')
    monkeypatch.chdir(root)
    return root


@pytest.fixture(params=['REVEAL_BREADCRUMBS', 'display.breadcrumbs', 'display'])
def unusable(request, project, monkeypatch):
    """Sets one unusable hint setting; what the refusal names."""
    if request.param == 'REVEAL_BREADCRUMBS':
        monkeypatch.setenv('REVEAL_BREADCRUMBS', 'maybe')
        return 'REVEAL_BREADCRUMBS'
    value = '{breadcrumbs: 5}' if request.param == 'display.breadcrumbs' else 'off'
    (project / '.reveal.yaml').write_text(f'root: true\ndisplay: {value}\n', encoding='utf-8')
    return (project / '.reveal.yaml').as_posix()


def _run(monkeypatch, argv):
    if '--stdin' in argv:
        monkeypatch.setattr('sys.stdin', io.StringIO('a.py\n'))
    reset_request_caches()
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


@pytest.mark.parametrize('route', sorted(ROUTES))
def test_it_is_refused_with_nothing_printed(monkeypatch, unusable, route):
    run = _run(monkeypatch, ROUTES[route])
    assert (run.returncode, run.stdout) == (2, ''), (run.returncode, run.stdout[-300:], run.stderr[-300:])
    assert unusable in run.stderr


@pytest.mark.parametrize('route', sorted(ROUTES))
def test_a_usable_one_answers(project, monkeypatch, route):
    """Control."""
    monkeypatch.setenv('REVEAL_BREADCRUMBS', 'off')
    run = _run(monkeypatch, ROUTES[route])
    assert run.returncode in (0, 1) and run.stdout, (run.returncode, run.stderr[-300:])


@pytest.mark.parametrize('route', sorted(SILENT))
def test_an_answer_without_hints_does_not_read_it(monkeypatch, unusable, route):
    """Control: only an answer that reads a setting fails on it."""
    assert _run(monkeypatch, SILENT[route]).returncode in (0, 1)


# --- a typed --breadcrumbs (BACK-3519 point 7) ------------------------------------------------------------------

def _run_afresh(project, monkeypatch, argv):
    """``_run`` as a user's first: some hints are printed once and marked as shown in the data folder."""
    shutil.rmtree(project.parent / 'data', ignore_errors=True)
    return _run(monkeypatch, argv)


TYPED = {'on': ('--breadcrumbs', 'on'), 'off': ('--breadcrumbs', 'off'), '-q': ('-q',)}


@pytest.mark.parametrize('typed', sorted(TYPED))
@pytest.mark.parametrize('route', sorted(ROUTES))
def test_a_typed_flag_leaves_the_variable_unread(project, monkeypatch, route, typed):
    """As a typed --format leaves REVEAL_FORMAT: one that cannot be used no longer fails the request, and the answer is the
    one given without the variable."""
    plain = _run_afresh(project, monkeypatch, (*ROUTES[route], *TYPED[typed]))
    monkeypatch.setenv('REVEAL_BREADCRUMBS', 'maybe')
    run = _run_afresh(project, monkeypatch, (*ROUTES[route], *TYPED[typed]))
    assert (run.returncode, run.stdout, run.stderr) == (plain.returncode, plain.stdout, plain.stderr)
    assert run.returncode in (0, 1) and run.stdout, (run.returncode, run.stderr[-300:])
    assert 'REVEAL_BREADCRUMBS' not in run.stderr


@pytest.mark.parametrize('route', ['file', 'element', 'check directory'])
def test_a_typed_flag_wins_over_a_usable_variable(project, monkeypatch, route):
    """On prints hints that off does not, whatever the variable says. (Of these files the other routes have none to print.)
    ``check DIR`` read no typed flag: it said that the flag has no effect."""
    monkeypatch.setenv('REVEAL_BREADCRUMBS', 'off')
    on = _run_afresh(project, monkeypatch, (*ROUTES[route], '--breadcrumbs', 'on'))
    monkeypatch.setenv('REVEAL_BREADCRUMBS', 'on')
    off = _run_afresh(project, monkeypatch, (*ROUTES[route], '--breadcrumbs', 'off'))
    assert len(on.stdout) > len(off.stdout), (route, on.stdout[-200:], on.stderr[-300:])
    assert 'no effect' not in on.stderr


def test_the_config_loader_still_reads_the_other_variables(project, monkeypatch):
    """Control: only the variable of the flag typed is left unread."""
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', 'x')
    run = _run(monkeypatch, ('check', 'a.py', '--breadcrumbs', 'on'))
    assert run.returncode == 2 and 'REVEAL_C901_THRESHOLD' in run.stderr
