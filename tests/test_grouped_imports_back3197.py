"""Every name of a grouped or comma-separated import is its own import (BACK-3197).

PHP `use App\\Models\\{User, Post};` made no edge and `use App\\Models\\User, App\\Models\\Post;` only the last
(PHP manual, "Using namespaces: Aliasing/Importing": both forms declare one import per name). Rust groups
(BACK-3109) and Scala lists (BACK-1237) were fixed one language at a time, so this asks every language with such a form.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

PHP_TARGETS = {
    'src/Models/User.php': '<?php\nnamespace App\\Models;\nclass User {}\n',
    'src/Models/Post.php': '<?php\nnamespace App\\Models;\nclass Post {}\n',
}
FORMS = {
    'php group': (PHP_TARGETS, 'src/A.php', 'use App\\Models\\{User, Post};'),
    'php group, aliased, with a comment': (PHP_TARGETS, 'src/A.php', 'use App\\Models\\{\n  User as U, // one\n  Post\n};'),
    'php group below a shared prefix': (PHP_TARGETS, 'src/A.php', 'use App\\{Models\\User, Models\\Post};'),
    'php comma list': (PHP_TARGETS, 'src/A.php', 'use App\\Models\\User, App\\Models\\Post as P;'),
    'scala list': ({'m/User.scala': 'package m\nclass User\n', 'm/Post.scala': 'package m\nclass Post\n'},
                   'a/A.scala', 'import m.{User, Post}'),
    'rust group': ({'Cargo.toml': '[package]\nname = "x"\n', 'src/main.rs': 'mod user;\nmod post;\nmod a;\nfn main() {}\n',
                    'src/user.rs': 'pub fn u() {}\n', 'src/post.rs': 'pub fn p() {}\n'},
                   'src/a.rs', 'use crate::{user::u, post::p};'),
    'python comma list': ({'user.py': 'x = 1\n', 'post.py': 'y = 1\n'}, 'a.py', 'import user, post'),
}
HEADS = {'.php': '<?php\nnamespace App;\n', '.scala': 'package a\n'}


def _project(root, files):
    (root / '.git').mkdir()
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding='utf-8')
    return root


def _ask(*args):
    result = _run_reveal_direct('imports', *map(str, args), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('form', FORMS)
def test_each_name_of_the_statement_reaches_its_file(tmp_path, form):
    files, importer, statement = FORMS[form]
    suffix = importer[importer.rindex('.'):]
    _project(tmp_path, {**files, importer: f'{HEADS.get(suffix, "")}{statement}\n'})
    edges = {(row['file'], row['fan_out']) for row in _ask(tmp_path, '--sort=-fan-in')['entries'] if row['fan_out']}
    assert next(n for f, n in edges if f.endswith(importer)) == 2
    for stem in ('user', 'post'):
        target = next(name for name in files if Path(name).name.lower().startswith(stem))
        rows = _ask(tmp_path / target, '--importers')['importers']
        assert Path(importer).name in {Path(row['file']).name for row in rows}, (stem, rows)


def test_php_rows_name_each_import_with_its_alias(tmp_path):
    source = ('<?php\nnamespace App;\nuse App\\Models\\{User as U, Post};\nuse function App\\{f, g as h};\n'
              'use App\\{function k, const C};\nuse \\App\\One, App\\Two as T;\n')
    _project(tmp_path, {'A.php': source})
    [rows] = _ask(tmp_path)['files'].values()
    assert [(row['line'], row['module'], row['alias']) for row in rows] == [
        (3, 'App\\Models\\User', 'U'), (3, 'App\\Models\\Post', None),
        (4, 'App\\f', None), (4, 'App\\g', 'h'), (5, 'App\\k', None), (5, 'App\\C', None),
        (6, '\\App\\One', None), (6, 'App\\Two', 'T')]


def test_a_trailing_comma_adds_no_empty_row(tmp_path):
    """PHP 7.2 allows it; the grammar reads an empty name after it and calls the file partly parsed (exit 3)."""
    _project(tmp_path, {'A.php': '<?php\nuse App\\{\n  One,\n  Two,\n};\n'})
    answer = json.loads(_run_reveal_direct('imports', str(tmp_path), '--format', 'json').stdout)
    assert [row['module'] for rows in answer['files'].values() for row in rows] == ['App\\One', 'App\\Two']


def test_a_single_php_use_keeps_its_row(tmp_path):
    _project(tmp_path, {**PHP_TARGETS, 'src/A.php': '<?php\nnamespace App;\nuse App\\Models\\User as U;\n'})
    rows = [row for rows in _ask(tmp_path)['files'].values() for row in rows]
    assert [(r['module'], r['alias'], r['resolved'].replace('\\', '/').endswith('src/Models/User.php')) for r in rows] == [
        ('App\\Models\\User', 'U', True)]


def test_one_php_group_is_no_duplicate_import(tmp_path):
    path = _project(tmp_path, {'A.php': '<?php\nuse App\\{A, B};\nuse App\\C;\n'}) / 'A.php'
    checked = _run_reveal_direct('check', str(path), '--select', 'I005', '--format', 'json')
    assert json.loads(checked.stdout)['files'][0]['detections'] == []
