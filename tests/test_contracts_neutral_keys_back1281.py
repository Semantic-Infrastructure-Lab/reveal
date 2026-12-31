"""contracts reports every language under one role vocabulary, with no underscore keys (BACK-1281, BACK-2991)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli

KEYS = {'abstract_classes', 'interfaces', 'typed_dicts', 'type_aliases', 'dataclasses', 'implementers', 'models', 'path_heuristic'}
OLD = {'abcs', 'protocols', 'typeddicts', 'basemodels'}

SOURCES = {
    'python': ('a.py', 'from abc import ABC, abstractmethod\nclass A(ABC):\n    @abstractmethod\n    def m(self): ...\nclass B(A):\n    def m(self): ...\n'),
    'typescript': ('a.ts', 'interface I { m(): void }\nclass C implements I { m() {} }\n'),
    'ruby': ('a.rb', 'module M\n  def m; end\nend\nclass C\n  include M\nend\n'),
    'go': ('a.go', 'package main\ntype S interface{ M() }\ntype T struct{}\nfunc (T) M() {}\n'),
    'rust': ('a.rs', 'trait Tr { fn m(&self); }\nstruct S;\nimpl Tr for S { fn m(&self) {} }\n'),
    'cpp': ('a.hpp', 'class I { public: virtual void m() = 0; };\nclass C : public I { public: void m() override {} };\n'),
}


def _contracts(tmp_path):
    out = subprocess.run([sys.executable, '-m', 'reveal', 'contracts', '.', '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=tmp_path, timeout=120)
    return json.loads(out.stdout)


def _underscore_keys(node, found=None):
    found = [] if found is None else found
    if isinstance(node, dict):
        found += [k for k in node if k.startswith('_')]
        for v in node.values():
            _underscore_keys(v, found)
    elif isinstance(node, list):
        for v in node:
            _underscore_keys(v, found)
    return found


@pytest.mark.parametrize('language', sorted(SOURCES))
def test_each_language_uses_the_neutral_keys_and_no_underscore_key(tmp_path, language):
    name, text = SOURCES[language]
    (tmp_path / name).write_text(text, encoding='utf-8')
    doc = _contracts(tmp_path)
    assert KEYS <= set(doc) and not (OLD & set(doc))
    assert doc['languages'] == [language]
    assert _underscore_keys(doc) == []
    assert doc['interfaces'] or doc['abstract_classes'], doc


def test_non_python_implementers_are_not_called_dataclasses(tmp_path):
    (tmp_path / 'a.go').write_text(SOURCES['go'][1], encoding='utf-8')
    doc = _contracts(tmp_path)
    assert [r['name'] for r in doc['implementers']] == ['T'] and doc['dataclasses'] == []


def test_polyglot_lists_the_same_keys_at_the_top(tmp_path):
    for language in ('go', 'python'):
        name, text = SOURCES[language]
        (tmp_path / name).write_text(text, encoding='utf-8')
    doc = _contracts(tmp_path)
    assert KEYS <= set(doc) and 'by_language' not in doc
    assert {row['language'] for row in doc['interfaces'] + doc['abstract_classes']} == {'go', 'python'}
    assert _underscore_keys(doc) == []
