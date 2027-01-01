"""Every row of a file outline starts at ``line`` and, where it has an end, ends at ``line_end`` (BACK-3560, BACK-3554 point 50).

Code, Markdown and office rows said ``line``; a Dockerfile, ``.json``, ``.jsonl``, ``.yaml``, ``.toml``, ``.ini`` and ``.proto``
said ``line_start``, and ``.xml`` no line at all (BACK-3570), so ``jq '.structure[][]?.line'`` was null on those without an error. An element read is another answer:
the text it holds runs from ``line_start`` to ``line_end``.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import EXTENSIONS, sample_name, write_samples
from reveal import api

FILES = {
    'Dockerfile': 'FROM a AS b\nRUN one && \\\n  two\nCOPY . /c\n',
    't.json': '{\n  "a": 1,\n  "b": {\n    "c": 2\n  }\n}\n',
    't.jsonl': '{"type": "user"}\n\nnope\n',
    't.yaml': 'a: 1\nb:\n  c: 2\n',
    't.toml': 'top = 1\n\n[one]\na = 1\nb = 2\n\n[[two]]\nc = 3\n',
    't.ini': '[one]\na = 1\nb = 2\n\n[two]\nc = 3\n',
    't.proto': ('syntax = "proto3";\npackage p.q;\nservice S {\n  rpc Get (Req) returns (Req);\n}\nmessage Req {\n  string a = 1;\n}\n'
                'enum E {\n  Z = 0;\n}\n'),
    't.xml': '<r xmlns:p="urn:p">\n  <a>1</a>\n  <p:b k="v">\n    <c/>\n    <d>\n      <e/>\n    </d>\n  </p:b><f/>\n</r>\n',
    'nginx.conf': ('http {\n  map $http_upgrade $conn {\n    default upgrade;\n    "" close;\n  }\n  upstream app {\n    server a:1;\n  }\n'
                   '  server {\n    listen 80;\n    server_name a.com;\n    location / {\n      root /srv;\n    }\n  }\n}\n'),
}
# Each list of the outline: (name or content, line, line_end; None where the row gives no end).
ROWS = {
    'Dockerfile': {'from': [('a AS b', 1, None)], 'run': [('one && \\ two', 2, None)], 'copy': [('. /c', 4, None)]},
    't.json': {'keys': [('a', 2, None), ('b', 3, None)]},
    't.jsonl': {'summary': [('\N{BAR CHART} Summary: 1 records', 0, None)],
                'records': [('user #1', 1, 1), ('\N{WARNING SIGN}\N{VARIATION SELECTOR-16} Invalid JSON', 3, 3)]},
    't.yaml': {'keys': [('a', 1, None), ('b', 2, None)]},
    't.toml': {'keys': [('top', 1, None)], 'sections': [('one', 3, 5), ('two', 7, 8)]},
    't.ini': {'sections': [('one', 1, 3), ('two', 5, 6)]},
    't.proto': {'package': [('p.q', 2, 2)], 'services': [('S', 3, 5)], 'rpcs': [('Get', 4, 4)], 'messages': [('Req', 6, 8)],
                'enums': [('E', 9, 11)]},
    't.xml': {'children': [('a', 2, 2), ('b', 3, 8), ('f', 8, 8)], 'namespaces': [(None, None, None)]},
    'nginx.conf': {'servers': [('a.com', 9, 15)], 'locations': [('/', 12, 14)], 'upstreams': [('app', 6, 8)],
                   'maps': [('$http_upgrade → $conn', 2, 5)], 'comments': []},
}
OTHER_NAMES = {'line_start', 'start_line', 'end_line', 'line_number', 'lineno'}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8', newline='\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def answer(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def rows(structure):
    return {key: [(row.get('name', row.get('content')), row.get('line'), row.get('line_end')) for row in held]
            for key, held in structure.items() if isinstance(held, list)}


@pytest.mark.parametrize('name', FILES)
def test_a_row_starts_at_line(folder, name):
    assert rows(answer(name)['structure']) == ROWS[name]


@pytest.mark.parametrize('name', FILES)
def test_the_api_and_a_cut_say_line_too(folder, name):
    assert rows(api.analyze(name)['structure']) == ROWS[name]
    first = {key: held[:1] for key, held in ROWS[name].items()}
    cut = rows(answer(name, '--max-items', '1')['structure'])
    assert {key: held[:1] for key, held in cut.items()} == first


def test_a_file_at_a_ref_says_line_too(folder):
    git = ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com']
    for step in (['init', '-q'], ['add', '.'], ['commit', '-q', '-m', 'one']):
        subprocess.run([*git, *step], cwd=folder, check=True, timeout=60)
    assert {name: rows(answer('git', f'{name}@HEAD')['structure']) for name in ('t.toml', 't.proto')} == {
        name: ROWS[name] for name in ('t.toml', 't.proto')}


@pytest.mark.parametrize('name,spans', [
    ('t.toml', {'top': (1, 1), 'one': (3, 5), 'two': (7, 8)}), ('t.yaml', {'a': (1, 1), 'b': (2, 2)}),
    ('t.ini', {'one': (1, 3), 'two': (5, 6)}), ('t.xml', {'a': (2, 2), 'b': (3, 8), 'c': (4, 4), 'd': (5, 7), 'e': (6, 6), 'f': (8, 8)}),
    ('t.proto', {'p.q': (2, 2), 'S': (3, 5), 'Get': (4, 4), 'Req': (6, 8), 'E': (9, 11)})])
def test_the_typed_tree_reads_the_line_of_a_row(folder, name, spans):
    """``--typed`` reads ``line`` alone: every row of these files stood at line 0 there."""
    def nodes(tree):
        for node in tree:
            yield node
            yield from nodes(node.get('children', []))
    assert {node['name']: (node['line'], node['line_end']) for node in nodes(answer(name, '--typed')['tree'])} == spans


def test_an_xml_row_is_named_by_its_tag_at_both_levels(folder):
    """``--outline`` printed each as ``? (t.xml:?)`` (BACK-3570). A namespace is a count over the file, so it stands at no line and is no item there."""
    _, held, _ = answer('t.xml')['structure']['children']
    assert [(row['name'], row['tag'], row['line'], row['line_end']) for row in held['children']] == [('c', 'c', 4, 4), ('d', 'd', 5, 7)]
    shown = run('t.xml', '--outline').stdout.replace('\r\n', '\n').split('\n')
    assert [line for line in shown[1:] if line] == ['a (t.xml:2)', 'b (t.xml:3)', '  ├─ c (line 4)', '  └─ d (line 5)', 'f (t.xml:8)']


def listed(value):
    """Every record in a list of the outline *value*, at any depth."""
    if isinstance(value, dict):
        for held in value.values():
            yield from listed(held)
    elif isinstance(value, list):
        for held in value:
            if isinstance(held, dict):
                yield held
            yield from listed(held)


def test_no_row_of_any_extension_names_its_line_another_way(tmp_path, monkeypatch):
    """The rule, asked of every registered extension."""
    write_samples(tmp_path)
    monkeypatch.chdir(tmp_path)
    found = {ext: list(listed(answer(sample_name(ext))['structure'])) for ext in EXTENSIONS}
    assert {ext: sorted(OTHER_NAMES & set().union(*held)) for ext, held in found.items() if held and OTHER_NAMES & set().union(*held)} == {}
    assert sum(1 for held in found.values() if any('line' in row for row in held)) > 60


@pytest.mark.parametrize('name,element,first,last', [
    ('t.toml', 'one', 3, 5), ('t.json', 'b', 3, 5), ('t.yaml', 'a', 1, 1), ('t.ini', 'two', 5, 6), ('t.proto', 'Req', 6, 8),
    ('t.jsonl', '1', 1, 1)])
def test_an_element_read_keeps_line_start(folder, name, element, first, last):
    """Control: the text an element read holds runs from ``line_start`` to ``line_end``, as before."""
    document = answer(name, element)
    assert (document['line_start'], document['line_end'], 'line' in document) == (first, last, False)
