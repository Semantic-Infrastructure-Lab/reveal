"""BACK-3098: a folder scan's cached answer follows what it reads outside the folder.

Cold, warm and after-edit answers, with the cache-off answer as the control.
"""
import pytest

from reveal import api
from reveal.utils import request_cache

pytestmark = pytest.mark.disk_cache

PYTHON = {
    'pyproject.toml': '[project]\nname = "pkg"\n',
    'pkg/__init__.py': '',
    'pkg/base.py': 'x = 1\n',
    'pkg/a.py': 'from pkg.base import x\n',
}
TS = {
    'package.json': '{"name": "app"}\n',
    'tsconfig.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/one/*"]}}}\n',
    'src/a.ts': 'import { x } from "@/x";\nconsole.log(x);\n',
    'src/one/x.ts': 'export const x = 1;\n',
    'src/two/x.ts': 'export const x = 2;\n',
}


@pytest.fixture(autouse=True)
def cache_dir(tmp_path_factory, monkeypatch):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path_factory.mktemp('cache')))


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def _fan_in(target, **controls):
    result = api.query('imports', str(target), sort='-fan-in', **controls)
    return {row['file']: row['fan_in'] for row in result['entries']}


def _uncached(monkeypatch, target, **controls):
    with monkeypatch.context() as patch:
        patch.setenv('REVEAL_DISK_CACHE', '0')
        return _fan_in(target, **controls)


def test_warm_equals_cold_and_an_edit_inside_is_seen(tmp_path, monkeypatch):
    _write(tmp_path, PYTHON)
    cold = _fan_in(tmp_path / 'pkg', scope='path')
    assert cold['base.py'] == 1
    assert _fan_in(tmp_path / 'pkg', scope='path') == cold == _uncached(monkeypatch, tmp_path / 'pkg', scope='path')

    _write(tmp_path, {'pkg/b.py': 'from pkg.base import x\n'})
    assert _fan_in(tmp_path / 'pkg', scope='path')['base.py'] == 2


def test_an_alias_edited_above_the_folder_is_seen(tmp_path, monkeypatch):
    _write(tmp_path, TS)
    first = _fan_in(tmp_path / 'src', scope='path')
    assert (first['one/x.ts'], first['two/x.ts']) == (1, 0)

    _write(tmp_path, {'tsconfig.json': TS['tsconfig.json'].replace('src/one', 'src/two') + '\n'})
    edited = _fan_in(tmp_path / 'src', scope='path')
    assert (edited['one/x.ts'], edited['two/x.ts']) == (0, 1)
    assert edited == _uncached(monkeypatch, tmp_path / 'src', scope='path')


def test_a_project_root_added_above_the_folder_is_seen(tmp_path):
    files = {name: text for name, text in PYTHON.items() if name != 'pyproject.toml'}
    _write(tmp_path / 'p', files)
    _fan_in(tmp_path / 'p' / 'pkg', scope='path')
    _write(tmp_path / 'p', {'pyproject.toml': PYTHON['pyproject.toml']})
    assert _fan_in(tmp_path / 'p' / 'pkg', scope='path')['base.py'] == 1


def test_one_host_request_keeps_folder_and_project_answers_apart(tmp_path):
    _write(tmp_path, {**PYTHON, 'main.py': 'from pkg.base import x\n'})
    with request_cache.host_request():
        folder = _fan_in(tmp_path / 'pkg', scope='path')
        project = _fan_in(tmp_path / 'pkg')
        again = _fan_in(tmp_path / 'pkg', scope='path')
    assert (folder['base.py'], project['base.py']) == (1, 2)
    assert again == folder
