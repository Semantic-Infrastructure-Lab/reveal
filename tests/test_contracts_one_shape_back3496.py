"""``contracts`` lists its contracts under the same keys whatever languages the folder holds, and each row names its own
(BACK-3496). One ``.ts`` file beside Python moved every list under ``by_language``."""
import json
from pathlib import PurePath

import pytest

from reveal.rendering.adapters.contracts import _LANGUAGE_LABELS
from tests.conftest import _run_reveal_direct as run

LISTS = ('abstract_classes', 'interfaces', 'typed_dicts', 'type_aliases', 'dataclasses', 'implementers', 'models', 'path_heuristic')
SAMPLES = {
    'python': ('a.py', 'from abc import ABC, abstractmethod\nfrom typing import Protocol\nclass A(ABC):\n    @abstractmethod\n'
                       '    def m(self): ...\nclass B(A):\n    def m(self): ...\nclass P(Protocol):\n    def m(self): ...\n'),
    'typescript': ('b.ts', 'interface I { m(): void }\ntype Al = { x: number }\nclass C implements I { m() {} }\n'),
    'javascript': ('c.js', 'class X extends Y {}\n'),
    'java': ('d.java', 'interface I { void f(); }\nclass C implements I { public void f() {} }\n'),
    'kotlin': ('e.kt', 'interface J\nclass K : J\n'),
    'csharp': ('f.cs', 'interface I { void F(); }\nclass C : I { public void F() {} }\n'),
    'php': ('g.php', '<?php\ninterface I { function f(); }\nclass C implements I { function f() {} }\n'),
    'swift': ('h.swift', 'protocol P { func f() }\nclass C: P { func f() {} }\n'),
    'ruby': ('i.rb', 'module M\n  def m; end\nend\nclass C\n  include M\nend\n'),
    'go': ('j.go', 'package m\ntype S interface{ M() }\ntype T struct{}\nfunc (T) M() {}\n'),
    'rust': ('k.rs', 'trait Tr { fn m(&self); }\nstruct S;\nimpl Tr for S { fn m(&self) {} }\n'),
    'cpp': ('l.hpp', 'class I { public: virtual void m() = 0; };\nclass C : public I { public: void m() override {} };\n'),
}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def write(name, *languages):
        root = tmp_path / name
        root.mkdir()
        for language in languages:
            file, text = SAMPLES[language]
            (root / file).write_text(text, encoding='utf-8')
        return name
    return write


def report(*argv):
    answer = run('contracts', *argv, '--format', 'json')
    assert answer.returncode == 0, answer.stderr
    return json.loads(answer.stdout)


def rows_of(document, language):
    """The rows of *language* in each list, without the folder their file is in."""
    return {kind: [{**row, 'file': PurePath(row['file']).name, 'implementations': len(row.get('implementations', []))}
                   for row in document[kind] if row['language'] == language] for kind in LISTS}


def test_every_language_contracts_reads_has_a_sample():
    assert set(SAMPLES) == set(_LANGUAGE_LABELS)


@pytest.mark.parametrize('language', sorted(SAMPLES))
def test_a_second_language_changes_no_key_and_no_row(folder, language):
    other = 'go' if language == 'python' else 'python'
    alone, both = report(folder('alone', language)), report(folder('both', language, other))
    assert set(alone) == set(both)
    assert set(LISTS) <= set(alone) and not {'language', 'by_language'} & set(alone)
    assert alone['languages'] == [language] and sorted(both['languages']) == sorted([language, other])
    assert rows_of(both, language) == rows_of(alone, language)
    assert any(rows_of(alone, language).values())


def test_every_row_names_the_language_of_its_file(folder):
    languages = [name for name in SAMPLES if name != 'javascript']  # beside TypeScript it counts as TypeScript
    document = report(folder('all', *languages))
    file_language = {SAMPLES[name][0]: name for name in languages}
    rows = [row for kind in LISTS for row in document[kind]]
    assert {row['language'] for row in rows} == set(languages) == set(document['languages'])
    assert all(row['language'] == file_language[PurePath(row['file']).name] for row in rows)
    assert document['total_contracts'] == sum(len(document[kind]) for kind in LISTS if kind != 'implementers')


def test_a_folder_with_no_contract_language_has_the_same_keys(folder, tmp_path):
    name = folder('none')
    (tmp_path / name / 'a.lua').write_text('local x = 1\n', encoding='utf-8')
    document = report(name)
    assert set(document) == set(report(folder('one', 'python')))
    assert document['languages'] == [] and not any(document[kind] for kind in LISTS)


def test_limit_keeps_the_first_rows_of_each_list_and_says_so_once_per_list(folder):
    name = folder('two', 'python', 'go')
    whole, cut = report(name), report(name, '--limit', '1')
    assert len(whole['interfaces']) == 2
    assert all(cut[kind] == whole[kind][:1] for kind in LISTS)
    assert [(w['field'], w['shown'], w['total']) for w in cut['meta']['warnings']] == [('interfaces', 1, 2)]
    assert cut['total_contracts'] == whole['total_contracts']


def many(tmp_path):
    (tmp_path / 'big').mkdir()
    (tmp_path / 'big' / 'a.go').write_text(
        'package m\n' + ''.join(f'type I{n} interface {{ M{n}() }}\n' for n in range(30)), encoding='utf-8')
    (tmp_path / 'big' / 'a.py').write_text(
        'from typing import Protocol\n' + ''.join(f'class P{n}(Protocol): ...\n' for n in range(28)), encoding='utf-8')


@pytest.mark.parametrize('options, shown', [((), 25), (('--max-items', '2'), 2), (('--limit', '0'), 30)])
def test_the_text_view_cuts_each_kind_in_each_language(tmp_path, monkeypatch, options, shown):
    monkeypatch.chdir(tmp_path)
    many(tmp_path)
    text = run('contracts', 'big', *options).stdout
    assert 'Protocols (28):' in text and 'Interfaces (30):' in text
    assert text.index('── Python ──') < text.index('── Go ──')
    assert text.count('big/a.py:') == min(shown, 28) and text.count('big/a.go:') == min(shown, 30)
    cuts = [line for line in text.splitlines() if 'showing' in line]
    assert len(cuts) == (0 if shown == 30 else 2)


def test_a_cut_in_the_text_view_names_no_key_the_json_lacks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    many(tmp_path)
    assert 'by_language' not in run('contracts', 'big').stdout


def test_a_heading_says_its_count_is_at_least_when_limit_cut_the_kind_over_all_languages(tmp_path, monkeypatch):
    """``--limit 40`` keeps 40 of the 58 interfaces of both languages: all 28 of one and 12 of the other's 30, whose own number is not known."""
    monkeypatch.chdir(tmp_path)
    many(tmp_path)
    headings = [line.strip() for line in run('contracts', 'big', '--limit', '40').stdout.splitlines() if line.strip().startswith(('Protocols', 'Interfaces'))]
    assert headings == ['Protocols (28+):', 'Interfaces (12+):']
    whole = [line.strip() for line in run('contracts', 'big', '--limit', '58').stdout.splitlines() if line.strip().startswith(('Protocols', 'Interfaces'))]
    assert whole == ['Protocols (28):', 'Interfaces (30):']
