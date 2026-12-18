"""BACK-3047: two flags that each pick the answer exit 2 naming both, not a 'has no effect' note beside exit 0."""
import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def tree(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('argv, named', [
    (['.', '--files', '--meta'], ('--meta', '--files')),
    (['.', '--grep', 'f', '--meta'], ('--meta', '--grep')),
    (['.', '--grep', 'f', '--files'], ('--grep', '--files')),
    (['.', '--name', 'f', '--grep', 'f'], ('--grep', '--name')),
    (['.', '--files', '--name', 'f'], ('--files', '--name')),
    (['a.py', '--name', 'f', '--grep', 'f'], ('--grep', '--name')),
    (['a.py', '--show-ast', '--grep', 'f'], ('--show-ast', '--grep')),
])
def test_two_selectors_exit_2_naming_both(tree, argv, named):
    run = _run_reveal_direct(*argv)
    assert run.returncode == 2 and run.stdout == '', run.stdout + run.stderr
    assert all(spelling in run.stderr for spelling in named) and 'each select the answer' in run.stderr


@pytest.mark.parametrize('argv', [['.', '--grep', 'f'], ['.', '--meta'], ['.', '--files'], ['a.py', '--name', 'f'],
                                  ['a.py', '--show-ast'], ['a.py', '--meta']])
def test_one_selector_still_answers(tree, argv):
    run = _run_reveal_direct(*argv)
    assert run.returncode == 0, run.stderr
