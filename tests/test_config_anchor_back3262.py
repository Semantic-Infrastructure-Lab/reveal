"""BACK-3262, ruling R10 (Scott, 2026-12-28): with neither ``root: true`` nor git, patterns anchor at the topmost config file read.

``overrides: [{files: "src/tests/**", ...}]`` matched nothing in a project that had only its config file: each file's own folder was
taken for the project root, so ``reveal check .`` ignored the override without a word.
"""
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f():\n    try:\n        return 1\n    except:\n        return 2\n'
YAML = 'overrides:\n  - files: "src/tests/**"\n    rules: {disable: [B001]}\n'
TOML = '[tool.reveal]\noverrides = [{files = "src/tests/**", rules = {disable = ["B001"]}}]\n'
SOURCES = {'.reveal.yaml': YAML, 'pyproject.toml': TOML, 'REVEAL_CONFIG': YAML}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """``outer/proj``, no git and no config; the run starts in its ``src``."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    proj = tmp_path / 'outer' / 'proj'
    (proj / 'src' / 'tests').mkdir(parents=True)
    for rel in ('src/app.py', 'src/tests/a.py'):
        (proj / rel).write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.chdir(proj / 'src')
    return proj


def _declare(proj, monkeypatch, source, text=None):
    path = proj / ('ci.yaml' if source == 'REVEAL_CONFIG' else source)
    path.write_text(text or SOURCES[source], encoding='utf-8')
    if source == 'REVEAL_CONFIG':
        monkeypatch.setenv('REVEAL_CONFIG', str(path))


def _json(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
    return json.loads(run.stdout)


def _root():
    return _json('reveal://config')['metadata']['project_root']


def _found(*argv):
    """The names of the files a check finds B001 in."""
    answer = _json('check', *argv)
    return sorted(part['file'].rpartition('/')[2] for part in answer['files']
                  for finding in part['detections'] if finding['rule_code'] == 'B001')


def _answers():
    """The project root, and where B001 is found: in each file alone, then in the folder."""
    return _root(), _found('tests/a.py'), _found('app.py'), _found('..')


@pytest.mark.parametrize('source', sorted(SOURCES))
def test_patterns_anchor_at_the_config_files_folder(proj, monkeypatch, source):
    _declare(proj, monkeypatch, source)
    assert _answers() == (proj.resolve().as_posix(), [], ['app.py'], ['app.py'])


@pytest.mark.parametrize('source', ['.reveal.yaml', 'pyproject.toml'])
def test_the_topmost_file_read_is_the_anchor(proj, monkeypatch, source):
    _declare(proj, monkeypatch, source)
    (proj / 'src' / '.reveal.yaml').write_text('ignore: []\n', encoding='utf-8')
    assert _answers() == (proj.resolve().as_posix(), [], ['app.py'], ['app.py'])


def test_ignore_patterns_anchor_there_too(proj, monkeypatch):
    _declare(proj, monkeypatch, '.reveal.yaml', 'ignore: ["/src/tests/"]\n')
    assert _found('.') == ['app.py']


# --- controls: what does not move -------------------------------------------------------------------------------

@pytest.mark.parametrize('source', ['.reveal.yaml', 'pyproject.toml'])
def test_a_declared_root_wins_over_a_file_above_it(proj, monkeypatch, source):
    text = 'root: true\n' + YAML if source == '.reveal.yaml' else TOML.replace(']\n', ']\nroot = true\n', 1)
    _declare(proj, monkeypatch, source, text)
    (proj.parent / '.reveal.yaml').write_text('ignore: []\n', encoding='utf-8')
    assert _answers() == (proj.resolve().as_posix(), [], ['app.py'], ['app.py'])


def test_the_git_root_wins_over_a_file_above_it(proj, monkeypatch):
    (proj / '.git').mkdir()
    _declare(proj, monkeypatch, '.reveal.yaml')
    (proj.parent / '.reveal.yaml').write_text('ignore: []\n', encoding='utf-8')
    assert _answers() == (proj.resolve().as_posix(), [], ['app.py'], ['app.py'])


@pytest.mark.parametrize('source', ['none', 'user', 'a selected file elsewhere', 'a file under REVEAL_NO_CONFIG', 'pyproject.toml without a table'])
def test_no_file_of_the_projects_own_leaves_the_folder_asked_about(proj, monkeypatch, tmp_path, source):
    if source == 'user':
        (tmp_path / 'xdg' / 'reveal').mkdir(parents=True)
        (tmp_path / 'xdg' / 'reveal' / 'config.yaml').write_text(YAML, encoding='utf-8')
    elif source == 'a selected file elsewhere':
        (tmp_path / 'ci').mkdir()
        (tmp_path / 'ci' / 'ci.yaml').write_text(YAML, encoding='utf-8')
        monkeypatch.setenv('REVEAL_CONFIG', str(tmp_path / 'ci' / 'ci.yaml'))
    elif source == 'a file under REVEAL_NO_CONFIG':
        _declare(proj, monkeypatch, '.reveal.yaml')
        monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    elif source != 'none':
        (proj / 'pyproject.toml').write_text('[project]\nname = "x"\n', encoding='utf-8')
    # The folder above is matched from itself, so a pattern that is read finds ``src/tests`` there.
    in_the_folder_above = ['app.py'] if source in ('user', 'a selected file elsewhere') else ['a.py', 'app.py']
    assert _answers() == ((proj / 'src').resolve().as_posix(), ['a.py'], ['app.py'], in_the_folder_above)


def test_a_file_in_the_home_folder_does_not_make_it_a_project(proj, monkeypatch):
    """No other rule makes the home folder, the temp folder or ``/`` a project root; the project's own file is the anchor."""
    monkeypatch.setenv('HOME', str(proj.parent))
    monkeypatch.setenv('USERPROFILE', str(proj.parent))
    (proj.parent / '.reveal.yaml').write_text('ignore: []\n', encoding='utf-8')
    _declare(proj, monkeypatch, '.reveal.yaml')
    assert _root() == proj.resolve().as_posix()
