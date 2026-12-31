"""A ``metrics --view hotspots`` row says why a file is ranked in numbers, under the names a ``metrics`` file row has for them;
``issues`` there was a list of sentences, where a file row's ``issues`` is an object (BACK-3554 point 36)."""

import json

import pytest

from conftest import _run_reveal_in

LONG = 'def long():\n' + '    x = 1\n' * 130
DEEP = ('\n\ndef deep(x):\n    if x:\n        for i in x:\n            while i:\n                if i:\n'
        '                    with i:\n                        return i\n')
BRANCHES = 'def branches(x):\n' + ''.join(f'    if x == {n}:\n        return {n}\n' for n in range(24))


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'bad.py').write_text(LONG + LONG.replace('long', 'long_too') + DEEP, encoding='utf-8')
    (tmp_path / 'branches.py').write_text(BRANCHES, encoding='utf-8')
    return tmp_path


def _metrics(root, *argv):
    result = _run_reveal_in(root, 'metrics', '.', *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_a_hotspot_row_counts_its_long_and_its_deep_functions(project):
    rows = {row['file']: row for row in _metrics(project, '--view', 'hotspots')['hotspots']}
    counts = {name: (row.get('long_functions_count'), row.get('deep_nesting_count')) for name, row in rows.items()}
    assert counts == {'bad.py': (2, 1), 'branches.py': (0, 0)}


def test_a_hotspot_row_has_no_sentences(project):
    for row in _metrics(project, '--view', 'hotspots')['hotspots']:
        assert set(row) == {'file', 'hotspot_score', 'quality_score', 'long_functions_count', 'deep_nesting_count',
                            'details', 'provenance'}


def test_the_text_still_says_each_reason(project):
    """The control: the sentences are the text's."""
    printed = _run_reveal_in(project, 'metrics', '.', '--view', 'hotspots').stdout
    reasons = [line.strip() for line in printed.splitlines() if line.startswith('   Issues: ')]
    assert len(reasons) == 2
    assert any(line.endswith('/100, 2 function(s) >100 lines, 1 function(s) depth >4') for line in reasons)
    assert any(line.endswith('Avg complexity: 25.0') for line in reasons)


def test_a_file_row_keeps_its_issues(project):
    """The control."""
    [row] = [row for row in _metrics(project)['files'] if row['file'] == 'bad.py']
    assert {kind: len(found) for kind, found in row['issues'].items()} == {'long_functions': 2, 'deep_nesting': 1}
