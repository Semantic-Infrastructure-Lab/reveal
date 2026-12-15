"""``--exclude`` means the same for ``imports FILE --importers`` as for ``imports DIR --importers FILE`` (BACK-2954).

The file form resolves across the whole project but applied the patterns from the file's own directory, so a
sibling tree named by ``--exclude`` was still listed as an importer.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / '.git').mkdir()
    files = {
        'app/__init__.py': '',
        'app/lib.py': 'def f():\n    return 1\n',
        'app/use.py': 'from app.lib import f\n',
        'scripts/run.py': 'from app.lib import f\n',
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _importers(*argv):
    result = _run_reveal_direct('imports', *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    names = sorted(row['file'].replace('../', '').rsplit('/', 1)[-1] for row in answer['importers'])
    return names, sorted(w['type'] for w in answer['meta']['warnings'])


FORMS = [['app/lib.py', '--importers'], ['.', '--importers', 'app/lib.py']]


@pytest.mark.parametrize('form', FORMS, ids=['file', 'directory'])
def test_an_excluded_sibling_tree_is_not_listed(project, form):
    names, warnings = _importers(*form, '--exclude', 'scripts')
    assert names == ['use.py']
    assert 'excluded_unread' in warnings


@pytest.mark.parametrize('form', FORMS, ids=['file', 'directory'])
def test_without_exclude_both_importers_are_listed(project, form):
    assert _importers(*form)[0] == ['run.py', 'use.py']


def test_a_named_file_under_an_excluded_directory_still_answers(project):
    assert _importers('app/lib.py', '--importers', '--exclude', 'app')[0] == ['run.py', 'use.py']
