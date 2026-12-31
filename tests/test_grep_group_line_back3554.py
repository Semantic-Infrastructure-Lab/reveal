"""A ``--grep`` group in JSON says the ``line`` its definition starts on, so two of one name can be told apart (BACK-3554 point 38)."""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

FILES = {
    'a.py': ('class A:\n    def run(self):\n        needle\n\n\nclass B:\n    def run(self):\n        needle\n\n\nneedle\n',
             [('run', 2, [3]), ('run', 7, [8]), (None, None, [11])]),
    'b.md': ('needle\n\n# T\n\n## Fixed\n\nneedle\n\n## Fixed\n\nneedle\n', [(None, None, [1]), ('Fixed', 5, [7]), ('Fixed', 9, [11])]),
    'c.yaml': ('a:\n  b: needle\n', [(None, None, [2])]),
    'nginx.conf': ('server {\n    listen 80;\n    location / {\n        root /needle;\n    }\n    root /needle;\n}\n'
                   'server {\n    listen 81;\n    root /needle;\n}\n', [('unknown', 1, [6]), ('/', 3, [4]), ('unknown', 8, [10])]),
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, (text, _) in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8', newline='\n')


def grep(target):
    result = run(target, '--grep', 'needle', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def told(entry):
    return [(group['name'], group.get('line', 'no line'), group['lines']) for group in entry['groups']]


@pytest.mark.parametrize('name', FILES)
def test_a_group_says_where_its_definition_starts(folder, name):
    assert told(grep(name)) == FILES[name][1]


def test_a_directory_search_says_it_too(folder):
    assert {entry['path']: told(entry) for entry in grep('.')['files']} == {name: expected for name, (_, expected) in FILES.items()}


def test_a_line_reads_the_group_it_was_given_with(folder):
    """The key is the address of the definition: ``FILE:LINE`` is that one, not its namesake."""
    second = grep('a.py')['groups'][1]
    element = json.loads(run('a.py', f":{second['line']}", '--format', 'json').stdout)
    assert element['line_start'] <= second['lines'][0] <= element['line_end'] and element['line_start'] == second['line']
