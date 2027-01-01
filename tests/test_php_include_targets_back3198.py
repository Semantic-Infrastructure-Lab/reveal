"""A PHP include whose path is built from `dirname()` reaches the file PHP loads, or is listed as unresolved (BACK-3198).

Expected targets are PHP's own rule for `dirname(path, levels)`; `php` itself is asked where it is installed.
"""
import json
import shutil
import subprocess

import pytest

from conftest import _run_reveal_direct

TREE = ('x.php', 'lib/x.php', 'lib/a/x.php', 'lib/a/b/x.php')
# include target in lib/a/b/main.php -> the file PHP loads
READ = {
    "dirname(__FILE__) . '/x.php'": 'lib/a/b/x.php',
    "dirname(__FILE__, 1) . '/x.php'": 'lib/a/b/x.php',
    'dirname(__FILE__, 2) . "/x.php"': 'lib/a/x.php',
    "dirname(__FILE__, 3) . '/x.php'": 'lib/x.php',
    "dirname(dirname(__FILE__)) . '/x.php'": 'lib/a/x.php',
    "dirname( dirname( dirname( __FILE__ ) ) ) . '/x.php'": 'lib/x.php',
    "dirname(dirname(__FILE__), 2) . '/x.php'": 'lib/x.php',
    "dirname(dirname(__DIR__)) . '/x.php'": 'lib/x.php',
    "dirname(__DIR__) . '/x.php'": 'lib/a/x.php',
    "dirname(__DIR__, 3) . '/x.php'": 'x.php',
    "(dirname(dirname(__FILE__))) . '/x.php'": 'lib/a/x.php',
    "dirname(__DIR__) . DIRECTORY_SEPARATOR . 'x.php'": 'lib/a/x.php',
    "__DIR__ . DIRECTORY_SEPARATOR . 'x.php'": 'lib/a/b/x.php',
    "__DIR__ . '/../x.php'": 'lib/a/x.php',
}
# A path reveal cannot read: part of it is text, so a file is meant, and the row says it is not known which.
UNREAD = (
    "LIB . '/x.php'",
    "$dir . '/x.php'",
    '"$dir/x.php"',
    "dirname($dir) . '/x.php'",
    "dirname(__FILE__, $n) . '/x.php'",
    "dirname(__DIR__) . $name . '.php'",
)


def _project(root, target):
    (root / '.git').mkdir()
    for name in TREE:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text('<?php\n', encoding='utf-8')
    main = root / 'lib/a/b/main.php'
    main.write_text(f'<?php\nrequire_once {target};\n', encoding='utf-8')
    return main


def _ask(*args):
    result = _run_reveal_direct('imports', *map(str, args), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('target', READ)
def test_the_importer_is_listed_under_the_file_php_loads(tmp_path, target):
    _project(tmp_path, target)
    found = {name for name in TREE if _ask(tmp_path / name, '--importers')['count']}
    assert found == {READ[target]}


@pytest.mark.skipif(not shutil.which('php'), reason='php is the oracle here')
@pytest.mark.parametrize('target', READ)
def test_php_loads_that_file(tmp_path, target):
    main = _project(tmp_path, target)
    run = subprocess.run(['php', '-r', f'require {str(main)!r}; echo json_encode(get_included_files());'],
                         capture_output=True, text=True, encoding='utf-8', timeout=60)
    loaded = [path.replace('\\', '/') for path in json.loads(run.stdout)]
    assert loaded[-1].endswith(f'/{READ[target]}') and len(loaded) == 2


@pytest.mark.parametrize('target', UNREAD)
def test_a_path_that_cannot_be_read_is_listed_and_disclosed(tmp_path, target):
    _project(tmp_path, target)
    answer = _ask(tmp_path)
    [row] = [row for rows in answer['files'].values() for row in rows]
    assert (row['line'], row['module'], row['resolved'], row['classification']) == (2, target, None, 'intra_project')
    assert answer['meta']['total_imports'] == 1
    importers = _ask(tmp_path / 'lib/a/x.php', '--importers')
    assert importers['count'] == 0
    assert 'unresolved_imports' in {warning['type'] for warning in importers['meta']['warnings']}


def test_an_unread_target_is_no_package_and_no_duplicate(tmp_path):
    main = _project(tmp_path, "$dir . '/x.php'")
    main.write_text("<?php\nforeach ($dirs as $dir) { include $dir . '/x.php'; }\ninclude $dir . '/x.php';\n",
                    encoding='utf-8')
    external = _ask(tmp_path, '--external')
    assert (external['external_packages'], external['internal_imports']) == ([], 2)
    checked = _run_reveal_direct('check', str(main), '--select', 'I005', '--format', 'json')
    assert json.loads(checked.stdout)['files'][0]['detections'] == []


@pytest.mark.parametrize('target', ['$file', '$tpl->path()', 'config("x")'])
def test_a_target_with_no_path_text_stays_out_of_the_list(tmp_path, target):
    """The guide's limit: a target computed entirely at run time names no file to list."""
    _project(tmp_path, target)
    assert _ask(tmp_path)['meta']['total_imports'] == 0
