"""Layer rules read the three path keys of a layer with one rule (BACK-3233).

``deny_imports: ['db/**']``, ``['./db']`` and ``[store]`` for ``store.py`` matched no file, so ``imports --violations`` and
I003 answered "No violations found" on a tree that breaks the rule. ``allow_imports: ['db/**']`` erred the other way, and
``paths: [api]`` also covered ``apiary/``. A form that is no prefix (``db/*``) is refused, as it was for ``paths``.
"""
import json

import pytest

from conftest import _run_reveal_direct

_SOURCES = {
    'pyproject.toml': '[project]\nname = "x"\n',
    'db/__init__.py': '', 'db/session.py': 'x = 1\n',
    'dbutils/__init__.py': '', 'dbutils/u.py': 'x = 1\n',
    'store.py': 'y = 1\n',
    'models/__init__.py': '', 'models/base.py': 'z = 1\n',
    'models/user.py': 'import db.session\nimport dbutils.u\nimport store\nimport models.base\n',
}
_SIBLING = {'modelsx/__init__.py': '', 'modelsx/m.py': 'import db.session\n'}
_DB, _DBUTILS, _STORE, _OWN = 'db/session.py', 'dbutils/u.py', 'store.py', 'models/base.py'


def _tree(tmp_path, paths, sources=_SOURCES, **lists):
    for name, text in sources.items():
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True)
        target.write_text(text, encoding='utf-8')
    layer = {'name': 'dom', 'paths': paths, **lists}
    config = f'root: true\narchitecture: {json.dumps({"layers": [layer]})}\n'
    (tmp_path / '.reveal.yaml').write_text(config, encoding='utf-8')
    return tmp_path


def _view(root):
    """The (importer, target) pairs ``imports --violations`` reports."""
    run = _run_reveal_direct('imports', root.as_posix(), '--violations', '--format', 'json')
    assert run.returncode == 0, run.stdout + run.stderr
    return {(row['from_file'], row['to_file']) for row in json.loads(run.stdout)['violations']}


def _rule_lines(root, name):
    """The lines I003 reports in one file."""
    run = _run_reveal_direct('check', (root / name).as_posix(), '--select', 'I003', '--format', 'json')
    return {found['line'] for file in json.loads(run.stdout)['files'] for found in file['detections']}


# What each written form covers, by hand from the tree above; models/user.py imports them on lines 1 to 4.
_FORMS = {
    'db': {_DB}, 'db/': {_DB}, 'store.py': {_STORE},  # these matched before: the controls
    'db/**': {_DB}, './db': {_DB}, './db/**': {_DB}, 'models/../db': {_DB}, 'db\\**': {_DB},
    'db/session': {_DB}, 'store': {_STORE}, './store': {_STORE},
}
_LINES = {_DB: 1, _DBUTILS: 2, _STORE: 3, _OWN: 4}


@pytest.mark.parametrize('form', _FORMS)
def test_deny_imports_reads_every_prefix_form(tmp_path, form):
    root = _tree(tmp_path, ['models'], deny_imports=[form])
    assert _view(root) == {('models/user.py', target) for target in _FORMS[form]}
    assert _rule_lines(root, 'models/user.py') == {_LINES[target] for target in _FORMS[form]}


@pytest.mark.parametrize('form', _FORMS)
def test_allow_imports_reads_every_prefix_form(tmp_path, form):
    root = _tree(tmp_path, ['models'], allow_imports=[form])
    refused = {_DB, _DBUTILS, _STORE} - _FORMS[form]
    assert _view(root) == {('models/user.py', target) for target in refused}
    assert _rule_lines(root, 'models/user.py') == {_LINES[target] for target in refused}


@pytest.mark.parametrize('form', ['models', 'models/', 'models/**', './models', 'models/user', 'models/user.py'])
def test_paths_reads_every_prefix_form_and_ends_at_a_folder(tmp_path, form):
    """``modelsx/m.py`` imports db too: a folder whose name only begins like the prefix is not in the layer."""
    root = _tree(tmp_path, [form], {**_SOURCES, **_SIBLING}, deny_imports=['db'])
    assert _view(root) == {('models/user.py', _DB)}
    assert _rule_lines(root, 'models/user.py') == {1}
    assert _rule_lines(root, 'modelsx/m.py') == set()


@pytest.mark.parametrize('form', ['**', '.', './'])
def test_the_whole_tree_is_a_prefix(tmp_path, form):
    root = _tree(tmp_path, [form], {**_SOURCES, **_SIBLING}, deny_imports=['db'])
    assert _view(root) == {('models/user.py', _DB), ('modelsx/m.py', _DB)}


@pytest.mark.parametrize('key', ['paths', 'allow_imports', 'deny_imports'])
@pytest.mark.parametrize('form', ['db/*', '**/db', 'd?', 'db**', '/db', ''])
def test_a_form_that_is_no_prefix_is_refused_in_every_key(tmp_path, key, form):
    layer = {'paths': ['models'], 'deny_imports': ['db'], key: [form]}
    root = _tree(tmp_path, **layer)
    for argv in (('imports', root.as_posix(), '--violations'), ('check', root.as_posix(), '--select', 'I003')):
        run = _run_reveal_direct(*argv)
        assert run.returncode == 2, (argv, run.stdout, run.stderr)
        said = run.stdout + run.stderr
        assert '.reveal.yaml' in said and f'architecture.layers[0].{key}' in said


def test_a_bracketed_folder_is_a_literal_prefix_of_an_import(tmp_path):
    """Next.js names folders ``[id]``: the two import lists read the name as it is written."""
    (tmp_path / 'app' / '[id]').mkdir(parents=True)
    (tmp_path / 'lib').mkdir()
    (tmp_path / 'package.json').write_text('{"name": "x"}', encoding='utf-8')
    (tmp_path / 'app' / '[id]' / 'page.ts').write_text('export const p = 1;\n', encoding='utf-8')
    (tmp_path / 'lib' / 'a.ts').write_text("import { p } from '../app/[id]/page';\nconsole.log(p);\n", encoding='utf-8')
    (tmp_path / '.reveal.yaml').write_text(
        "root: true\narchitecture:\n  layers:\n    - {name: lib, paths: [lib], deny_imports: ['app/[id]/**']}\n", encoding='utf-8')
    assert _view(tmp_path) == {('lib/a.ts', 'app/[id]/page.ts')}
