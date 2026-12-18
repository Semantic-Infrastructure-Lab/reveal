"""BACK-3025 (ruling 2026-12-17): a JSON-mode failure keeps its one ``Error (...)`` line on stderr, and the JSON document
is complete on its own: the failure is in ``meta.errors`` with its code on every noun, and the names a miss offers on
stderr are in the document too.

- ``calls --callers/--callees NAME`` with no definition answered ``error`` only, with ``meta.errors`` empty (every other
  noun's refusal carries ``{code: invalid_request}``).
- A bare-path element miss (``reveal FILE NAME``) printed ``Available: ...`` on stderr only; the URI form already
  carried ``available_elements``."""

import json
import os
import subprocess
import sys

import pytest

_SOURCE = 'def alpha():\n    return beta()\n\n\ndef beta():\n    return 1\n'


def _cli(cwd, *argv):
    env = {key: value for key, value in os.environ.items() if not key.startswith('REVEAL_')}
    env.update(REVEAL_DISK_CACHE='0', XDG_CONFIG_HOME=str(cwd / 'xdg'))
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', env=env, cwd=cwd, timeout=180)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text(_SOURCE, encoding='utf-8')
    return root


@pytest.mark.cli
@pytest.mark.parametrize('mode', ['--callers', '--callees'])
def test_calls_absent_name_is_in_meta_errors(tmp_path, project, mode):
    result = _cli(tmp_path, 'calls', project.as_posix(), mode, 'nosuchfn', '--format', 'json')
    assert result.returncode == 2, result.stderr
    document = json.loads(result.stdout)
    message = f"Function 'nosuchfn' not found in {project.as_posix()}"
    assert document['error'] == message
    assert document['meta']['errors'] == [{'code': 'invalid_request', 'message': message}]
    assert result.stderr == f'Error (reveal calls): {message}\n'  # the kept error line, once


@pytest.mark.cli
def test_calls_found_name_has_no_error(tmp_path, project):
    """Negative control: a name with a definition answers with no error at all."""
    result = _cli(tmp_path, 'calls', project.as_posix(), '--callers', 'beta', '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert 'error' not in document and document['meta']['errors'] == []


@pytest.mark.cli
def test_path_read_element_miss_names_the_available_elements(tmp_path, project):
    result = _cli(tmp_path, (project / 'a.py').as_posix(), 'nosuchfn', '--format', 'json')
    assert result.returncode == 2, result.stderr
    document = json.loads(result.stdout)
    assert document['meta']['errors'][0]['code'] == 'invalid_request'
    assert document['available_elements'] == ['alpha', 'beta']
    assert 'Available: alpha, beta' in result.stderr  # the text answer is unchanged


@pytest.mark.cli
def test_path_read_missing_file_has_no_available_elements(tmp_path):
    """Negative control: a refusal that names no elements adds no key."""
    result = _cli(tmp_path, (tmp_path / 'nope.py').as_posix(), '--format', 'json')
    assert result.returncode == 2
    assert 'available_elements' not in json.loads(result.stdout)
