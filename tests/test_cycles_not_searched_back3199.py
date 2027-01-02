"""`imports --circular` never prints a clean answer for a language whose cycles it does not search (BACK-3199).

A Go import names a package directory and a Swift import names a module, so neither edge ends at a file that imports
something back: no cycle can be found. Two Go packages that import each other (`go build`: "import cycle not
allowed") answered "✅ No circular dependencies found!".
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.analyzers.imports.base import extractor_class
from reveal.capabilities import get_capability_for_extension

GREEN = '✅ No circular dependencies found'

CYCLES = {
    'go': {
        'go.mod': 'module ex.com/m\n\ngo 1.21\n',
        'a/a.go': 'package a\n\nimport "ex.com/m/b"\n\nvar Y = b.X\n',
        'b/b.go': 'package b\n\nimport "ex.com/m/a"\n\nvar X = a.Y\n',
    },
    'swift': {
        'Package.swift': 'let package = Package(name: "P", targets: [.target(name: "Core"), .target(name: "App")])\n',
        'Sources/Core/Two.swift': 'import App\npublic struct Two {}\n',
        'Sources/App/One.swift': 'import Core\npublic struct One {}\n',
    },
}
PYTHON_CLEAN = {'tool/main.py': 'import helper\n', 'tool/helper.py': 'x = 1\n'}
PYTHON_CYCLE = {'tool/main.py': 'import helper\n', 'tool/helper.py': 'import main\n'}


def _tree(root, files):
    (root / '.git').mkdir(parents=True)
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


@pytest.fixture
def ask(tmp_path):
    def run(files, *args):
        root = tmp_path / 'proj'
        if not root.exists():
            _tree(root, files)
        result = _run_reveal_direct('imports', str(root), *args)
        assert result.returncode == 0, result.stderr
        return result.stdout
    return run


@pytest.mark.parametrize('language', sorted(CYCLES))
def test_a_cycle_no_search_can_find_is_not_answered_as_clean(ask, language):
    text = ask(CYCLES[language], '--circular')
    assert GREEN not in text
    assert f'not searched in {language}' in text
    answer = json.loads(ask(CYCLES[language], '--circular', '--format', 'json'))
    assert answer['meta']['has_cycles'] is None  # not determined, never "no"
    assert any(f'not searched in {language}' in limit for limit in answer['meta']['known_limits'])


@pytest.mark.parametrize('language', sorted(CYCLES))
def test_the_summary_does_not_say_no_either(ask, language):
    text = ask(CYCLES[language])
    assert 'Cycles Found:  ✅ No' not in text
    assert 'Cycles Found:  Not searched' in text


def test_a_mixed_tree_keeps_its_verdict_for_the_languages_it_searches(ask):
    files = {**CYCLES['go'], **PYTHON_CLEAN}
    text = ask(files, '--circular')
    assert f'{GREEN} in python.' in text and 'not searched in go' in text
    assert 'Cycles Found:  ✅ No (not searched in go)' in ask(files)
    assert json.loads(ask(files, '--circular', '--format', 'json'))['meta']['has_cycles'] is False


def test_a_cycle_that_is_seen_is_still_reported_beside_go(ask):
    answer = json.loads(ask({**CYCLES['go'], **PYTHON_CYCLE}, '--circular', '--format', 'json'))
    assert (answer['count'], answer['meta']['has_cycles']) == (1, True)


def test_a_searched_language_keeps_the_plain_clean_answer(ask):
    text = ask(PYTHON_CLEAN, '--circular')
    assert f'{GREEN}!' in text and 'not searched' not in text
    assert 'known_limits' not in json.loads(ask(PYTHON_CLEAN, '--circular', '--format', 'json'))['meta']


def test_every_language_whose_imports_name_a_directory_is_declared():
    """The next extractor of Go's kind is caught here, not by a user."""
    from reveal.analyzers.imports.base import get_all_extensions
    named = {get_capability_for_extension(ext).language for ext in get_all_extensions()
             if extractor_class(ext).package_is_directory or getattr(getattr(extractor_class(ext), 'spec', None),
                                                                     'same_module_undetectable', False)}
    unsearched = {get_capability_for_extension(ext).language for ext in get_all_extensions()
                  if not getattr(extractor_class(ext), 'searches_cycles', True)}
    assert named == unsearched == set(CYCLES)


@pytest.mark.parametrize('view', ('--entrypoints', '--sort=-fan-in'))
def test_the_dynamic_loading_note_names_only_what_is_not_read(ask, view):
    """A literal require() is an edge (fan-in 1 below), so the note may not list require() as unread."""
    files = {'package.json': '{}', 'm.js': 'const a = require("./a");\n', 'a.js': 'module.exports = 1;\n'}
    text = ask(files, view)
    assert 'require(variable)' in text and 'require()' not in text
    answer = json.loads(ask(files, '--sort=-fan-in', '--format', 'json'))
    assert {Path(row['file']).name: row['fan_in'] for row in answer['entries']} == {'a.js': 1, 'm.js': 0}
