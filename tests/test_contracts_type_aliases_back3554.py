"""BACK-3554 point 34: ``contracts`` lists TypeScript, Kotlin and Swift type aliases under ``type_aliases``.

They stood in ``typed_dicts``, a list named after a Python class, while the text already said "Type Aliases".
"""

import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.registry import get_adapter_class

ALIASES = {
    'typescript': ('a.ts', 'type Al = { x: number }\n'),
    'kotlin': ('a.kt', 'typealias Al = Map<String, Int>\n'),
    'swift': ('a.swift', 'typealias Al = [String: Int]\n'),
}
TYPED_DICT = 'from typing import TypedDict\n\n\nclass Row(TypedDict):\n    x: int\n'


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _report(*argv):
    result = _run_reveal_direct('contracts', '.', *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('language', sorted(ALIASES))
def test_an_alias_is_listed_as_one_and_not_as_a_typed_dict(folder, language):
    name, source = ALIASES[language]
    (folder / name).write_text(source, encoding='utf-8')
    report = _report()
    assert report['typed_dicts'] == []
    assert [(row['name'], row['language']) for row in report['type_aliases']] == [('Al', language)]
    assert report['total_contracts'] == 1


def test_a_python_typed_dict_stays_where_it_was_beside_all_three(folder):
    (folder / 'r.py').write_text(TYPED_DICT, encoding='utf-8')
    for name, source in ALIASES.values():
        (folder / name).write_text(source, encoding='utf-8')
    report = _report()
    assert [(row['name'], row['language']) for row in report['typed_dicts']] == [('Row', 'python')]
    assert sorted(row['language'] for row in report['type_aliases']) == sorted(ALIASES)
    assert report['total_contracts'] == 4


def test_limit_cuts_the_aliases_under_their_own_name(folder):
    (folder / 'a.ts').write_text(''.join(f'type A{n} = {{ x: number }}\n' for n in range(3)), encoding='utf-8')
    report = _report('--limit', '1')
    assert [row['name'] for row in report['type_aliases']] == ['A0']
    cuts = [w for w in report['meta']['warnings'] if w['type'] == 'truncated']
    assert [(cut['field'], cut['shown'], cut['total']) for cut in cuts] == [('type_aliases', 1, 3)]


def test_abstract_only_leaves_them_out(folder):
    (folder / 'a.ts').write_text(ALIASES['typescript'][1] + 'interface I { m(): void }\n', encoding='utf-8')
    report = _report('--abstract-only')
    assert report['type_aliases'] == [] and [row['name'] for row in report['interfaces']] == ['I']


def test_the_schema_page_names_the_list():
    [answer] = get_adapter_class('contracts').get_schema()['output_types']
    assert {'typed_dicts', 'type_aliases'} <= set(answer['schema']['properties'])


def test_control_the_text_says_what_it_said(folder):
    (folder / 'r.py').write_text(TYPED_DICT, encoding='utf-8')
    (folder / 'a.ts').write_text(ALIASES['typescript'][1], encoding='utf-8')
    text = _run_reveal_direct('contracts', '.').stdout
    assert 'TypedDicts (1):\n  Row  (TypedDict)  r.py:4' in text and 'Type Aliases (1):\n  Al    a.ts:1' in text
