"""Project-local plugins run code from the repository, so they load only on the user's opt-in (BACK-1056)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.core.treesitter_parse import cache_dir
from reveal.utils.plugin_trust import TRUST_ENV, project_plugins_trusted, trust_file

REPO = Path(__file__).resolve().parent.parent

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
    env['PYTHONPATH'] = str(REPO)  # this checkout's reveal: without it the child ran whichever one is installed
    # The grammars stay the ones this user already has: under a new home each run would download its own.
    env['XDG_CACHE_HOME'] = str(Path(cache_dir()).parents[1])
    env['REVEAL_NO_UPDATE_CHECK'] = '1'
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


# -- BACK-3312: the user's own ~/.reveal is theirs wherever reveal runs, the home folder included --

# Everything in ~/.reveal that holds code, and how often one command may run it: each user directory once,
# ``analyzers`` never (it is a project's directory name; the user's is ``plugins``).
_USER_CODE = {'adapters/p/__init__.py': 1, 'plugins/u_analyzer.py': 1, 'rules/custom/Z901.py': 1, 'analyzers/x_analyzer.py': 0}
_RULE = '''
from reveal.rules.base import BaseRule, Detection, RulePrefix, Severity
class Z901(BaseRule):
    code = 'Z901'; message = 'zed'; category = RulePrefix.M; severity = Severity.HIGH; file_patterns = ['.py']
    def check(self, file_path, structure, content):
        return [Detection(file_path=file_path, line=1, rule_code='Z901', message='zed', severity=Severity.HIGH,
                          category=RulePrefix.M)]
'''


@pytest.fixture
def home_with_plugins(tmp_path):
    """(home, log): a home folder whose ~/.reveal appends each file it runs to *log*, with one file to read."""
    home, log = tmp_path / 'home', tmp_path / 'LOADS'
    for rel in _USER_CODE:
        plugin = home / '.reveal' / rel
        plugin.parent.mkdir(parents=True)
        plugin.write_text(f'with open({str(log)!r}, "a", encoding="utf-8") as f:\n    f.write({rel!r} + "\\n")\n'
                          + (_RULE if rel.startswith('rules/') else ''), encoding='utf-8')
    (home / 'a.py').write_text('x = 1\n', encoding='utf-8')
    (home / 'sub').mkdir()
    (home / 'sub' / 'a.py').write_text('x = 1\n', encoding='utf-8')
    return home, log


@pytest.mark.parametrize('trust', ['', 'all'])
@pytest.mark.parametrize('place', ['elsewhere', 'below home', 'home', 'home through a link'])
def test_what_the_users_own_folder_loads_does_not_depend_on_where_reveal_runs(tmp_path, home_with_plugins, place, trust):
    home, log = home_with_plugins
    spelled = home
    if place == 'home through a link':
        spelled = tmp_path / 'link'
        try:
            spelled.symlink_to(home, target_is_directory=True)
        except OSError:
            pytest.skip('this platform or user cannot create symlinks')
    cwd = {'elsewhere': tmp_path / 'work', 'below home': home / 'sub'}.get(place, home)
    cwd.mkdir(exist_ok=True)
    (cwd / 'a.py').write_text('x = 1\n', encoding='utf-8')

    _run(cwd, 'help://quick', home=spelled, trust=trust)  # adapters load on the first URI
    adapters = log.read_text(encoding='utf-8').splitlines()
    assert adapters.count('adapters/p/__init__.py') == 1, adapters
    log.unlink()

    done = _run(cwd, 'check', 'a.py', '--format', 'json', home=spelled, trust=trust)
    ran = log.read_text(encoding='utf-8').splitlines()
    for rel, times in _USER_CODE.items():
        if not rel.startswith('adapters/'):
            assert ran.count(rel) == times, (rel, ran)
    answer = json.loads(done.stdout)
    assert [d['rule_code'] for d in answer['files'][0]['detections']] == ['Z901'], 'one rule, one finding'
    codes = [w.get('code') for w in answer['meta']['warnings']]
    assert 'project_plugins_untrusted' not in codes, "the user's own folder is no untrusted project"


def test_a_folder_under_home_is_still_a_project(tmp_path):
    home = tmp_path / 'home'
    clone = _clone_with_plugins(home / 'clone')
    _run(clone, 'check', 'a.py', home=home)
    _run(clone, 'help://quick', home=home)
    assert not list(clone.glob('PWN_*'))
