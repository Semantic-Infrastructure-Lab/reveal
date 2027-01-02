"""``reveal overview --format json`` has one spelling of entrypoints in every key, map and comparison (BACK-3390, L3)."""
import json
import subprocess

import pytest

from conftest import _run_reveal_in


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'helper.py').write_text('VALUE = 1\n', encoding='utf-8')
    (tmp_path / 'app.py').write_text('import helper\n\n\ndef main():\n    return helper.VALUE\n', encoding='utf-8')
    git = ['git', '-c', 'user.name=Ann', '-c', 'user.email=ann@example.com']
    for words in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'one']):
        subprocess.run([*git, *words], cwd=tmp_path, check=True, timeout=60)
    (tmp_path / 'helper.py').write_text('import app\nVALUE = 1\n', encoding='utf-8')
    return tmp_path


def _keys(value, at=''):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield f'{at}.{key}'
            yield from _keys(inner, f'{at}.{key}')
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner, at)


def _spelled(project, *request):
    answer = json.loads(_run_reveal_in(project, 'overview', '.', *request, '--format', 'json').stdout)
    return {key for key in _keys(answer) if 'entry_point' in key or 'entrypoint' in key and key.rsplit('.', 1)[1].startswith('entry')}


def test_the_map(project):
    assert _spelled(project) == {'.map.entrypoints', '.map.entrypoint_filter', '.map.rules.edge_rule_sections.entrypoints'}


def test_the_comparison(project):
    assert _spelled(project, '--against', 'HEAD') == {'.deltas.entrypoints', '.edge_rule_sections.entrypoints'}
