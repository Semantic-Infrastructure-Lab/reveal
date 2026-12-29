"""BACK-3265: a hint setting that cannot be used is refused before anything is printed.

``REVEAL_BREADCRUMBS`` and ``display.breadcrumbs`` were read where the hints are printed, after the answer: a text read or check
printed all of it and then exited 2, so a script had a whole answer on stdout and an exit code that said the request was invalid.
"""
import io
import os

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
