"""BACK-2149 S7: the hotspots noun is deleted at the cut (D5/BACK-2771).

Every hotspots spelling exits 2 naming its replacements (`reveal metrics <path> --view hotspots`
for files and the findings gate, `reveal ast <path> --where 'complexity>=10' --sort=-complexity
--limit 10` for functions). Both replacements are verified here.
"""
import json

import pytest

from conftest import _run_reveal_direct as run, said_row
from reveal.cli.invocation import RETIREMENTS

pytestmark = pytest.mark.component

BRANCHY = 'def branchy(x):\n' + ''.join(f'    if x == {n}:\n        return {n}\n' for n in range(24)) + '    return -1\n'
LONG = 'def long0():\n' + ''.join(f'    v{i} = {i}\n' for i in range(130)) + '    return v0\n'
MEDIUM = 'def medium(x):\n' + ''.join(f'    if x == {n}:\n        return {n}\n' for n in range(11)) + '    return -1\n'

ROWS = ('subcommand:hotspots', 'scheme:hotspots')


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'app.py').write_text(BRANCHY, encoding='utf-8')
    (root / 'pkg' / 'long.py').write_text(LONG + '\n\n' + MEDIUM, encoding='utf-8')
    (root / 'pkg' / 'clean.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return root


def _json(*argv):
    result = run(*argv, '--format', 'json', '--respect-gitignore=off')
    return result, json.loads(result.stdout)


def test_each_row_is_removed_and_names_a_replacement():
    for key in ROWS:
        entry = RETIREMENTS[key]
        assert entry.stage == 'error' and entry.removed, key
    for key in ('subcommand:hotspots', 'scheme:hotspots'):
        text = RETIREMENTS[key].text
        assert 'metrics' in text and 'hotspots' in text.split('use ', 1)[1], text
        assert "reveal ast <path> --where 'complexity>=10' --sort=-complexity --limit 10" in text, text
        assert 'has_test_hint' in text and 'unmeasured test-name heuristic' in text, text
        assert 'no replacement field' in text, text


@pytest.mark.expects_refusal  # a removed spelling: being refused is the subject
@pytest.mark.parametrize('argv, key', [
    (['hotspots', 'proj'], 'subcommand:hotspots'),
    (['hotspots://proj'], 'scheme:hotspots'),
    (['hotspots', 'proj', '--functions-only'], 'subcommand:hotspots'),
    (['hotspots://proj?files_only=true'], 'scheme:hotspots'),
    (['help://hotspots'], 'scheme:hotspots'),
    (['help://schemas/hotspots'], 'scheme:hotspots'),
])
def test_removed_hotspots_spellings_exit_2_with_replacement(project, argv, key):
    result = run(*argv)
    assert result.returncode == 2, result.stdout[:300]
    assert said_row(RETIREMENTS[key], result.stderr), result.stderr


def test_the_file_replacement_gives_the_ranking_and_gate(project):
    result, met = _json('metrics', 'proj', '--view', 'hotspots', '--fail-on', 'findings')
    assert result.returncode == 1, result.stderr
    assert met['summary']['has_findings'] is True
    assert met['hotspots'], met


def test_the_function_replacement_gives_the_ranking(project):
    result, ast = _json('ast', 'proj', '--where', 'complexity>=10', '--sort=-complexity', '--limit', '10')
    assert result.returncode == 0, result.stderr
    assert [(e['name'], e['complexity']) for e in ast['results']] == [('branchy', 25), ('medium', 12)]
