"""BACK-3042 (Scott 2026-12-18, consistency over past consumers): the batch quality check is ``reveal check --stdin``.

The verb owns its batch. ``reveal --stdin --check`` used to be the one place the removed ``--check`` flag stayed
canonical; it exits 2 naming ``reveal check --stdin`` (a list of files) and ``reveal health --stdin`` (a list of
URIs, the health check each adapter answers). No note stage.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def tree(tmp_path, monkeypatch):
    (tmp_path / 'clean.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _check(argv, stdin_text, monkeypatch):
    import io
    monkeypatch.setattr('sys.stdin', io.StringIO(stdin_text))
    return _run_reveal_direct(*argv)


def test_check_stdin_checks_every_piped_path(tree, monkeypatch):
    (tree / 'broken.py').write_text('def f(:\n', encoding='utf-8')
    run = _check(['check', '--stdin'], 'clean.py\nbroken.py\n', monkeypatch)
    assert 'clean.py' in run.stdout and 'broken.py' in run.stdout, run.stdout + run.stderr
    assert run.returncode == 3, 'a file that did not parse is an incomplete scan (exit 3), as for a directory'


def test_check_stdin_answers_one_json_document(tree, monkeypatch):
    run = _check(['check', '--stdin', '--format', 'json'], 'clean.py\n', monkeypatch)
    document = json.loads(run.stdout)
    assert [entry['file'] for entry in document['files']] == ['clean.py'] and run.returncode == 0


def test_check_stdin_takes_the_checks_own_controls(tree, monkeypatch):
    run = _check(['check', '--stdin', '--select', 'B001'], 'clean.py\n', monkeypatch)
    assert run.returncode == 0, run.stderr


@pytest.mark.parametrize('extra, said', [(['clean.py'], 'PATH'), (['--changed', 'HEAD'], '--changed'),
                                         (['--profile-rules'], '--profile-rules')])
def test_check_stdin_refuses_what_the_list_would_override(tree, monkeypatch, extra, said):
    run = _check(['check', '--stdin', *extra], 'clean.py\n', monkeypatch)
    assert run.returncode == 2 and said in run.stderr and run.stdout == '', run.stderr


def test_check_stdin_refuses_a_uri_line_naming_the_uri_batch(tree, monkeypatch):
    run = _check(['check', '--stdin'], 'ssl://example.com\nclean.py\n', monkeypatch)
    assert 'reveal health --stdin' in run.stderr and 'clean.py' in run.stdout
    assert run.returncode == 2


def test_the_old_spelling_exits_2_naming_the_new_one(tree, monkeypatch):
    run = _check(['--stdin', '--check'], 'clean.py\n', monkeypatch)
    assert run.returncode == 2 and run.stdout == ''
    assert 'reveal check --stdin' in run.stderr and 'reveal health --stdin' in run.stderr


def test_the_uri_health_batch_exits_2_naming_health_stdin(tree, monkeypatch):
    """BACK-3049: a list of URIs to health-check is `reveal health --stdin`; `--stdin --batch --check` exits 2 naming it."""
    run = _check(['--stdin', '--batch', '--check', '--format', 'json'], 'ssl://example.com\n', monkeypatch)
    assert run.returncode == 2 and run.stdout == '' and 'reveal health --stdin' in run.stderr


def test_the_batch_transport_keeps_its_spelling(tree, monkeypatch):
    """Negative control: `--stdin --batch` alone still answers the list as one document (BACK-3049, Scott 2026-12-18)."""
    run = _check(['--stdin', '--batch', '--format', 'json'], 'env://PATH\n', monkeypatch)
    assert run.returncode == 0 and json.loads(run.stdout)['total'] == 1, run.stderr


@pytest.fixture
def bare_except(tree):
    (tree / 'bad.py').write_text('def f():\n    try:\n        pass\n    except:\n        pass\n', encoding='utf-8')
    return tree


@pytest.mark.parametrize('gate, code', [([], 1), (['--fail-on', 'findings'], 1), (['--fail-on', 'none'], 0)])
def test_check_stdin_reads_fail_on(bare_except, monkeypatch, gate, code):
    """BACK-3048: the stdin batch evaluates the gate `check` declares, through the same check_exit_code."""
    run = _check(['check', '--stdin', *gate], 'bad.py\n', monkeypatch)
    assert run.returncode == code, run.stdout + run.stderr


@pytest.mark.parametrize('argv', [['--stdin', '--fail-on', 'none'], ['--stdin', '--batch', '--fail-on', 'none']])
def test_fail_on_stays_refused_on_other_stdin_runs(tree, monkeypatch, argv):
    run = _check(argv, 'clean.py\n', monkeypatch)
    assert run.returncode == 2 and '--fail-on' in run.stderr
