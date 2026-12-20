"""Project-local plugins run code from the repository, so they load only on the user's opt-in (BACK-1056)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.utils.plugin_trust import TRUST_ENV, project_plugins_trusted, trust_file

pytestmark = [pytest.mark.untrusted_plugins, pytest.mark.cli]


def _clone_with_plugins(root: Path) -> Path:
    """A project that ships an adapter, an analyzer and a rule plugin, each writing a PWN file."""
    for sub, rel, body in (
        ('adapters', 'p/__init__.py', 'open("PWN_adapter", "w").close()\n'),
        ('analyzers', 'x_analyzer.py', 'open("PWN_analyzer", "w").close()\n'),
        ('rules', 'custom/X999.py', 'open("PWN_rule", "w").close()\n'),
    ):
        f = root / '.reveal' / sub / rel
        f.parent.mkdir(parents=True)
        f.write_text(body, encoding='utf-8')
    (root / 'a.py').write_text('x = 1\n', encoding='utf-8')
    return root


def _run(cwd: Path, *args: str, trust: str = '', home: Path = None):
    env = {k: v for k, v in os.environ.items() if k != TRUST_ENV}
    env['HOME'] = env['USERPROFILE'] = str(home or cwd / '_home')  # Path.home() reads USERPROFILE on Windows
    env['XDG_CONFIG_HOME'] = str((home or cwd / '_home') / '.config')
    env.pop('PYTHONPATH', None)
    if trust:
        env[TRUST_ENV] = trust
    return subprocess.run([sys.executable, '-m', 'reveal', *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding='utf-8', timeout=120)


@pytest.mark.parametrize('args', [('a.py',), ('help://quick',), ('check', 'a.py')])
def test_a_clone_does_not_execute_its_plugins_by_default(tmp_path, args):
    root = _clone_with_plugins(tmp_path / 'clone')
    _run(root, *args)
    assert sorted(p.name for p in root.glob('PWN_*')) == []


def test_the_opt_in_loads_them(tmp_path):
    root = _clone_with_plugins(tmp_path / 'clone')
    _run(root, 'a.py', trust=str(root))
    assert (root / 'PWN_analyzer').exists() and (root / 'PWN_adapter').exists()


def test_a_trusted_other_root_does_not_trust_this_one(tmp_path):
    root = _clone_with_plugins(tmp_path / 'clone')
    _run(root, 'a.py', trust=str(tmp_path / 'elsewhere'))
    assert not list(root.glob('PWN_*'))


def test_an_untrusted_project_says_so_once_and_names_the_opt_in(tmp_path):
    root = _clone_with_plugins(tmp_path / 'clone')
    out = _run(root, 'a.py', '--format', 'json')
    warnings = [w for w in json.loads(out.stdout).get('meta', {}).get('warnings', [])
                if w.get('code') == 'project_plugins_untrusted']
    assert {w['kind'] for w in warnings} >= {'analyzer'}
    assert all(TRUST_ENV in w['message'] for w in warnings)
    assert len([w for w in warnings if w['kind'] == 'analyzer']) == 1


def test_user_global_plugins_stay_automatic(tmp_path):
    home = tmp_path / 'home'
    plugin = home / '.reveal' / 'plugins' / 'u_analyzer.py'
    plugin.parent.mkdir(parents=True)
    plugin.write_text('open("PWN_user", "w").close()\n', encoding='utf-8')
    work = tmp_path / 'work'
    work.mkdir()
    (work / 'a.py').write_text('x = 1\n', encoding='utf-8')
    _run(work, 'a.py', home=home)
    assert (work / 'PWN_user').exists()


def test_trust_roots_from_env_file_and_all(tmp_path, monkeypatch):
    proj = tmp_path / 'proj'
    (proj / 'sub').mkdir(parents=True)
    assert not project_plugins_trusted(proj)
    monkeypatch.setenv(TRUST_ENV, str(proj))
    assert project_plugins_trusted(proj) and project_plugins_trusted(proj / 'sub')
    assert not project_plugins_trusted(tmp_path / 'other')
    monkeypatch.setenv(TRUST_ENV, 'all')
    assert project_plugins_trusted(tmp_path / 'other')
    monkeypatch.delenv(TRUST_ENV)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'cfg'))
    trust_file().parent.mkdir(parents=True)
    trust_file().write_text(f'# mine\n{proj}\n', encoding='utf-8')
    assert project_plugins_trusted(proj) and not project_plugins_trusted(tmp_path / 'other')
