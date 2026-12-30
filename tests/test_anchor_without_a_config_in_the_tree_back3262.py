"""BACK-3262, BACK-3504: with no git and no config file inside the tree, patterns and layers are read from the folder the request is
about, not from each checked file's own.

An override on ``src/tests/**`` in the user's config, or in a ``REVEAL_CONFIG`` file kept outside the tree, matched nothing, and
``check --select I003`` found no violation of the layers ``imports --violations`` enforced from the same file. The folder is the
directory the request names; for one file, or a list on stdin, the working directory when the file lies below it.
"""
import io
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f():\n    try:\n        return 1\n    except:\n        return 2\n'
SETTINGS = '''overrides:
  - files: "src/tests/**"
    rules: {disable: [B001]}
architecture:
  layers:
    - name: db
      paths: ["app/db/**"]
      deny_imports: ["app/api"]
'''
FILES = {'src/app.py': BARE_EXCEPT, 'src/tests/a.py': BARE_EXCEPT, 'app/__init__.py': '', 'app/api/__init__.py': '',
         'app/api/h.py': 'x = 1\n', 'app/db/__init__.py': '', 'app/db/m.py': 'from app.api import h\n\nprint(h)\n'}
# Where the settings are kept: every source whose folder says nothing about the project.
SOURCES = ['the user file', 'REVEAL_CONFIG elsewhere', 'REVEAL_CONFIG in a side folder']


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """``outer/proj``: no git, no config; the run starts in it."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    proj = tmp_path / 'outer' / 'proj'
    for rel, text in FILES.items():
        (proj / rel).parent.mkdir(parents=True, exist_ok=True)
        (proj / rel).write_text(text, encoding='utf-8')
    monkeypatch.chdir(proj)
    yield proj
    reset_request_caches()


def _keep(proj, monkeypatch, tmp_path, source):
    path = {'the user file': tmp_path / 'xdg' / 'reveal' / 'config.yaml', 'REVEAL_CONFIG elsewhere': tmp_path / 'ci' / 'ci.yaml',
            'REVEAL_CONFIG in a side folder': proj / 'config' / 'ci.yaml'}[source]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SETTINGS, encoding='utf-8')
    if source != 'the user file':
        monkeypatch.setenv('REVEAL_CONFIG', str(path))


def _json(*argv, listed=None, monkeypatch=None):
    reset_request_caches()
    if listed is not None:
        monkeypatch.setattr('sys.stdin', io.StringIO('\n'.join(listed) + '\n'))
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stdout[-600:], run.stderr[-600:])
    return json.loads(run.stdout)


def _found(answer, rule):
    """The names of the files *rule* found something in."""
    return sorted(part['file'].rpartition('/')[2] for part in answer['files']
                  if any(finding['rule_code'] == rule for finding in part['detections']))


@pytest.mark.parametrize('source', SOURCES)
def test_an_override_matches_from_the_directory_named(tree, monkeypatch, tmp_path, source):
    _keep(tree, monkeypatch, tmp_path, source)
    assert _found(_json('check', '.'), 'B001') == ['app.py']
    monkeypatch.chdir(tree.parent)
    assert _found(_json('check', 'proj'), 'B001') == ['app.py']


@pytest.mark.parametrize('source', SOURCES)
def test_an_override_matches_from_the_working_directory_for_a_file_and_a_list(tree, monkeypatch, tmp_path, source):
    _keep(tree, monkeypatch, tmp_path, source)
    assert (_found(_json('check', 'src/tests/a.py'), 'B001'), _found(_json('check', 'src/app.py'), 'B001')) == ([], ['app.py'])
    listed = _json('check', '--stdin', listed=['src/tests/a.py', 'src/app.py'], monkeypatch=monkeypatch)
    assert _found(listed, 'B001') == ['app.py']


@pytest.mark.parametrize('source', SOURCES)
def test_check_enforces_the_layers_imports_enforces(tree, monkeypatch, tmp_path, source):
    _keep(tree, monkeypatch, tmp_path, source)

    def imported(target):
        return sorted({row['from_file'].rpartition('/')[2] for row in _json('imports', target, '--violations')['violations']})

    (tree / 'pyproject.toml').write_text('[project]\nname = "x"\n', encoding='utf-8')  # imports resolves one file's imports below a marker
    for target in ('.', 'app/db/m.py'):
        assert (_found(_json('check', target, '--select', 'I003'), 'I003'), imported(target)) == (['m.py'], ['m.py']), target
    listed = _json('check', '--stdin', '--select', 'I003', listed=['app/db/m.py', 'app/api/h.py'], monkeypatch=monkeypatch)
    assert _found(listed, 'I003') == ['m.py']
    monkeypatch.chdir(tree.parent)
    assert (_found(_json('check', 'proj', '--select', 'I003'), 'I003'), imported('proj')) == (['m.py'], ['m.py'])


@pytest.mark.parametrize('source', SOURCES)
def test_the_config_view_prints_the_folder_the_check_matched_from(tree, monkeypatch, tmp_path, source):
    _keep(tree, monkeypatch, tmp_path, source)
    assert _json('reveal://config')['metadata']['project_root'] == tree.resolve().as_posix()
    assert _found(_json('check', '.'), 'B001') == _found(_json('check', '--stdin', listed=['src/app.py', 'src/tests/a.py'],
                                                                monkeypatch=monkeypatch), 'B001') == ['app.py']


@pytest.mark.parametrize('command', ['check', 'metrics'])
def test_pool_workers_match_from_it_too(tree, monkeypatch, tmp_path, command):
    """Nothing patched: whatever the start method, a worker knows the folder."""
    _keep(tree, monkeypatch, tmp_path, 'REVEAL_CONFIG elsewhere')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    for number in range(24):
        (tree / 'src' / 'tests' / f't{number}.py').write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.chdir(tree.parent)
    if command == 'check':
        assert _found(_json('check', 'proj'), 'B001') == ['app.py']
    else:
        counted = {row['file'].rpartition('/')[2]: row['quality']['local_check_issues']
                   for row in _json('metrics', 'proj', '--where', 'lines=5')['files']}
        assert len(counted) == 26 and [name for name, found in counted.items() if found] == ['app.py'], counted


def test_metrics_counts_a_file_as_check_does(tree, monkeypatch, tmp_path):
    _keep(tree, monkeypatch, tmp_path, 'REVEAL_CONFIG elsewhere')
    assert [_json('metrics', name)['files'][0]['quality']['local_check_issues'] for name in ('src/tests/a.py', 'src/app.py')] == [0, 1]


# --- controls -------------------------------------------------------------------------------------------------

def test_a_project_below_the_directory_named_keeps_its_own_root(tree, monkeypatch, tmp_path):
    """git in ``proj/src``: its files are matched from there, so ``src/tests/**`` names none of them."""
    _keep(tree, monkeypatch, tmp_path, 'REVEAL_CONFIG elsewhere')
    (tree / 'src' / '.git').mkdir()
    assert _found(_json('check', '.'), 'B001') == ['a.py', 'app.py']


def test_a_file_outside_the_working_directory_is_matched_from_its_own_folder(tree, monkeypatch, tmp_path):
    _keep(tree, monkeypatch, tmp_path, 'REVEAL_CONFIG elsewhere')
    monkeypatch.chdir(tmp_path / 'ci')
    assert _found(_json('check', str(tree / 'src' / 'tests' / 'a.py')), 'B001') == ['a.py']
