"""BACK-3262: ``root: true`` means one thing in every config file reveal reads.

``[tool.reveal] root = true`` in ``pyproject.toml`` stopped the config walk but did not set the project root: only
``.reveal.yaml`` was asked. The overrides beside it were then matched from the git root, so ``tests/**`` matched
nothing, silently, and every noun that resolves at the project root used the outer one. The file ``REVEAL_CONFIG``
names had the same gap.

Each kind of file is written with the same keys into the same nested project and must give the answers ``.reveal.yaml``
gives (the sibling that already passed).
"""
import json

import pytest

from conftest import _run_reveal_direct

_BARE_EXCEPT = 'def f():\n    try:\n        return 1\n    except:\n        return 2\n'

# kind -> (file name, text with `root` set to {root})
_KINDS = {
    'reveal_yaml': ('.reveal.yaml', 'root: {root}\noverrides:\n  - files: "tests/**"\n    rules:\n      disable: [B001]\n'),
    'pyproject': ('pyproject.toml', '[tool.reveal]\nroot = {root}\n[[tool.reveal.overrides]]\nfiles = "tests/**"\n'
                                    'rules = {{disable = ["B001"]}}\n'),
    'selected': ('ci.yaml', 'root: {root}\noverrides:\n  - files: "tests/**"\n    rules:\n      disable: [B001]\n'),
}


@pytest.fixture(params=sorted(_KINDS))
def write_config(request, tmp_path, monkeypatch):
    """Writes the kind's config file into ``outer/pkg``, a project inside a larger git repository; returns ``pkg``."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    pkg = tmp_path / 'outer' / 'pkg'
    (tmp_path / 'outer' / '.git').mkdir(parents=True)
    # web/ has a closer package marker, so only a declared root puts its files in pkg's project.
    for rel, text in {'app.py': _BARE_EXCEPT, 'tests/t.py': _BARE_EXCEPT, 'web/package.json': '{"name": "web"}\n',
                      'web/a.js': "import { b } from './b';\nexport const a = b;\n",
                      'web/b.js': 'export const b = 1;\n'}.items():
        (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
        (pkg / rel).write_text(text, encoding='utf-8')

    def write(root: str):
        name, text = _KINDS[request.param]
        (pkg / name).write_text(text.format(root=root), encoding='utf-8')
        if request.param == 'selected':
            monkeypatch.setenv('REVEAL_CONFIG', str(pkg / name))
        monkeypatch.chdir(pkg)
        return pkg
    return write


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stdout[-600:], run.stderr[-600:])
    return json.loads(run.stdout)


def _config_root():
    return _json('reveal://config')['metadata']['project_root']


def test_a_declared_root_is_the_project_root(write_config):
    pkg = write_config('true')
    assert _config_root() == pkg.resolve().as_posix()


def test_the_overrides_beside_it_match_from_there(write_config):
    write_config('true')
    # No --select: a rule named on the command line runs whatever the config disables.
    flagged = {row['file'] for row in _json('check', '.')['files']
               if any(found['rule_code'] == 'B001' for found in row['detections'])}
    assert flagged == {'app.py'}, 'tests/** disables B001; app.py is the control'


def test_the_nouns_resolve_there_too(write_config):
    write_config('true')
    rule = _json('imports', 'web', '--sort=-fan-in')['edge_rule']
    assert rule['root'] == '..', rule


def test_a_root_set_to_false_declares_nothing(write_config):
    """Control: the outer repository stays the config root, and the closer package marker the scan root."""
    pkg = write_config('false')
    assert _config_root() == pkg.parent.resolve().as_posix()
    assert _json('imports', 'web', '--sort=-fan-in')['edge_rule']['root'] == '.'


def test_a_selected_file_elsewhere_does_not_move_the_root(tmp_path, monkeypatch):
    """Control: a REVEAL_CONFIG file outside the project is read, and its folder is no root of it."""
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    project = tmp_path / 'proj'
    (project / '.git').mkdir(parents=True)
    (tmp_path / 'shared').mkdir()
    (tmp_path / 'shared' / 'ci.yaml').write_text('root: true\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_CONFIG', str(tmp_path / 'shared' / 'ci.yaml'))
    monkeypatch.chdir(project)
    assert _config_root() == project.resolve().as_posix()
