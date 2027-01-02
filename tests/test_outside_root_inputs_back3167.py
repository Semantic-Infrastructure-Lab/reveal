"""The import graph caches see what a build read outside its scan root (BACK-3167).

A tsconfig that `extends` reaches above the root, and a file an import names outside it, were in no cache key: after an
edit there, `imports` and `check` kept answering from the old graph, on disk and in a long-lived host, with no warning.
Each case states its answer before and after the edit; the cache-off answer is the control, and the number of builds
proves that an unchanged tree is still answered from the cache.
"""
import os
import shutil
import time

import pytest

from reveal import api
from reveal.analyzers.imports import build_cache, service
from reveal.rules.imports import I002

_BASE = '{"compilerOptions": {"baseUrl": ".", "paths": {"@app/*": ["front/src/%s/*"]}}}'
_TS = {
    'front/package.json': '{"name": "app"}',
    'front/src/x/v.ts': "import '../main';\nexport const v = 1;\n", 'front/src/y/v.ts': 'export const v = 2;\n',
    'front/src/main.ts': "import { v } from '@app/v';\nconsole.log(v);\n",
}
_EXTENDS = '{"extends": "../tsconfig.base.json"}'
_REFERENCES = '{"files": [], "references": [{"path": "../tsconfig.base.json"}]}'


def _one(name, text, target, body):
    """A root with one importer whose import names *target*, outside it."""
    return {f'front/{name}': text}, {target: body}


_SCRIPTS = {
    'typescript': _one('m.ts', "import { l } from '../lib/l';\nconsole.log(l);\n", 'lib/l.ts', 'export const l = 1;\n'),
    'python': _one('m.py', 'from ..o import x\n', 'o.py', 'x = 1\n'),
    'c': _one('m.c', '#include "../lib/l.h"\n', 'lib/l.h', '#define L 1\n'),
    'php': _one('m.php', '<?php\nrequire __DIR__ . "/../lib/l.php";\n', 'lib/l.php', '<?php\n$l = 1;\n'),
    'ruby': _one('m.rb', "require_relative '../lib/l'\n", 'lib/l.rb', 'L = 1\n'),
}
# name -> (files before, files after (None deletes one), importing file, its answer before, its answer after)
_CASES = {
    'the extended config is edited': (
        {**_TS, 'tsconfig.base.json': _BASE % 'x', 'front/tsconfig.json': _EXTENDS}, {'tsconfig.base.json': _BASE % 'y'},
        'src/main.ts', 'src/x/v.ts', 'src/y/v.ts'),
    'the extended config appears': (
        {**_TS, 'front/tsconfig.json': _EXTENDS}, {'tsconfig.base.json': _BASE % 'y'}, 'src/main.ts', None, 'src/y/v.ts'),
    'the referenced config is edited': (
        {**_TS, 'tsconfig.base.json': _BASE % 'x', 'front/tsconfig.json': _REFERENCES}, {'tsconfig.base.json': _BASE % 'y'},
        'src/main.ts', 'src/x/v.ts', 'src/y/v.ts'),
    'the aliased file outside appears': (
        {**_TS, 'tsconfig.base.json': _BASE.replace('front/src/%s', 'shared'), 'front/tsconfig.json': _EXTENDS},
        {'shared/v.ts': 'export const v = 3;\n'}, 'src/main.ts', None, '../shared/v.ts'),
}
for _language, (_importer, _target) in _SCRIPTS.items():
    (_file,), (_outside,) = _importer, _target
    _keep = {f'{os.path.dirname(_outside) or "."}/keep.txt': 'x\n'}
    _name = _file[len('front/'):]
    _CASES[f'{_language}: the file outside is deleted'] = (
        {**_importer, **_target, **_keep}, {_outside: None}, _name, f'../{_outside}', None)
    _CASES[f'{_language}: the file outside appears'] = (
        {**_importer, **_keep}, _target, _name, None, f'../{_outside}')


def _apply(root, files):
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
    time.sleep(0.05)  # a file written as a request starts is never cached for it


@pytest.fixture
def builds(monkeypatch):
    """One entry per graph build."""
    seen = []
    real = service._extract_and_resolve
    monkeypatch.setattr(service, '_extract_and_resolve', lambda *args, **kw: seen.append(1) or real(*args, **kw))
    return seen


def _resolved(root, name):
    answer = api.query('imports', (root / 'front').as_posix(), scope='path')
    (row,) = answer['files'][name]
    return row['resolved']


@pytest.fixture(params=['disk', 'memo', 'off'])
def ask(request, monkeypatch):
    """How the answer is kept: by the disk layer alone (a new process), by a long-lived host alone, or not at all."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', '1' if request.param == 'disk' else '0')

    def resolved(root, name):
        if request.param != 'memo':
            build_cache._GRAPH_MEMO.clear()
        return _resolved(root, name)
    resolved.keeps = request.param != 'off'
    return resolved


@pytest.mark.disk_cache
@pytest.mark.parametrize('case', _CASES)
def test_an_edit_outside_the_root_is_answered_and_an_unchanged_tree_is_not_rebuilt(tmp_path, ask, builds, case):
    before, edit, importer, old, new = _CASES[case]
    _apply(tmp_path, before)
    assert ask(tmp_path, importer) == old    # cold
    assert ask(tmp_path, importer) == old    # warm
    assert len(builds) == (1 if ask.keeps else 2)
    _apply(tmp_path, edit)
    assert ask(tmp_path, importer) == new    # after the edit
    assert ask(tmp_path, importer) == new
    assert len(builds) == (2 if ask.keeps else 4)


# A project root above the scan root: what it holds decides whether an import that resolves to nothing is the project's.
_PROJECTS = {
    'python': ({'pyproject.toml': '[project]\nname = "u"\n', 'front/m.py': 'import helper\n'}, {'helper.py': 'x = 1\n'}, 'm.py'),
    'ruby': ({'Gemfile.lock': 'GEM\n  specs:\n', 'front/m.rb': "require 'helper'\n", 'lib/keep.txt': 'x\n'},
             {'lib/helper.rb': 'X = 1\n'}, 'm.rb'),
}


@pytest.mark.disk_cache
@pytest.mark.parametrize('language', _PROJECTS)
def test_the_project_above_the_root_decides_what_is_its_own(tmp_path, monkeypatch, builds, language):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '1')
    before, edit, importer = _PROJECTS[language]

    def kind():
        front = (tmp_path / 'front').as_posix()
        (row,) = api.query('imports', front, root=front)['files'][importer]
        return row['classification']
    _apply(tmp_path, before)
    assert kind() == kind() == 'unresolved'
    assert len(builds) == 1
    _apply(tmp_path, edit)
    assert kind() == 'intra_project'


@pytest.mark.disk_cache
@pytest.mark.parametrize('disk', ['1', '0'])
def test_the_cycle_rule_follows_the_shared_config(tmp_path, monkeypatch, disk):
    """I002 keeps its own graph per root between host requests: with the alias on x/v.ts there is a cycle, on y/v.ts none."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', disk)
    before, edit, *_ = _CASES['the extended config is edited']
    _apply(tmp_path, before)

    def found():
        answer = api.check((tmp_path / 'front' / 'src' / 'main.ts').as_posix(), select=['I002'])
        return [finding.rule_code for finding in answer]
    assert found() == found() == ['I002']
    graphs = dict(I002._graph_cache)
    assert found() == ['I002'] and dict(I002._graph_cache) == graphs and graphs  # kept while nothing changed
    _apply(tmp_path, edit)
    assert found() == []


@pytest.mark.disk_cache
def test_a_file_beside_the_root_that_nothing_reads_rebuilds_nothing(tmp_path, monkeypatch, builds):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '1')
    before, *_ = _CASES['the extended config is edited']
    _apply(tmp_path, before)
    assert _resolved(tmp_path, 'src/main.ts') == 'src/x/v.ts'
    _apply(tmp_path, {'other/tsconfig.json': '{}', 'notes.txt': 'x\n'})
    shutil.rmtree(tmp_path / 'other')
    assert _resolved(tmp_path, 'src/main.ts') == 'src/x/v.ts'
    assert len(builds) == 1
