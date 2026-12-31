"""``reveal check --stdin`` reports one ``summary.scan_budgets`` row for a project it scanned once, however the list spells the
paths in it (BACK-3559)."""

import json

import pytest

from conftest import _run_reveal_in


@pytest.fixture
def projects(tmp_path):
    for name in ('one', 'two'):
        (tmp_path / name / 'src').mkdir(parents=True)
        (tmp_path / name / 'pyproject.toml').write_text(f'[project]\nname = "{name}"\n', encoding='utf-8')
        for module in ('a.py', 'b.py'):
            (tmp_path / name / 'src' / module).write_text('VALUE = 1\n', encoding='utf-8')
    return tmp_path


def _rows(cwd, *paths):
    """(root, files scanned) of each D005 row, the project-wide scan a list of files makes."""
    result = _run_reveal_in(cwd, 'check', '--stdin', '--format', 'json', stdin=''.join(f'{path}\n' for path in paths))
    return [(row['root'], row['total']) for row in json.loads(result.stdout)['summary']['scan_budgets'] if row['rule'] == 'D005']


def test_a_relative_and_an_absolute_path_are_one_project(projects):
    one = projects / 'one'
    assert _rows(one, 'src/a.py', (one / 'src' / 'b.py').as_posix()) == [('.', 2)]


def test_the_root_is_spelled_as_the_first_path_of_it_is(projects):
    one = projects / 'one'
    [(root, total)] = _rows(one, (one / 'src' / 'b.py').as_posix(), 'src/a.py')
    assert (root.endswith('/one'), total) == (True, 2)


def test_two_projects_are_two_rows(projects):
    """The control."""
    assert _rows(projects, 'one/src/a.py', 'two/src/a.py', 'one/src/b.py') == [('one', 2), ('two', 2)]


def test_two_relative_paths_are_one_row(projects):
    """The control."""
    assert _rows(projects / 'one', 'src/a.py', './src/b.py') == [('.', 2)]
