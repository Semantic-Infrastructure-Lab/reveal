"""No program a repository's own config names runs because reveal read the folder (BACK-3239).

Each program here only leaves a mark. The control runs plain git, which starts them all."""
import ast
import os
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

    def ran(run):
        log.write_text('', encoding='utf-8')
        os.utime(root / 'a.py', (1, 1))  # a changed time makes git read the file, through its filter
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


def test_every_git_command_line_has_the_one_owner():
    package = Path(reveal.__file__).parent
    found = [f'{path.relative_to(package).as_posix()}:{node.lineno}' for path in sorted(package.rglob('*.py'))
             for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
             if isinstance(node, ast.List) and len(node.elts) > 1 and isinstance(node.elts[0], ast.Constant)
             and node.elts[0].value == 'git' and isinstance(node.elts[1], (ast.Starred, ast.Constant))
             and (isinstance(node.elts[1], ast.Starred) or str(getattr(node.elts[1], 'value', '')).startswith(
                 ('-', 'log', 'diff', 'status', 'rev-', 'ls-', 'show', 'config', 'cat-file', 'blame', 'branch', 'merge-base')))]
    assert [place for place in found if not place.startswith('utils/git_command.py')] == []
    assert found  # the owner's own line: the search finds one
