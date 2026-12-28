"""No program a repository's own config names runs because reveal read the folder (BACK-3239).

Each program here only leaves a mark. The control runs plain git, which starts them all."""
import ast
import itertools
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import reveal
from reveal.main import main

posix_only = pytest.mark.skipif(os.name == 'nt', reason='the marker programs are shell scripts')


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(tmp_path / 'user.gitconfig'))
    root, log = tmp_path / 'repo', tmp_path / 'ran.log'
    (tmp_path / 'hooks').mkdir()
    root.mkdir()

    def program(path, body=''):
        path.write_text(f'#!/bin/sh\necho {path.name} >> "{log}"\n{body}\n', encoding='utf-8')
        path.chmod(0o755)
        return str(path)

    def git(*args):
        subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)
    for key, value in (('user.name', 'a'), ('user.email', 'a@example.com'), ('init.defaultBranch', 'main')):
        git('config', '--global', key, value)
    git('init', '-q')
    (root / 'a.py').write_text('def a():\n    return 1\n', encoding='utf-8')
    (root / '.gitattributes').write_text('*.py filter=mark\n', encoding='utf-8')
    git('add', '.')
    git('commit', '-qm', 'one')
    git('config', 'core.fsmonitor', program(tmp_path / 'monitor'))
    git('config', 'filter.mark.clean', program(tmp_path / 'clean', 'cat'))
    git('config', 'filter.mark.required', 'true')
    git('config', 'core.hooksPath', str(tmp_path / 'hooks'))
    program(tmp_path / 'hooks' / 'post-index-change')
    monkeypatch.chdir(root)

    times = itertools.count(1)  # each run its own: git remembers the last time it saw

    def ran(run):
        log.write_text('', encoding='utf-8')
        os.utime(root / 'a.py', (next(times),) * 2)  # a changed time makes git read the file, through its filter
        run()
        return set(log.read_text(encoding='utf-8').split())
    return ran, git


@posix_only
def test_plain_git_runs_them_all(repo):
    ran, git = repo
    assert ran(lambda: git('status')) == {'monitor', 'clean', 'post-index-change'}


@posix_only
@pytest.mark.parametrize('words', [
    ['.'], ['check', '.'], ['.', '--grep', 'return'], ['overview', '.'], ['metrics', '.'], ['pack', '.', '--against', 'HEAD'],
    ['check', '--changed', 'HEAD'], ['a.py', '--format', 'json', '--provenance'], ['overview', '.', '--against', 'HEAD'],
], ids=' '.join)
def test_reveal_runs_none(repo, capsys, words):
    def run():
        try:
            main(['reveal', *words])
        except SystemExit as done:
            assert done.code in (0, 1, None), capsys.readouterr()
    assert repo[0](run) == set()
    assert capsys.readouterr().out


@posix_only
def test_a_filter_the_user_set_up_still_runs(repo, tmp_path):
    """git-lfs lives in ~/.gitconfig: without its filter every file it manages reads as changed."""
    from reveal.utils.git_command import worktree_git_argv
    ran, git = repo
    git('config', '--unset', 'filter.mark.clean')
    git('config', '--global', 'filter.mark.clean', str(tmp_path / 'clean'))
    assert ran(lambda: subprocess.run(worktree_git_argv('status', '--porcelain'), check=True, capture_output=True)) == {'clean'}


def exit_code(words):
    try:
        main(['reveal', *words])
    except SystemExit as done:
        return done.code or 0
    return 0


# -- programs reached another way than by the repository's own monitor, hooks and plainly named filter -------------------

def _submodule(git, tmp_path, program):
    """A submodule at ``sub`` whose own config (not this repository's) names its programs."""
    inner = tmp_path / 'inner'
    inner.mkdir()
    for args in (('init', '-q'), ('add', '.'), ('commit', '-qm', 'inner')):
        if args[0] == 'add':
            (inner / 'b.py').write_text('def b():\n    return 1\n', encoding='utf-8')
            (inner / '.gitattributes').write_text('*.py filter=sub\n', encoding='utf-8')
        git('-C', str(inner), *args)
    git('-c', 'protocol.file.allow=always', 'submodule', '--quiet', 'add', str(inner), 'sub')
    git('commit', '-qm', 'a submodule')
    git('-C', 'sub', 'config', 'filter.sub.clean', program(tmp_path / 'sub-clean', 'cat'))
    git('-C', 'sub', 'config', 'core.fsmonitor', program(tmp_path / 'sub-monitor'))


def filter_of_a_submodule(git, tmp_path, program):
    _submodule(git, tmp_path, program)
    return 'sub-clean', ['status']


def filter_of_a_submodule_the_config_asks_about(git, tmp_path, program):
    """``submodule.NAME.ignore`` outranks ``diff.ignoreSubmodules``, so only the command line can answer it."""
    _submodule(git, tmp_path, program)
    git('config', 'submodule.sub.ignore', 'none')
    return 'sub-clean', ['status']


def external_diff_of_a_submodule(git, tmp_path, program):
    """``diff.submodule=diff`` runs a second git inside the submodule, with the submodule's own programs."""
    _submodule(git, tmp_path, program)
    Path('sub/b.py').write_text('def b():\n    return 2\n', encoding='utf-8')
    git('-C', 'sub', 'commit', '-qam', 'two')
    git('commit', '-qam', 'the submodule moved')
    git('config', 'diff.submodule', 'diff')
    git('-C', 'sub', 'config', 'diff.external', program(tmp_path / 'sub-diff'))
    return 'sub-diff', ['diff', '--no-ext-diff', 'HEAD~1', 'HEAD']


def _missing_blob(git, tmp_path, url):
    """A repository that says it is a partial clone, with one object gone: git asks its remote for it."""
    Path('a.py').write_text('def c():\n    return 3\n', encoding='utf-8')
    git('commit', '-qam', 'two')
    blob = subprocess.run(['git', 'rev-parse', 'HEAD~1:a.py'], check=True, capture_output=True, text=True).stdout.strip()
    os.unlink(Path('.git/objects') / blob[:2] / blob[2:])
    for key, value in (('core.repositoryformatversion', '1'), ('extensions.partialClone', 'origin'),
                       ('remote.origin.url', url), ('remote.origin.promisor', 'true')):
        git('config', key, value)


def fetch_over_ssh(git, tmp_path, program):
    _missing_blob(git, tmp_path, 'ssh://host.invalid/x')
    git('config', 'core.sshCommand', program(tmp_path / 'ssh'))
    return 'ssh', ['diff', 'HEAD~1', 'HEAD']


def fetch_over_ssh_the_config_allows(git, tmp_path, program):
    """A setting for one protocol outranks the setting for all."""
    git('config', 'protocol.ssh.allow', 'always')
    return fetch_over_ssh(git, tmp_path, program)


def fetch_from_a_folder(git, tmp_path, program):
    _missing_blob(git, tmp_path, (tmp_path / 'repo').as_uri())
    git('config', 'remote.origin.uploadpack', program(tmp_path / 'pack-program'))
    return 'pack-program', ['diff', 'HEAD~1', 'HEAD']


def fetch_by_command(git, tmp_path, program):
    git('config', 'protocol.ext.allow', 'always')
    _missing_blob(git, tmp_path, 'ext::' + program(tmp_path / 'ext-program'))
    return 'ext-program', ['diff', 'HEAD~1', 'HEAD']


ROUTES = [filter_of_a_submodule, filter_of_a_submodule_the_config_asks_about, external_diff_of_a_submodule, fetch_over_ssh,
          fetch_over_ssh_the_config_allows, fetch_from_a_folder, fetch_by_command]


@posix_only
@pytest.mark.parametrize('route', ROUTES, ids=lambda route: route.__name__)
def test_no_other_route_runs_one(repo, tmp_path, capsys, route):
    ran, git = repo

    def program(path, body=''):
        path.write_text(f'#!/bin/sh\necho {path.name} >> "{tmp_path / "ran.log"}"\n{body}\n', encoding='utf-8')
        path.chmod(0o755)
        return str(path)
    name, plain = route(git, tmp_path, program)

    times = itertools.count(1)

    def touched(run):
        if Path('sub/b.py').exists():
            os.utime('sub/b.py', (next(times),) * 2)
        return ran(run)
    assert name in touched(lambda: subprocess.run(['git', *plain], capture_output=True, timeout=60)), 'plain git runs it'

    commands = (['.'], ['check', '--changed', 'HEAD~1'], ['check', '--changed', 'HEAD'], ['a.py', '--format', 'json', '--provenance'],
                ['pack', '.', '--against', 'HEAD~1'], ['git', 'a.py@HEAD', '--view', 'diff'], ['git', '.', '--view', 'diff'],
                ['git', '.', '--view', 'history', '--where', 'content~=return'], ['overview', '.', '--against', 'HEAD~1'])
    assert {' '.join(words): marks for words in commands if (marks := touched(lambda: exit_code(words)))} == {}
    assert capsys.readouterr().out


@posix_only
@pytest.mark.parametrize('words', [['check', '--changed', 'HEAD'], ['a.py', '--format', 'json', '--provenance']], ids=' '.join)
def test_a_filter_name_the_command_line_cannot_switch_off_is_refused(repo, tmp_path, capsys, words):
    """``-c filter.a=b.clean=`` sets ``filter.a``: git splits at the first ``=``. The answer says it was not compared."""
    ran, git = repo
    Path('.gitattributes').write_text('*.py filter=a=b\n', encoding='utf-8')
    git('commit', '-qam', 'attributes')
    git('config', 'filter.a=b.clean', str(tmp_path / 'clean'))
    codes = []

    def run():
        codes.append(exit_code(words))
    assert ran(lambda: git('add', '.')) >= {'clean'}
    assert ran(run) == set()
    said = capsys.readouterr()
    if words[0] == 'check':
        assert codes == [3] and "'a=b'" in said.err, said
    else:
        repo_state = json.loads(said.out)['execution']['repo']
        assert repo_state['commit'] and repo_state['dirty'] is None


@posix_only
@pytest.mark.parametrize('answer', ['exit 129', 'sleep 30'], ids=['refused', 'slow'])
def test_a_failed_filter_lookup_fails_the_command(repo, tmp_path, capsys, monkeypatch, answer):
    """git before 2.26 has no ``--show-scope``: not knowing the filters is not knowing there are none."""
    from reveal.utils import git_command
    ran, _ = repo
    monkeypatch.setattr(git_command, '_LOOKUP_TIMEOUT_S', 1, raising=False)
    real = shutil.which('git')
    (tmp_path / 'bin').mkdir()
    (tmp_path / 'bin' / 'git').write_text(
        f'#!/bin/sh\ncase "$*" in *--show-scope*) echo "error: unknown option" >&2; {answer};; esac\nexec {real} "$@"\n',
        encoding='utf-8')
    (tmp_path / 'bin' / 'git').chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path / "bin"}{os.pathsep}{os.environ["PATH"]}')

    codes = []
    assert ran(lambda: codes.append(exit_code(['check', '--changed', 'HEAD']))) == set()
    assert codes == [3], capsys.readouterr()


def test_every_git_command_line_has_the_one_owner():
    """In a module that starts programs, a list or tuple beginning with ``'git'`` is a command line past the owner."""
    package = Path(reveal.__file__).parent

    def command_lines(source):
        tree = ast.parse(source)
        if not any(isinstance(node, (ast.Import, ast.ImportFrom)) and 'subprocess' in ast.dump(node) for node in ast.walk(tree)):
            return []
        return [node.lineno for node in ast.walk(tree) if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) > 1
                and isinstance(node.elts[0], ast.Constant) and node.elts[0].value == 'git']
    for spelling in ("['git', cmd]", "('git', *args)", "['git', 'log']"):
        assert command_lines(f'import subprocess\nsubprocess.run({spelling})')
    found = [f'{path.relative_to(package).as_posix()}:{line}' for path in sorted(package.rglob('*.py'))
             for line in command_lines(path.read_text(encoding='utf-8'))]
    assert [place for place in found if not place.startswith('utils/git_command.py')] == []
    assert found  # the owner's own line: the search finds one
