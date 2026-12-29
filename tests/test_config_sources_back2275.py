"""BACK-2275: reveal://config and `reveal dev inspect-config` show the config that was merged.

Before: `reveal://config` listed no project config file (it kept a discovered config only
``if 'path' in cfg``, a key loaded YAML never has), listed REVEAL_* variables the loader never
reads (REVEAL_C905_MAX_DEPTH, REVEAL_M101_THRESHOLD, REVEAL_CONFIG_DEBUG) and left out ones it
does read (REVEAL_RULES_SELECT, REVEAL_IGNORE, REVEAL_BREADCRUMBS); the text view
dropped ``rules.select``. `reveal dev inspect-config` read attributes RevealConfig does not
define, so it always ended with "Using all default settings.".

The variables are declared in one table, ``reveal/utils/env_settings.ENV_VARS``: the guards at the end fail on a
``REVEAL_*`` name read anywhere in ``reveal/`` that the table lacks, on a row nothing reads, and on a new read that
goes round the table (BACK-3265).
"""

import ast
import io
import os
import re
from contextlib import redirect_stdout
from pathlib import Path

import pytest

import reveal.config as config_module
from reveal.config import RevealConfig
from reveal.errors import ConfigValidationError
from reveal.utils import env_settings
from reveal.utils.env_settings import ENV_VARS
from reveal.utils.invocation_log import invocation_warnings, log_scope

from conftest import _run_reveal_direct

_ALL_REVEAL_VARS = re.compile(r'^REVEAL_[A-Z0-9_]+$')


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """A project dir with no user/system/env config leaking in, and fresh config caches."""
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name not in ('REVEAL_DISK_CACHE', 'REVEAL_MAX_WORKERS'):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    project = tmp_path / 'proj'
    project.mkdir()
    monkeypatch.chdir(project)
    RevealConfig.reset_request_cache()
    yield project
    RevealConfig.reset_request_cache()


def _write_project_config(project: Path) -> Path:
    cfg = project / '.reveal.yaml'
    cfg.write_text('root: true\nrules:\n  disable: [E501]\n  select: [E, C]\n', encoding='utf-8')
    return cfg


def _view():
    from reveal.adapters.reveal.config import get_config
    return get_config(Path('.'))


def _reveal_names(tree: ast.AST) -> set:
    """Every string in *tree* that is a whole REVEAL_* name, docstrings left out."""
    docstrings = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body and isinstance(node.body[0], ast.Expr)
    }
    return {
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docstrings and _ALL_REVEAL_VARS.match(node.value)
    }


def test_project_config_file_is_listed(isolated):
    cfg = _write_project_config(isolated)
    view = _view()
    paths = [entry['path'] for entry in view['sources']['project_configs']]
    assert Path(paths[0]).resolve() == cfg.resolve(), paths
    assert view['sources']['project_configs'][0]['root'] is True
    assert view['metadata']['config_files_count'] == 1
    # the file's settings are the ones in effect
    assert view['active_config']['rules']['disable'] == ['E501']


def test_no_config_file_lists_none(isolated):
    """Negative control: an empty project lists no file and counts 0."""
    view = _view()
    assert view['sources']['project_configs'] == []
    assert view['metadata']['config_files_count'] == 0


def test_env_vars_the_loader_reads_are_listed(isolated, monkeypatch):
    monkeypatch.setenv('REVEAL_RULES_SELECT', 'B')
    monkeypatch.setenv('REVEAL_IGNORE', 'vendor/**')
    monkeypatch.setenv('REVEAL_BREADCRUMBS', '0')
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', '20')
    env_vars = _view()['sources']['env_vars']
    assert env_vars == {
        'REVEAL_RULES_SELECT': 'B',
        'REVEAL_IGNORE': 'vendor/**',
        'REVEAL_BREADCRUMBS': '0',
        'REVEAL_C901_THRESHOLD': '20',
    }


def test_env_vars_the_loader_never_reads_are_not_listed_as_config(isolated, monkeypatch):
    for name in ('REVEAL_C905_MAX_DEPTH', 'REVEAL_M101_THRESHOLD', 'REVEAL_CONFIG_DEBUG'):
        monkeypatch.setenv(name, '3')
    assert _view()['sources']['env_vars'] == {}


def test_every_variable_config_py_reads_is_listed_when_set(isolated, monkeypatch, tmp_path):
    """Guard: a REVEAL_* variable the config loader reads but reveal://config leaves out fails."""
    names = {name for name, row in ENV_VARS.items() if row.config_key} | _reveal_names(
        ast.parse(Path(config_module.__file__).read_text(encoding='utf-8')))
    assert 'REVEAL_RULES_DISABLE' in names  # positive control for the scan
    custom = tmp_path / 'custom.yaml'
    custom.write_text('rules:\n  disable: [X1]\n', encoding='utf-8')
    values = {name: '1' for name in names}
    values['REVEAL_CONFIG'] = str(custom)
    values['REVEAL_NO_CONFIG'] = '0'  # '1' would skip the REVEAL_CONFIG file
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    assert set(_view()['sources']['env_vars']) == names


def test_text_view_shows_select_and_the_file(isolated):
    cfg = _write_project_config(isolated)
    out = _run_reveal_direct('reveal://config').stdout
    assert 'Selected: E, C' in out, out
    assert 'Config Files Found: 1' in out, out
    assert cfg.name in out


def _inspect_config():
    from reveal.cli.commands.dev import _run_inspect_config
    buf = io.StringIO()
    with redirect_stdout(buf):
        _run_inspect_config()
    return buf.getvalue()


def test_inspect_config_shows_the_files_settings(isolated):
    cfg = _write_project_config(isolated)
    out = _inspect_config()
    assert 'Using all default settings.' not in out, out
    assert 'E501' in out, out
    assert str(cfg.resolve().name) in out


def test_inspect_config_defaults_when_nothing_applies(isolated, monkeypatch):
    """Negative control: REVEAL_NO_CONFIG=1 skips the project file, so the defaults line stays."""
    _write_project_config(isolated)
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    out = _inspect_config()
    assert 'Using all default settings.' in out, out
    assert 'E501' not in out, out


# --- guards on the one owner (reveal.config._ENV_LAYER / CONFIG_ENV_VARS) -----------------------

# A value per env-layer variable that must change what the env layer produces.
_SAMPLE_VALUES = {
    'REVEAL_RULES_DISABLE': 'E501',
    'REVEAL_RULES_SELECT': 'B',
    'REVEAL_IGNORE': 'vendor/**',
    'REVEAL_C901_THRESHOLD': '20',
    'REVEAL_E501_MAX_LENGTH': '120',
    'REVEAL_BREADCRUMBS': '0',
}


def test_listed_variables_are_exactly_the_ones_config_py_reads():
    """Read but not listed, or listed but not read: config.py names the two selectors, the table's rows with a
    config key are the rest."""
    named = _reveal_names(ast.parse(Path(config_module.__file__).read_text(encoding='utf-8')))
    assert named == {'REVEAL_NO_CONFIG', 'REVEAL_CONFIG'}
    assert set(config_module.CONFIG_ENV_VARS) == named | {n for n, row in ENV_VARS.items() if row.config_key}


def test_every_env_layer_variable_changes_the_config(isolated, monkeypatch):
    """Listed but never read: each env-layer variable, set alone, must change the env layer."""
    layer_names = [row.name for row in config_module._ENV_LAYER]
    assert set(layer_names) == set(_SAMPLE_VALUES), 'add a sample value for a new variable'
    assert RevealConfig._load_from_env() == {}
    for name in layer_names:
        monkeypatch.setenv(name, _SAMPLE_VALUES[name])
        assert RevealConfig._load_from_env() != {}, f'{name} is listed but changes nothing'
        monkeypatch.delenv(name)


def test_source_selectors_change_what_is_read(isolated, monkeypatch, tmp_path):
    """REVEAL_NO_CONFIG and REVEAL_CONFIG are listed; each must change which files are read."""
    _write_project_config(isolated)
    assert _view()['metadata']['config_files_count'] == 1
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    RevealConfig.reset_request_cache()
    assert _view()['metadata']['config_files_count'] == 0
    monkeypatch.delenv('REVEAL_NO_CONFIG')
    custom = tmp_path / 'custom.yaml'
    custom.write_text('rules:\n  disable: [X1]\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_CONFIG', str(custom))
    RevealConfig.reset_request_cache()
    view = _view()
    assert view['sources']['project_configs'] == []
    assert view['active_config']['rules']['disable'] == ['X1']
    assert view['metadata']['config_files_count'] == 1


def test_unread_variables_are_shown_apart(isolated, monkeypatch):
    monkeypatch.setenv('REVEAL_C905_MAX_DEPTH', '3')
    view = _view()
    assert 'REVEAL_C905_MAX_DEPTH' not in view['sources']['env_vars']
    assert view['sources']['other_env_vars']['REVEAL_C905_MAX_DEPTH'] == '3'


def test_sources_layers_in_precedence_order(isolated, monkeypatch):
    """User config then project files furthest to nearest; the view lists project nearest first."""
    xdg = isolated.parent / 'xdg' / 'reveal'
    xdg.mkdir(parents=True)
    (xdg / 'config.yaml').write_text('ignore: [u/]\n', encoding='utf-8')
    (isolated / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    sub = isolated / 'sub'
    sub.mkdir()
    (sub / '.reveal.yaml').write_text('ignore: [s/]\n', encoding='utf-8')
    monkeypatch.chdir(sub)
    RevealConfig.reset_request_cache()
    config = RevealConfig.get()
    assert [(s.layer, s.path.parent.name) for s in config.sources] == [
        ('user', 'reveal'), ('project', 'proj'), ('project', 'sub')]
    view = _view()
    assert [Path(p['path']).parent.name for p in view['sources']['project_configs']] == ['sub', 'proj']
    assert [p['root'] for p in view['sources']['project_configs']] == [False, True]
    assert view['sources']['user_config'].endswith('reveal/config.yaml')


def test_paths_are_posix_whatever_the_os(isolated, monkeypatch):
    """Windows spelling control: every path the view emits is serialized with '/'."""
    from pathlib import PureWindowsPath
    fake = RevealConfig({'rules': {}}, PureWindowsPath('C:\\proj'))  # type: ignore[arg-type]
    fake.sources = [
        config_module.ConfigSource('user', PureWindowsPath('C:\\u\\reveal\\config.yaml')),  # type: ignore[arg-type]
        config_module.ConfigSource('project', PureWindowsPath('C:\\proj\\.reveal.yaml'), True),  # type: ignore[arg-type]
    ]
    fake.load_failures = [('C:\\proj\\sub\\.reveal.yaml', 'ValueError: bad')]
    assert '\\' in str(fake.sources[1].path)  # the spelling a str() would leak
    monkeypatch.setattr(RevealConfig, 'get', classmethod(lambda cls, *a, **k: fake))
    view = _view()
    assert view['metadata']['project_root'] == 'C:/proj'
    assert view['sources']['project_configs'] == [{'path': 'C:/proj/.reveal.yaml', 'root': True}]
    assert view['sources']['user_config'] == 'C:/u/reveal/config.yaml'
    assert view['sources']['load_failures'] == [
        {'path': 'C:/proj/sub/.reveal.yaml', 'reason': 'ValueError: bad'}]


# --- guards on the one table (reveal.utils.env_settings.ENV_VARS) --------------------------------

_PACKAGE = Path(config_module.__file__).parent

# Reads of a declared variable that still call os.environ themselves. The set only shrinks: a new reader uses
# env_on, env_text or read_env_int.
_DIRECT_READS = {
    ('adapters/claude/adapter.py', 'REVEAL_CLAUDE_DIR'),
    ('adapters/claude/adapter.py', 'REVEAL_CLAUDE_HOME'),
    ('adapters/claude/adapter.py', 'REVEAL_CLAUDE_JSON'),
    ('adapters/claude/adapter.py', 'REVEAL_SESSIONS_DIR'),
    ('adapters/claude/handlers/system.py', 'REVEAL_CLAUDE_DIR'),
    ('adapters/claude/handlers/system.py', 'REVEAL_CLAUDE_HOME'),
    ('adapters/claude/handlers/system.py', 'REVEAL_CLAUDE_JSON'),
    ('adapters/claude/handlers/system.py', 'REVEAL_SESSIONS_DIR'),
    ('adapters/codex/adapter.py', 'REVEAL_CODEX_DB'),
    ('adapters/codex/adapter.py', 'REVEAL_CODEX_HOME'),
    ('cli/routing/uri.py', 'REVEAL_CLAUDE_BASE_PATH'),
    ('rules/validation/V032.py', 'REVEAL_RELEASE_GAP_DAYS'),
    ('rules/validation/utils.py', 'REVEAL_DEV_ROOT'),
    ('utils/plugin_trust.py', 'REVEAL_TRUST_PROJECT_PLUGINS'),
}


def _environment_key(node: ast.AST):
    """The key expression when *node* reads one variable: ``os.environ.get(K)``, ``os.getenv(K)``, ``os.environ[K]``."""
    if isinstance(node, ast.Call) and node.args:
        if ast.unparse(node.func) in ('os.environ.get', 'os.getenv', 'environ.get', 'getenv', 'os.environ.pop'):
            return node.args[0]
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and ast.unparse(node.value) in ('os.environ', 'environ'):
        return node.slice
    return None


def _direct_reads(tree: ast.AST, constants: dict) -> set:
    """The REVEAL_* names *tree* reads from the environment itself; a key that is neither a string nor a known
    module constant comes back as its source text, so a computed name cannot hide a read."""
    found = set()
    for node in ast.walk(tree):
        key = _environment_key(node)
        if key is None:
            continue
        spelled = ast.unparse(key)
        name = key.value if isinstance(key, ast.Constant) else constants.get(spelled.rsplit('.', 1)[-1], spelled)
        if name.startswith('REVEAL_') or not isinstance(key, ast.Constant):
            found.add(name)
    return found


def _named_constants(tree: ast.AST) -> dict:
    """``NAME = 'REVEAL_X'`` assignments of a module."""
    return {
        target.id: node.value.value for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str) and _ALL_REVEAL_VARS.match(node.value.value)
        for target in node.targets if isinstance(target, ast.Name)
    }


@pytest.fixture(scope='module')
def package_trees():
    """{path in the package: its syntax tree}, without the table itself."""
    table = Path(env_settings.__file__)
    return {
        path.relative_to(_PACKAGE).as_posix(): ast.parse(path.read_text(encoding='utf-8'))
        for path in sorted(_PACKAGE.rglob('*.py')) if path != table
    }


def test_every_variable_named_in_the_package_is_declared(package_trees):
    undeclared = {(where, name) for where, tree in package_trees.items() for name in _reveal_names(tree)
                  if name not in ENV_VARS}
    assert undeclared == set(), 'declare it in reveal/utils/env_settings.py'


def test_the_guide_lists_every_switch_and_its_words():
    """The on/off words are said once, for all of them (tests/test_env_switches_back3265.py runs them)."""
    guide = (_PACKAGE / 'docs' / 'guides' / 'CONFIGURATION_GUIDE.md').read_text(encoding='utf-8')
    section = guide.partition('### On/Off Variables')[2].partition('\n### ')[0]
    listed = set(re.findall(r'^\| `(REVEAL_\w+)`', section, flags=re.MULTILINE))
    assert listed == {name for name, row in ENV_VARS.items() if row.kind == 'switch'}
    assert all(f'`{word}`' in section for word in env_settings.ON_WORDS + env_settings.OFF_WORDS)


def test_every_declared_variable_is_read(package_trees):
    named = set().union(*(_reveal_names(tree) for tree in package_trees.values()))
    unread = {name for name, row in ENV_VARS.items() if name not in named and not row.config_key}
    assert unread == set(), 'a row nothing reads'


def test_no_read_goes_round_the_table(package_trees):
    constants = {}
    for tree in package_trees.values():
        constants.update(_named_constants(tree))
    found = {(where, name) for where, tree in package_trees.items() for name in _direct_reads(tree, constants)}
    assert found == _DIRECT_READS, 'read it with env_on, env_text or read_env_int'


@pytest.mark.parametrize('source, expected', [
    ("import os\nos.environ.get('REVEAL_NEW')", {'REVEAL_NEW'}),
    ("import os\nos.getenv('REVEAL_NEW', '1')", {'REVEAL_NEW'}),
    ("import os\nos.environ['REVEAL_NEW']", {'REVEAL_NEW'}),
    ("import os\nKEY = 'REVEAL_NEW'\nos.getenv(KEY)", {'REVEAL_NEW'}),
    ("import os\nos.getenv('REVEAL_' + 'NEW')", {"'REVEAL_' + 'NEW'"}),
    ("import os\nos.getenv('HOME')", set()),
    ("import os\nos.environ['REVEAL_NEW'] = '1'", set()),  # set, not read
])
def test_the_scan_sees_each_way_to_read(source, expected):
    """Control for the scan above."""
    tree = ast.parse(source)
    assert _direct_reads(tree, _named_constants(tree)) == expected


@pytest.mark.parametrize('name', [name for name, row in ENV_VARS.items() if row.kind == 'integer'])
def test_a_bad_integer_does_what_its_row_says(isolated, monkeypatch, name):
    row = ENV_VARS[name]
    monkeypatch.setenv(name, 'abc')
    if row.bad_value == env_settings.FAILS:
        with pytest.raises(ConfigValidationError, match=name):
            RevealConfig.get().require(row.config_key[0])
        return
    if row.bad_value == env_settings.SILENT:
        assert (name, row.default) == ('REVEAL_RELEASE_GAP_DAYS', 3)  # V032 reads it itself
        from reveal.rules.validation.V032 import V032
        assert V032()._threshold_days() == 3
        return
    assert row.bad_value == env_settings.WARNS
    with log_scope(to_stderr=False):
        assert env_settings.read_env_int(name, 7) == 7
        used = 'its default' if row.default is None else 'default 7'  # a reader's own default is not named (BACK-3505)
        assert [entry['message'] for entry in invocation_warnings()] == [
            f"{name}='abc' is not an integer; using {used}"]


@pytest.mark.parametrize('kind', ['path', 'word', 'roots', 'number'])
def test_a_row_the_loader_cannot_read_cannot_be_declared(kind):
    """The env layer sent every kind it did not know to the integer parser, so a path in it was "not an integer"."""
    from reveal.utils.env_settings import UNCHECKED, EnvVar
    with pytest.raises(ValueError, match=kind):
        EnvVar('REVEAL_X', kind, None, UNCHECKED, config_key=('display', 'x'))
    if kind != 'number':
        assert EnvVar('REVEAL_X', kind, None, UNCHECKED).kind == kind  # outside the layer it is a kind
