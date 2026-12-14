"""BACK-2704: a file the request hides is not listed as an import target.

``--exclude`` narrows the report: the excluded file is in no ranking or importer map, and imports of it
still resolve. Config ``ignore`` hides it from every walk, so an import of it resolves to nothing, in
every language (Python and JS resolved it from disk; Lua did not).
"""
import json
import subprocess
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

# language: (files, the hidden file, an importer of it)
CASES = {
    'python': ({'pyproject.toml': '', 'pkg/__init__.py': '', 'pkg/helper.py': 'X = 1\n',
                'pkg/user.py': 'from pkg.helper import X\n'}, 'pkg/helper.py', 'pkg/user.py'),
    'javascript': ({'package.json': '{}', 'helper.js': 'export default 1\n',
                    'user.js': "import h from './helper'\n"}, 'helper.js', 'user.js'),
    'lua': ({'helper.lua': 'return {}\n', 'user.lua': 'local h = require("helper")\n'}, 'helper.lua', 'user.lua'),
}
VIEWS = (['--sort=-fan-in'], ['--importers'], ['--entrypoints'], ['--components'])


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


@pytest.fixture(params=sorted(CASES))
def case(request, tmp_path):
    files, hidden, importer = CASES[request.param]
    return _write(tmp_path, files), hidden, importer


def _document(*args):
    result = _run_reveal_direct(*args, '--format', 'json')
    return json.loads(result.stdout)


def _listed(document):
    """Every file the answer names as a row or an importer."""
    body = {key: document.get(key) for key in ('entries', 'importers', 'components', 'fan_in', 'entrypoints')}
    return json.dumps(body)


@pytest.mark.parametrize('view', VIEWS, ids=lambda v: v[0])
def test_an_excluded_file_is_in_no_view(case, view):
    root, hidden, _ = case
    assert hidden not in _listed(_document('imports', str(root), *view, '--exclude', hidden))


def test_control_the_file_is_listed_without_exclude(case):
    root, hidden, _ = case
    assert hidden in _listed(_document('imports', str(root), '--sort=-fan-in'))


def test_an_excluded_file_named_directly_still_answers(case):
    root, hidden, importer = case
    document = _document('imports', str(root / hidden), '--importers', '--exclude', hidden)
    assert [Path(row['file']).name for row in document['importers']] == [Path(importer).name]


@pytest.mark.parametrize('view', VIEWS, ids=lambda v: v[0])
def test_an_ignored_file_is_in_no_view(case, view, monkeypatch):
    root, hidden, _ = case
    monkeypatch.setenv('REVEAL_IGNORE', hidden)
    assert hidden not in _listed(_document('imports', str(root), *view))


def test_an_import_of_an_ignored_file_resolves_to_nothing(case, monkeypatch):
    root, hidden, importer = case
    monkeypatch.setenv('REVEAL_IGNORE', hidden)
    rows = _document('imports', str(root))['files'][importer]
    assert [row['resolved'] for row in rows] == [None]


def test_overview_and_its_comparison_list_no_excluded_file(case):
    root, hidden, _ = case
    assert hidden not in json.dumps(_document('overview', str(root), '--exclude', hidden).get('architecture'))
    for command in (['init', '-q'], ['add', '-A'],
                    ['-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'x']):
        subprocess.run(['git', *command], cwd=root, check=True, timeout=60)
    comparison = _document('overview', str(root), '--exclude', hidden, '--against', 'HEAD')
    assert hidden not in json.dumps(comparison)
