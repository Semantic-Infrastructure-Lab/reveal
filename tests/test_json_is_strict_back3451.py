"""Every JSON document reveal prints is JSON, whatever a file's front matter or data holds (BACK-3451).

YAML has values JSON has not: a date as a key, ``!!binary``, ``!!set``, and ``.nan`` and ``.inf``. The first three ended
``--format json`` with exit 3 and nothing printed, the last printed ``NaN``, which no strict parser reads (RFC 8259).
One function writes them all, ``utils/json_utils.safe_json_dumps``; the test goes through each command and each sink.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.utils.json_utils import safe_json_dumps

# value name -> (its YAML line, the key and value of the JSON object)
FRONT_MATTER = {
    'date-key': ('2024-01-01: first', '2024-01-01', 'first'),
    'time-key': ('2024-01-01T10:30:00: noon', '2024-01-01T10:30:00', 'noon'),
    'binary': ('tags: !!binary aGVsbG8=', 'tags', 'aGVsbG8='),
    'set': ('tags: !!set {d, b, a, e, c}', 'tags', ['a', 'b', 'c', 'd', 'e']),
    'nan': ('tags: .nan', 'tags', None),
    'infinity': ('tags: [.inf, -.inf, 1.5]', 'tags', [None, None, 1.5]),
    'other-keys': ('tags: {!!binary aGk=: 1, .nan: 2, .inf: 3, 7: 4}', 'tags', {'aGk=': 1, 'NaN': 2, 'Infinity': 3, '7': 4}),
    'nested': ('tags: {when: {2024-01-01: [.nan, !!binary aGVsbG8=]}}', 'tags', {'when': {'2024-01-01': [None, 'aGVsbG8=']}}),
}


def strict(text):
    """*text* as a parser that knows only RFC 8259 reads it."""
    def refuse(word):
        raise AssertionError(f'{word} is not JSON')
    return json.loads(text, parse_constant=refuse)


@pytest.fixture
def docs(tmp_path, monkeypatch):
    (tmp_path / 'docs').mkdir()
    for name, (line, _, _) in FRONT_MATTER.items():
        (tmp_path / 'docs' / f'{name}.md').write_text(f'---\n{line}\n---\n\n# {name}\n', encoding='utf-8')
    (tmp_path / 'docs' / 'plain.md').write_text('---\ntags: [a]\n1: 2024-01-01\n---\n\n# plain\n', encoding='utf-8')
    (tmp_path / 'n.json').write_text('{"a": NaN, "b": [Infinity, -Infinity, 1], "c": {"score": NaN}}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('name', sorted(FRONT_MATTER))
def test_the_outline_prints_the_front_matter(docs, name):
    _, key, value = FRONT_MATTER[name]
    result = _run_reveal_direct(f'docs/{name}.md', '--frontmatter', '--format', 'json')
    assert result.returncode == 0, result.stderr
    front_matter = strict(result.stdout)['structure']['frontmatter']
    assert front_matter['data'] == {key: value}
    assert front_matter['raw'] == FRONT_MATTER[name][0], 'the text of the file is beside the value'


@pytest.mark.parametrize('extra', [(), ('--where', 'tags')])
def test_markdown_prints_the_fields_of_every_file(docs, extra):
    result = _run_reveal_direct('markdown', 'docs', *extra, '--format', 'json')
    assert result.returncode == 0, result.stderr
    tags = {row['path']: row['tags'] for row in strict(result.stdout)['results'] if 'tags' in row}
    expected = {f'docs/{name}.md': value for name, (_, key, value) in FRONT_MATTER.items() if key == 'tags'}
    assert tags == {**expected, 'docs/plain.md': ['a']}


@pytest.mark.parametrize('target, expected', [
    ('n.json', {'a': None, 'b': [None, None, 1], 'c': {'score': None}}), ('n.json/a', None), ('n.json/c', {'score': None})])
def test_json_prints_a_value_that_is_no_number_as_null(docs, target, expected):
    result = _run_reveal_direct('json', target, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert strict(result.stdout)['value'] == expected


@pytest.mark.parametrize('argv', [('docs/nested.md', '--frontmatter'), ('markdown', 'docs'), ('json', 'n.json')])
def test_mcp_and_a_file_sink_write_the_document_stdout_gets(docs, argv):
    from reveal.mcp_server import reveal_run
    printed = strict(_run_reveal_direct(*argv, '--format', 'json').stdout)
    assert strict(reveal_run([*argv, '--format', 'json'])) == printed
    if argv[0] in ('markdown', 'json'):  # a path read writes no file sink
        assert _run_reveal_direct(*argv, '--output', 'json=out.json').returncode == 0
        assert strict((docs / 'out.json').read_text(encoding='utf-8')) == printed


# A project rule can put any value in a finding; no rule of reveal's own holds one JSON has no form for.
ODD_RULE = '''from datetime import date
from reveal.rules.base import BaseRule, Severity


class X913(BaseRule):
    code = 'X913'
    message = 'odd'
    severity = Severity.HIGH
    file_patterns = ['.py']

    def check(self, file_path, structure, content):
        return [self.create_detection(file_path, 1, context=CONTEXT)]


CONTEXT = '''


def _check(root, context, *argv):
    """The JSON document of ``reveal check`` on a project whose rule finds *context*, in its own process: a process reads
    the rules once."""
    rule = root / '.reveal' / 'rules' / 'custom' / 'X913.py'
    rule.parent.mkdir(parents=True)
    rule.write_text(f'{ODD_RULE}{context}\n', encoding='utf-8')
    (root / 'src').mkdir()
    (root / 'src' / 'odd.py').write_text('x = 1\n', encoding='utf-8')
    env = {**os.environ, 'REVEAL_TRUST_PROJECT_PLUGINS': '1', 'REVEAL_DISK_CACHE': '0', 'REVEAL_NO_UPDATE_CHECK': '1',
           'PYTHONPATH': str(Path(__file__).resolve().parent.parent)}
    result = subprocess.run([sys.executable, '-m', 'reveal', 'check', *argv, '--select', 'X913'], cwd=root, env=env,
                            capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert result.returncode == 1, result.stderr + result.stdout
    return strict((root / 'out.json').read_text(encoding='utf-8') if '--output' in argv else result.stdout)


@pytest.mark.parametrize('argv', [('src/odd.py', '--format', 'json'), ('src', '--format', 'json'),
                                  ('src', '--output', 'json=out.json')])
def test_check_writes_a_rules_values_as_every_other_answer(tmp_path, argv):
    """``check`` and the list documents have a writer of their own (``subcommand_json``): the same rule holds for it."""
    document = _check(tmp_path, "{'limit': float('nan'), 'names': {'b', 'a'}, 'since': date(2024, 1, 1)}", *argv)
    assert document['files'][0]['detections'][0]['context'] == {'limit': None, 'names': ['a', 'b'], 'since': '2024-01-01'}


def test_a_set_with_nothing_beside_it_is_a_list_too(tmp_path):
    """The encoder's fallback for an object it does not know is asked last: a set it got first came out as Python text."""
    document = _check(tmp_path, "{'names': {'b', 'a'}}", 'src/odd.py', '--format', 'json')
    assert document['files'][0]['detections'][0]['context'] == {'names': ['a', 'b']}


# --- controls ----------------------------------------------------------------------------------------------------

def test_values_json_has_are_written_as_before(docs):
    result = _run_reveal_direct('docs/plain.md', '--frontmatter', '--format', 'json')
    assert strict(result.stdout)['structure']['frontmatter']['data'] == {'tags': ['a'], '1': '2024-01-01'}
    plain = {'a': [1, 2.5, None, True], 1: 'one', None: {'x': (1, 2)}, 'text': 'NaN'}
    assert safe_json_dumps(plain) == json.dumps(plain, indent=2)


def test_the_answer_itself_is_not_changed():
    nan = float('nan')
    answer = {'score': nan, 'tags': {'b', 'a'}}
    assert strict(safe_json_dumps(answer)) == {'score': None, 'tags': ['a', 'b']}
    assert answer['score'] is nan and answer['tags'] == {'a', 'b'}


def test_an_object_in_a_finding_is_its_text(tmp_path):
    document = _check(tmp_path, "{'where': 1j}", 'src/odd.py', '--format', 'json')
    assert document['files'][0]['detections'][0]['context'] == {'where': '1j'}


def test_what_no_rule_covers_still_fails():
    """An object reveal does not know, and a value that holds itself, end as a failed output, not as a wrong answer."""
    with pytest.raises(TypeError, match='not JSON serializable'):
        safe_json_dumps({'x': object(), 'score': float('nan')})
    ring = [float('nan')]
    ring.append(ring)
    with pytest.raises(ValueError, match='Circular reference'):
        safe_json_dumps(ring)
