"""BACK-2944: the caveats depends:// and deps:// put beside an import-graph answer reach imports too.

``reveal imports`` replaces both at the cut, so a caveat only they print is lost there.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

REGIME = 'by naming convention, not require/import'
DENSITY = 'Ruby files scanned declare any'
UNRESOLVED = 'did not resolve to a file'
INFERRED = "project boundary"
SWIFT = "module-level"


def _write(root: Path, files: dict) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


def _text(*args) -> str:
    return _run_reveal_direct('imports', *args).stdout


def _warnings(*args) -> list:
    document = json.loads(_run_reveal_direct('imports', *args, '--format', 'json').stdout)
    return [w['message'] for w in document['meta']['warnings']]


@pytest.fixture
def rails(tmp_path):
    return _write(tmp_path, {
        'Gemfile': "gem 'rails'\n",
        'app/models/user.rb': "require 'json'\nclass User; end\n",
        'app/models/post.rb': "class Post; def a; User.new; end; end\n",
    })


@pytest.fixture
def zeitwerk(tmp_path):
    files = {f'app/models/m{i}.rb': f"class M{i}; def a; User; end; end\n" for i in range(25)}
    files['app/models/user.rb'] = "class User; end\n"
    files['Gemfile'] = "source 'https://rubygems.org'\n"
    return _write(tmp_path, files)


@pytest.fixture
def unresolved(tmp_path):
    return _write(tmp_path, {
        'pyproject.toml': '', 'pkg/__init__.py': '', 'pkg/lonely.py': 'X = 1\n',
        'pkg/used.py': 'Y = 1\n',
        'pkg/user.py': 'from pkg.used import Y\nfrom pkg.nothere.deeper import z\n',
    })


RAILS_VIEWS = [[], ['--external'], ['--unused'], ['--circular'], ['--violations'], ['--components'],
               ['--entrypoints'], ['--sort=-fan-in'], ['--importers']]


@pytest.mark.parametrize('flags', RAILS_VIEWS, ids=lambda f: ' '.join(f) or 'summary')
def test_every_view_states_the_autoload_regime_once(rails, flags):
    assert _text(str(rails), *flags).count(REGIME) == 1
    assert sum(REGIME in message for message in _warnings(str(rails), *flags)) == 1


def test_file_importers_states_the_autoload_regime(rails):
    assert _text(str(rails / 'app/models/user.rb'), '--importers').count(REGIME) == 1


def test_importers_states_low_require_density(zeitwerk):
    target = str(zeitwerk / 'app/models/user.rb')
    assert DENSITY in _text(target, '--importers')
    assert any(DENSITY in message for message in _warnings(target, '--importers'))


def test_a_zero_with_an_unresolved_in_project_import_is_not_flat(unresolved):
    target = str(unresolved / 'pkg/lonely.py')
    text = _text(target, '--importers')
    assert UNRESOLVED in text and 'pkg.nothere.deeper' in text
    assert 'No importers found.' not in text
    assert any(UNRESOLVED in message for message in _warnings(target, '--importers'))
    # Not lost evidence: the answer stays exit 0, as depends:// answered it.
    assert _run_reveal_direct('imports', target, '--importers').returncode == 0


def test_the_answer_survives_a_warm_graph_cache(unresolved):
    target = str(unresolved / 'pkg/lonely.py')
    assert _text(target, '--importers') == _text(target, '--importers')
    assert UNRESOLVED in _text(target, '--importers')


def test_a_found_importer_does_not_carry_the_unresolved_caveat(unresolved):
    text = _text(str(unresolved / 'pkg/used.py'), '--importers')
    assert 'user.py' in text and UNRESOLVED not in text


def test_importers_without_a_project_marker_says_so(tmp_path):
    _write(tmp_path, {'lonely.py': 'X = 1\n'})
    assert INFERRED in _text(str(tmp_path / 'lonely.py'), '--importers')


def test_swift_importers_says_the_list_is_module_level(tmp_path):
    _write(tmp_path, {'Package.swift': '', 'Sources/A/T.swift': 'struct T {}\n'})
    assert SWIFT in _text(str(tmp_path / 'Sources/A/T.swift'), '--importers')


def test_a_clean_python_project_carries_none_of_them(tmp_path):
    _write(tmp_path, {'pyproject.toml': '', 'pkg/__init__.py': '', 'pkg/a.py': 'import os\n'})
    for flags in (['--importers'], ['--sort=-fan-in'], []):
        assert _warnings(str(tmp_path), *flags) == []


@pytest.mark.parametrize('flags', [['--importers'], ['--external'], ['--sort=-fan-in'], ['--components']],
                         ids=' '.join)
def test_an_empty_answer_from_a_partial_scan_says_incomplete(tmp_path, flags):
    _write(tmp_path, {'pyproject.toml': '', 'pkg/broken.py': 'def (:\n  import\n'})
    answer = _run_reveal_direct('imports', str(tmp_path), *flags)
    assert answer.returncode == 3
    if 'observed' not in answer.stdout:
        # Only a view whose answer is empty has a zero to qualify.
        assert not any(flat in answer.stdout for flat in (
            'No module under this path has an importer.', 'No unresolved or stdlib imports found.',
            'No import data found.', 'No components found.'))
