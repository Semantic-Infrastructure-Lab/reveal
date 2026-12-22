"""BACK-3098: scanning a package directory keeps the package's own absolute imports.

Module paths resolve from the project root; the files read and the edges counted stay
those under the scanned path.
"""
import subprocess
from pathlib import Path

import pytest

from reveal import api

FILES = {
    'pkg/__init__.py': '',
    'pkg/bin/__init__.py': '',
    'pkg/bin/base.py': 'x = 1\n',
    'pkg/bin/a.py': 'from pkg.bin.base import x\n',
    'pkg/bin/b.py': 'from pkg.bin import base\n',
    'pkg/bin/c.py': 'from .base import x\n',
    'outside.py': 'from pkg.bin.base import x\n',
}


def _write(root: Path, files) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def _base_importers(target: Path) -> int:
    result = api.query("overview", str(target))
    assert result['map_status'] == 'complete'
    rows = {row['file']: row['fan_in'] for row in result['map']['fan_in']['rows']}
    return next((count for name, count in rows.items() if name.endswith('base.py')), 0)


@pytest.mark.parametrize('marker', ['pyproject.toml', None])
@pytest.mark.parametrize('scanned', ['pkg', 'pkg/bin'])
def test_absolute_imports_inside_the_scanned_package_are_counted(tmp_path, marker, scanned):
    _write(tmp_path, FILES)
    if marker:
        _write(tmp_path, {marker: '[project]\nname = "pkg"\n'})
    else:
        subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)

    # a, b and c import base; outside.py is not under the scanned path.
    assert _base_importers(tmp_path / scanned) == 3


def test_pack_ranks_with_the_same_edges(tmp_path):
    from reveal.adapters.pack import _build_pack_import_graph

    _write(tmp_path, {**FILES, 'pyproject.toml': '[project]\nname = "pkg"\n'})
    graph, _scanned = _build_pack_import_graph(tmp_path / 'pkg')

    base = (tmp_path / 'pkg' / 'bin' / 'base.py').resolve()
    assert {p.name for p in graph.reverse_deps[base]} == {'a.py', 'b.py', 'c.py'}


@pytest.mark.parametrize('marker', ['pyproject.toml', None])
def test_comparison_resolves_both_sides_alike(tmp_path, marker):
    pytest.importorskip('pygit2')
    _write(tmp_path, FILES)
    if marker:
        _write(tmp_path, {marker: '[project]\nname = "pkg"\n'})
    git = ['git', '-C', str(tmp_path), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid']
    for args in (['init', '-q'], ['add', '-A'], ['commit', '-qm', 'base']):
        subprocess.run(git + args, check=True)
    # An unrelated edit, so the comparison reads both trees.
    _write(tmp_path, {'pkg/bin/base.py': 'x = 2\n'})

    result = api.query("overview", str(tmp_path / "pkg"), against="HEAD")

    assert result['analysis']['complete']
    deltas = result['deltas']
    assert not deltas['fan_in'] and not deltas['fan_out'] and not deltas['entry_points']['added'], deltas


def test_imports_scope_path_gives_the_numbers_overview_points_to(tmp_path):
    """overview's drill-down is `imports DIR --scope path`, so both must count the same edges."""
    _write(tmp_path, {**FILES, 'pyproject.toml': '[project]\nname = "pkg"\n'})

    result = api.query('imports', str(tmp_path / 'pkg'), sort='-fan-in', scope='path')

    rows = {row['file']: row['fan_in'] for row in result['entries']}
    assert rows['bin/base.py'] == 3


def test_a_gem_subdirectory_keeps_requires_through_the_gemspec_above_it(tmp_path):
    _write(tmp_path, {
        'gems/one/one.gemspec': '',
        'gems/one/lib/one/base.rb': 'module Base; end\n',
        'gems/one/lib/one/a.rb': "require 'one/base'\n",
        'Gemfile': '',
    })
    result = api.query('imports', str(tmp_path / 'gems/one/lib'), sort='-fan-in', scope='path')

    assert {row['file']: row['fan_in'] for row in result['entries']}['one/base.rb'] == 1


def _scoped_fan_in(target: Path) -> dict:
    result = api.query('imports', str(target), sort='-fan-in', scope='path')
    return {row['file']: row['fan_in'] for row in result['entries']}


def test_dart_package_imports_resolve_through_the_pubspec_above(tmp_path):
    _write(tmp_path, {
        'pubspec.yaml': 'name: app\n',
        'lib/ui/a.dart': "import 'package:app/ui/b.dart';\n",
        'lib/ui/b.dart': 'class B {}\n',
    })
    for scanned, name in (('lib', 'ui/b.dart'), ('lib/ui', 'b.dart')):
        assert _scoped_fan_in(tmp_path / scanned)[name] == 1


def test_php_constants_defined_above_the_folder_are_known(tmp_path):
    _write(tmp_path, {
        'composer.json': '{}\n',
        'load.php': "<?php\ndefine( 'ROOT', __DIR__ . '/' );\ndefine( 'INC', 'inc' );\n",
        'inc/a.php': "<?php\nrequire ROOT . INC . '/b.php';\n",
        'inc/b.php': '<?php\nfunction b() {}\n',
    })
    assert _scoped_fan_in(tmp_path / 'inc')['b.php'] == 1


def test_a_package_folder_is_not_a_place_modules_are_imported_from(tmp_path):
    """`import alembic` in pkg/storage is the installed package, not pkg/storage/alembic."""
    _write(tmp_path, {
        'pyproject.toml': '[project]\nname = "pkg"\n',
        'pkg/__init__.py': '',
        'pkg/storage/__init__.py': '',
        'pkg/storage/alembic/__init__.py': '',
        'pkg/storage/sql/__init__.py': '',
        'pkg/storage/sql/env.py': 'import alembic\n',
    })
    assert _scoped_fan_in(tmp_path / 'pkg/storage')['alembic/__init__.py'] == 0


def test_a_plain_folder_still_is(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    _write(tmp_path, {'backend/app/__init__.py': '', 'backend/app/db.py': 'x = 1\n',
                      'backend/jobs/run.py': 'from app.db import x\n'})
    assert _scoped_fan_in(tmp_path / 'backend')['app/db.py'] == 1
