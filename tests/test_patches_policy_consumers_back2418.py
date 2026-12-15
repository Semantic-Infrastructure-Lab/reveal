"""Independent public-consumer controls for contextual suite selection."""
import json
from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from reveal.api import query
from reveal.config import RevealConfig
from reveal.errors import ConfigLoadError as ConfigFailure, RequestValidationError


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def _patch(name):
    return f'from unittest.mock import patch\ndef setup():\n    patch("{name}")\n'


def _policy(root, paths):
    return _write(root / '.reveal.yaml', 'test_layout:\n  additional_paths: ' + json.dumps(paths) + '\n')


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    monkeypatch.setattr(RevealConfig, '_get_user_config_path', staticmethod(lambda: tmp_path / 'absent-user.yaml'))
    # An inherited tests/ ancestor must not turn this entire checkout into a suite.
    root = tmp_path / 'tests' / 'checkout'
    _write(root / 'pyproject.toml', '[project]\nname="suite-consumer"\n')
    _write(root / 'src' / 'app.py', 'def target():\n    return open("data.txt").read()\n')
    _write(root / 'suite' / 'helper.py', _patch('app.target'))
    _write(root / 'suite' / 'helper.ts', 'vi.mock("remote");\n')
    _write(root / 'suite' / 'unit.test.ts', 'vi.mock("remote.test");\n')
    _write(root / 'tests' / 'support.py', _patch('app.target'))
    _write(root / 'suiteish' / 'plain.py', _patch('decoy.target'))
    _write(root / 'other' / 'plain.py', _patch('other.target'))
    _policy(root, ['suite'])
    return root.resolve()


def _keywords(extra):
    """The pressure view with every row kept: minimums of 1 and the unresolved targets."""
    return {'view': 'pressure', 'where': ['patches>=1', 'categories>=1'], 'include_unresolved': True, **extra}


def _pressure(root, **extra):
    return query('patches', str(root), **_keywords(extra))


def _argv(root, *flags):
    return ['patches', str(root), '--view', 'pressure', '--where', 'patches>=1', '--where', 'categories>=1',
            '--include-unresolved', *flags]


def _raw(root, **keywords):
    return query('patches', str(root), **keywords)


def _pressure_uri(root, scheme='patches', extra=''):
    controls = 'min_patches=1&min_categories=1&include_unresolved=true'
    if scheme == 'patches':
        controls = 'view=pressure&' + controls
    return f'{scheme}://{root}?{controls}' + ('&' + extra if extra else '')


def _facts(answer):
    return {key: answer[key] for key in ('type', 'summary', 'test_paths', 'test_scope', 'patch_hotspots', 'boundary_hotspots')}


def test_raw_membership_is_hand_labelled_and_cuts_do_not_change_observations(project):
    answer = _raw(project, limit=1)
    names = {Path(use['test_file']).relative_to(project).as_posix() for use in answer['uses']}
    assert names == {'suite/helper.py', 'suite/helper.ts', 'suite/unit.test.ts', 'tests/support.py'}
    assert answer['total_uses'] == answer['test_scope']['files_scanned'] == 4
    assert answer['total_targets'] == 3
    assert len(answer['groups']) == 1
    assert any(w['type'] == 'truncated' for w in answer['meta']['warnings'])
    assert answer['test_scope']['additional_paths'] == ['suite']
    assert answer['test_scope']['source'] == 'project'
    assert answer['test_scope']['include_anchor_name'] is False


def test_pressure_child_adds_declared_suite_without_expanding_boundary_population(project):
    answer = _pressure(project / 'src')
    assert answer['summary']['total_patch_uses'] == 4
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['files_scanned'] == 4
    assert {row['key'] for row in answer['patch_hotspots']} == {'app.target', 'remote', 'remote.test'}
    assert [(row['function'], row['categories']) for row in answer['boundary_hotspots']] == [('target', ['filesystem'])]
    root = _pressure(project)
    # Existing profiles include suite/support functions as well as source functions.
    assert root['summary']['total_boundary_profiles'] == 5
    cut = _pressure(project / 'src', limit=1)
    assert cut['summary']['total_patch_uses'] == 4
    assert cut['test_scope']['files_scanned'] == 4
    assert len(cut['patch_hotspots']) == 1
    assert any(w['type'] == 'truncated' for w in cut['meta']['warnings'])


def test_raw_narrowing_uses_project_context_and_does_not_expand_to_declared_siblings(project):
    assert _raw(project / "suite")['total_uses'] == 3
    # Nothing to scan there: the declined answer, as the CLI and the noun form give it (BACK-2789).
    assert _raw(project / "src")['applicable'] is False
    assert _raw(project / "other" / "plain.py")['applicable'] is False
    # A selected test directory remains selected when narrowed below its own name.
    nested = _write(project / 'tests' / 'nested' / 'helper.py', _patch('nested.target'))
    assert _raw(nested.parent)['total_uses'] == 1


def test_pressure_file_keeps_existing_parent_scope_and_adds_declared_roots(project):
    answer = _pressure(project / 'src' / 'app.py')
    # Existing file targets scan their parent but do not search its conventional siblings.
    assert answer['summary']['total_patch_uses'] == 3
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['files_scanned'] == 3


def test_file_selectors_are_literal_and_support_non_test_named_typescript(project):
    _policy(project, ['suite/helper.ts', 'missing.py'])
    raw = _raw(project)
    assert raw['total_uses'] == raw['test_scope']['files_scanned'] == 3
    assert _raw(project / "suite" / "helper.ts")['total_uses'] == 1
    assert {row['key'] for row in _pressure(project / 'src')['patch_hotspots']} == {'app.target', 'remote'}
    assert raw['test_scope']['additional_paths'] == ['missing.py', 'suite/helper.ts']


def test_whole_project_selector_is_disclosed_and_deduplicates_overlapping_roots(project):
    _policy(project, ['.', 'suite', 'missing'])
    answer = _pressure(project / 'src')
    assert answer['summary']['total_patch_uses'] == 6
    assert answer['test_scope']['files_scanned'] == 7
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['whole_scope'] is True
    text = run(*_argv(project / 'src'))
    assert text.returncode == 0, text.stderr
    assert 'WHOLE SCOPE selected by explicit .' in text.stdout


def test_trusted_external_roots_override_policy_with_existing_python_and_ts_meaning(project, tmp_path):
    external = tmp_path / 'external'
    _write(external / 'helper.py', _patch('external.target'))
    _write(external / 'helper.ts', 'vi.mock("ignored");\n')
    _write(external / 'named.test.ts', 'vi.mock("external.ts");\n')
    _policy(project, ['../invalid'])
    argv = _argv(project / 'src', '--test-paths', str(external))
    answer = _pressure(project / 'src', test_paths=[str(external)])
    assert answer['summary']['total_patch_uses'] == answer['test_scope']['files_scanned'] == 2
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['rule'] == 'test-paths'
    assert {row['key'] for row in answer['patch_hotspots']} == {'external.target', 'external.ts'}
    cli = run(*argv, '--format', 'json')
    assert cli.returncode == 0, cli.stderr
    assert _facts(json.loads(cli.stdout)) == _facts(answer)
    text = run(*argv)
    assert text.returncode == 0, text.stderr
    scope_line = next(line for line in text.stdout.split('\n') if line.startswith('Test scope:'))
    assert scope_line == 'Test scope: test-paths (2 test files scanned)'


def test_child_root_order_and_new_requests_see_policy_edits_without_mutating_old_answers(project):
    child = _pressure(project / 'src')
    retained = json.loads(json.dumps(child))
    assert _pressure(project)['summary']['total_patch_uses'] == 4
    _policy(project, [])
    changed = _pressure(project / 'src')
    assert changed['summary']['total_patch_uses'] == 1
    assert changed['test_scope']['additional_paths'] == []
    assert child == retained
    _policy(project, ['suite'])
    assert _pressure(project / 'src')['summary']['total_patch_uses'] == 4


@pytest.mark.parametrize('columns', ['40', '80'])
def test_an_explicit_suite_does_not_excuse_a_missing_selected_config(project, tmp_path, monkeypatch, columns):
    """An explicit ``tests=`` suite once bypassed the missing selected config (BACK-2418). The selected file
    also sets what the walk ignores, so a missing one is an invalid request on every noun, explicit suite
    or not (COMMAND_MODEL "Configuration failures", Scott 2026-11-17, BACK-2677): exit 2 on the CLI, the
    library raises, and MCP answers one error block naming the file."""
    pytest.importorskip('mcp')
    from reveal.errors import ConfigValidationError
    from test_mcp_expected_errors_back1992 import _run, _text
    monkeypatch.setenv('COLUMNS', columns)
    monkeypatch.setenv('REVEAL_CONFIG', str(tmp_path / 'missing-policy.yaml'))
    suite = str(project / 'suite')
    argv = _argv(project / 'src', '--test-paths', suite)
    with pytest.raises(ConfigValidationError, match='missing-policy.yaml'):
        _pressure(project / 'src', test_paths=[suite])
    cli = run(*argv, '--format', 'json')
    assert cli.returncode == 2, cli.stderr
    assert 'missing-policy.yaml' in json.loads(cli.stdout)['error']

    async def scenario(session):
        result = await session.call_tool('reveal_run', {'args': [*argv, '--format', 'json', '--provenance']})
        assert result.is_error and len(result.content) == 1, [block.text for block in result.content]
        assert 'REVEAL_CONFIG names' in _text(result) and 'missing-policy.yaml' in _text(result)

    _run(project, scenario)


def test_lost_default_suite_is_incomplete_and_healthy_empty_remains_distinct(project, tmp_path, monkeypatch):
    import reveal.testability.patches as scanner
    _policy(project, [])

    def denied(path, *, on_error=None, **kwargs):
        if on_error is not None:
            on_error(PermissionError(13, 'synthetic directory denial', str(path)))
        return iter(())

    with monkeypatch.context() as failure:
        failure.setattr(scanner, '_walk_code_files', denied)
        answer = _pressure(project / 'src')
        assert answer['summary']['total_patch_uses'] == 0
        assert answer['summary']['total_boundary_profiles'] == 1
        assert any(w['type'] == 'analysis_incomplete' for w in answer['meta']['warnings'])
        cli = run(*_argv(project / 'src'), '--format', 'json')
        assert cli.returncode == 3, cli.stderr
    assert _pressure(project / 'src')['summary']['total_patch_uses'] == 1
    empty = tmp_path / 'empty-suite'
    empty.mkdir()
    explicit = _pressure(project / 'src', test_paths=[str(empty)])
    assert explicit['summary']['total_patch_uses'] == 0
    assert explicit['summary']['total_boundary_profiles'] == 1
    bare = tmp_path / 'empty-project'
    _write(bare / 'pyproject.toml', '[project]\nname="empty"\n')
    (bare / 'src').mkdir()
    assert _pressure(bare / 'src')['applicable'] is False  # declined, not raised (BACK-2789)


def test_existing_outside_project_sibling_uses_conventions_without_its_invalid_policy(project):
    outside = project.parent / 'tests'
    _write(outside / 'helper.py', _patch('outside.target'))
    _policy(outside, ['../invalid'])
    answer = _pressure(project)
    assert answer['summary']['total_patch_uses'] == 5
    assert answer['summary']['total_boundary_profiles'] == 5
    assert any(row['key'] == 'outside.target' for row in answer['patch_hotspots'])
    assert 'outside_anchor_roots' in answer['test_scope']
    text = run(*_argv(project))
    assert text.returncode == 0, text.stderr
    assert 'outside-anchor' in text.stdout
    assert str(len(answer['test_scope']['outside_anchor_roots'])) in text.stdout


def test_alias_selector_does_not_relabel_physical_target(project):
    alias = project / 'alias'
    try:
        alias.symlink_to(project / 'other', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('directory symlinks unavailable')
    _policy(project, ['alias'])
    raw = _raw(project)
    assert raw['total_uses'] == 2  # the root walk does not follow the alias
    pressure = _pressure(project / 'src')
    assert pressure['summary']['total_patch_uses'] == 2  # sibling tests plus explicit alias root
    files = [name for row in pressure['patch_hotspots'] for name in row['test_files']]
    assert any(Path(name).parent.name == 'alias' for name in files)
    assert not any(Path(name).parent.name == 'other' for name in files)


def test_nested_project_and_explicit_root_marker_choose_one_policy(project):
    nested = project / 'nested'
    _write(nested / 'pyproject.toml', '[project]\nname="nested-suite"\n')
    _write(nested / 'custom' / 'helper.py', _patch('nested.target'))
    _write(nested / 'other' / 'helper.py', _patch('nested.other'))
    _policy(nested, ['other'])
    _policy(project, ['nested/custom'])
    answer = _pressure(nested)
    assert {row['key'] for row in answer['patch_hotspots']} == {'nested.other', 'app.target'}
    _write(project / '.reveal.yaml', 'root: true\ntest_layout:\n  additional_paths: [nested/custom]\n')
    answer = _pressure(nested)
    assert {row['key'] for row in answer['patch_hotspots']} == {'nested.target', 'app.target'}
    assert answer['test_scope']['additional_paths'] == ['nested/custom']


def test_markerless_fallback_keeps_suite_name_and_discloses_unknown_project(tmp_path, monkeypatch):
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    suite = tmp_path / 'tests'
    _write(suite / 'helper.py', _patch('fallback.target'))
    answer = _raw(suite)
    assert answer['total_uses'] == 1
    assert answer['test_scope']['source'] == 'scan_root_fallback'
    assert answer['test_scope']['include_anchor_name'] is True


@pytest.mark.parametrize('view', ['raw', 'pressure'])
def test_actual_text_names_default_policy_basis_and_anchor(project, view):
    answer = _raw(project) if view == 'raw' else _pressure(project / 'src')
    text = run(*(['patches', str(project)] if view == 'raw' else _argv(project / 'src')))
    assert text.returncode == 0, text.stderr
    scope = answer['test_scope']
    assert scope['basis'] in text.stdout
    assert 'anchor' in text.stdout.lower()
    assert scope['anchor'] in text.stdout


@pytest.mark.parametrize('contents,error,exit_code', [
    ('test_layout: {additional_paths: [../bad]}\n', RequestValidationError, 2),
    ('test_layout: [\n', ConfigFailure, 3),
])
def test_selected_policy_failures_keep_cli_and_api_outcomes(project, contents, error, exit_code):
    _write(project / '.reveal.yaml', contents)
    for ask, argv in ((lambda: _raw(project), ['patches', str(project)]),
                      (lambda: _pressure(project / 'src'), _argv(project / 'src'))):
        with pytest.raises(error):
            ask()
        cli = run(*argv, '--format', 'json')
        assert cli.returncode == exit_code, cli.stderr


def test_registered_sdk_matches_cli_api_and_refreshes_policy_in_one_session(project):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text

    expected = _pressure(project / 'src')
    argv = _argv(project / 'src', '--format', 'json')
    cli = run(*argv)
    assert cli.returncode == 0, cli.stderr
    assert _facts(json.loads(cli.stdout)) == _facts(expected)

    async def scenario(session):
        call = {'args': [*argv, '--provenance']}
        result = await session.call_tool('reveal_run', call)
        assert not result.is_error, _text(result)
        assert _facts(json.loads(_text(result))) == _facts(expected)
        _policy(project, [])
        result = await session.call_tool('reveal_run', call)
        assert not result.is_error, _text(result)
        assert json.loads(_text(result))['summary']['total_patch_uses'] == 1
        _policy(project, ['../invalid'])
        rejected = await session.call_tool('reveal_run', call)
        assert rejected.is_error and 'test_layout' in _text(rejected)

    _run(project, scenario)


# --- the URI, query-string and testability:// spellings of the same controls, until the cut -----------------------

@pytest.mark.until_cut
def test_uri_raw_membership_is_hand_labelled_and_cuts_do_not_change_observations(project):
    answer = query(f'patches://{project}?limit=1')
    names = {Path(use['test_file']).relative_to(project).as_posix() for use in answer['uses']}
    assert names == {'suite/helper.py', 'suite/helper.ts', 'suite/unit.test.ts', 'tests/support.py'}
    assert answer['total_uses'] == answer['test_scope']['files_scanned'] == 4
    assert answer['total_targets'] == 3
    assert len(answer['groups']) == 1
    assert any(w['type'] == 'truncated' for w in answer['meta']['warnings'])
    assert answer['test_scope']['additional_paths'] == ['suite']
    assert answer['test_scope']['source'] == 'project'
    assert answer['test_scope']['include_anchor_name'] is False


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['patches', 'testability'])
def test_uri_pressure_child_adds_declared_suite_without_expanding_boundary_population(project, scheme):
    answer = query(_pressure_uri(project / 'src', scheme))
    assert answer['summary']['total_patch_uses'] == 4
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['files_scanned'] == 4
    assert {row['key'] for row in answer['patch_hotspots']} == {'app.target', 'remote', 'remote.test'}
    assert [(row['function'], row['categories']) for row in answer['boundary_hotspots']] == [('target', ['filesystem'])]
    root = query(_pressure_uri(project, scheme))
    # Existing profiles include suite/support functions as well as source functions.
    assert root['summary']['total_boundary_profiles'] == 5
    cut = query(_pressure_uri(project / 'src', scheme, 'top=1'))
    assert cut['summary']['total_patch_uses'] == 4
    assert cut['test_scope']['files_scanned'] == 4
    assert len(cut['patch_hotspots']) == 1
    assert any(w['type'] == 'truncated' for w in cut['meta']['warnings'])


@pytest.mark.until_cut
def test_uri_raw_narrowing_uses_project_context_and_does_not_expand_to_declared_siblings(project):
    assert query(f'patches://{project / "suite"}')['total_uses'] == 3
    # Nothing to scan there: the declined answer, as the CLI and the noun form give it (BACK-2789).
    assert query(f'patches://{project / "src"}')['applicable'] is False
    assert query(f'patches://{project / "other" / "plain.py"}')['applicable'] is False
    # A selected test directory remains selected when narrowed below its own name.
    nested = _write(project / 'tests' / 'nested' / 'helper.py', _patch('nested.target'))
    assert query(f'patches://{nested.parent}')['total_uses'] == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['patches', 'testability'])
def test_uri_pressure_file_keeps_existing_parent_scope_and_adds_declared_roots(project, scheme):
    answer = query(_pressure_uri(project / 'src' / 'app.py', scheme))
    # Existing file targets scan their parent but do not search its conventional siblings.
    assert answer['summary']['total_patch_uses'] == 3
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['files_scanned'] == 3


@pytest.mark.until_cut
def test_uri_file_selectors_are_literal_and_support_non_test_named_typescript(project):
    _policy(project, ['suite/helper.ts', 'missing.py'])
    raw = query(f'patches://{project}')
    assert raw['total_uses'] == raw['test_scope']['files_scanned'] == 3
    assert query(f'patches://{project / "suite" / "helper.ts"}')['total_uses'] == 1
    assert {row['key'] for row in query(_pressure_uri(project / 'src'))['patch_hotspots']} == {'app.target', 'remote'}
    assert raw['test_scope']['additional_paths'] == ['missing.py', 'suite/helper.ts']


@pytest.mark.until_cut
def test_uri_whole_project_selector_is_disclosed_and_deduplicates_overlapping_roots(project):
    _policy(project, ['.', 'suite', 'missing'])
    answer = query(_pressure_uri(project / 'src'))
    assert answer['summary']['total_patch_uses'] == 6
    assert answer['test_scope']['files_scanned'] == 7
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['whole_scope'] is True
    text = run(_pressure_uri(project / 'src'))
    assert text.returncode == 0, text.stderr
    assert 'WHOLE SCOPE selected by explicit .' in text.stdout


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['patches', 'testability'])
def test_uri_trusted_external_roots_override_policy_with_existing_python_and_ts_meaning(project, tmp_path, scheme):
    external = tmp_path / 'external'
    _write(external / 'helper.py', _patch('external.target'))
    _write(external / 'helper.ts', 'vi.mock("ignored");\n')
    _write(external / 'named.test.ts', 'vi.mock("external.ts");\n')
    _policy(project, ['../invalid'])
    uri = _pressure_uri(project / 'src', scheme, 'test-paths=' + quote(external.as_posix(), safe=''))
    answer = query(uri)
    assert answer['summary']['total_patch_uses'] == answer['test_scope']['files_scanned'] == 2
    assert answer['summary']['total_boundary_profiles'] == 1
    assert answer['test_scope']['rule'] == 'test-paths'
    assert {row['key'] for row in answer['patch_hotspots']} == {'external.target', 'external.ts'}
    cli = run(uri, '--format', 'json')
    assert cli.returncode == 0, cli.stderr
    assert _facts(json.loads(cli.stdout)) == _facts(answer)
    text = run(uri)
    assert text.returncode == 0, text.stderr
    scope_line = next(line for line in text.stdout.split('\n') if line.startswith('Test scope:'))
    assert scope_line == 'Test scope: test-paths (2 test files scanned)'


@pytest.mark.until_cut
def test_uri_child_root_order_and_new_requests_see_policy_edits_without_mutating_old_answers(project):
    child = query(_pressure_uri(project / 'src'))
    retained = json.loads(json.dumps(child))
    assert query(_pressure_uri(project))['summary']['total_patch_uses'] == 4
    _policy(project, [])
    changed = query(_pressure_uri(project / 'src'))
    assert changed['summary']['total_patch_uses'] == 1
    assert changed['test_scope']['additional_paths'] == []
    assert child == retained
    _policy(project, ['suite'])
    assert query(_pressure_uri(project / 'src'))['summary']['total_patch_uses'] == 4


@pytest.mark.until_cut
@pytest.mark.parametrize('columns', ['40', '80'])
def test_uri_an_explicit_suite_does_not_excuse_a_missing_selected_config(project, tmp_path, monkeypatch, columns):
    """An explicit ``tests=`` suite once bypassed the missing selected config (BACK-2418). The selected file
    also sets what the walk ignores, so a missing one is an invalid request on every noun, explicit suite
    or not (COMMAND_MODEL "Configuration failures", Scott 2026-11-17, BACK-2677): exit 2 on the CLI, the
    library raises, and MCP answers one error block naming the file."""
    pytest.importorskip('mcp')
    from reveal.errors import ConfigValidationError
    from test_mcp_expected_errors_back1992 import _run, _text
    monkeypatch.setenv('COLUMNS', columns)
    monkeypatch.setenv('REVEAL_CONFIG', str(tmp_path / 'missing-policy.yaml'))
    explicit = 'test-paths=' + quote((project / 'suite').as_posix(), safe='')
    for scheme in ('patches', 'testability'):
        uri = _pressure_uri(project / 'src', scheme, explicit)
        with pytest.raises(ConfigValidationError, match='missing-policy.yaml'):
            query(uri)
        cli = run(uri, '--format', 'json')
        assert cli.returncode == 2, cli.stderr
        assert 'missing-policy.yaml' in json.loads(cli.stdout)['error']

    async def scenario(session):
        for scheme in ('patches', 'testability'):
            result = await session.call_tool('reveal_query', {
                'uri': _pressure_uri(project / 'src', scheme, explicit), 'provenance': True})
            assert result.is_error and len(result.content) == 1, [block.text for block in result.content]
            assert 'REVEAL_CONFIG names' in _text(result) and 'missing-policy.yaml' in _text(result)

    _run(project, scenario)


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['patches', 'testability'])
def test_uri_lost_default_suite_is_incomplete_and_healthy_empty_remains_distinct(project, tmp_path, monkeypatch, scheme):
    import reveal.testability.patches as scanner
    _policy(project, [])
    uri = _pressure_uri(project / 'src', scheme)

    def denied(path, *, on_error=None, **kwargs):
        if on_error is not None:
            on_error(PermissionError(13, 'synthetic directory denial', str(path)))
        return iter(())

    with monkeypatch.context() as failure:
        failure.setattr(scanner, '_walk_code_files', denied)
        answer = query(uri)
        assert answer['summary']['total_patch_uses'] == 0
        assert answer['summary']['total_boundary_profiles'] == 1
        assert any(w['type'] == 'analysis_incomplete' for w in answer['meta']['warnings'])
        cli = run(uri, '--format', 'json')
        assert cli.returncode == 3, cli.stderr
    assert query(uri)['summary']['total_patch_uses'] == 1
    empty = tmp_path / 'empty-suite'
    empty.mkdir()
    explicit = query(_pressure_uri(project / 'src', scheme, 'test-paths=' + quote(empty.as_posix(), safe='')))
    assert explicit['summary']['total_patch_uses'] == 0
    assert explicit['summary']['total_boundary_profiles'] == 1
    bare = tmp_path / 'empty-project'
    _write(bare / 'pyproject.toml', '[project]\nname="empty"\n')
    (bare / 'src').mkdir()
    assert query(_pressure_uri(bare / 'src', scheme))['applicable'] is False  # declined, not raised (BACK-2789)


@pytest.mark.until_cut
def test_uri_existing_outside_project_sibling_uses_conventions_without_its_invalid_policy(project):
    outside = project.parent / 'tests'
    _write(outside / 'helper.py', _patch('outside.target'))
    _policy(outside, ['../invalid'])
    answer = query(_pressure_uri(project))
    assert answer['summary']['total_patch_uses'] == 5
    assert answer['summary']['total_boundary_profiles'] == 5
    assert any(row['key'] == 'outside.target' for row in answer['patch_hotspots'])
    assert 'outside_anchor_roots' in answer['test_scope']
    text = run(_pressure_uri(project))
    assert text.returncode == 0, text.stderr
    assert 'outside-anchor' in text.stdout
    assert str(len(answer['test_scope']['outside_anchor_roots'])) in text.stdout


@pytest.mark.until_cut
def test_uri_alias_selector_does_not_relabel_physical_target(project):
    alias = project / 'alias'
    try:
        alias.symlink_to(project / 'other', target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('directory symlinks unavailable')
    _policy(project, ['alias'])
    raw = query(f'patches://{project}')
    assert raw['total_uses'] == 2  # the root walk does not follow the alias
    pressure = query(_pressure_uri(project / 'src'))
    assert pressure['summary']['total_patch_uses'] == 2  # sibling tests plus explicit alias root
    files = [name for row in pressure['patch_hotspots'] for name in row['test_files']]
    assert any(Path(name).parent.name == 'alias' for name in files)
    assert not any(Path(name).parent.name == 'other' for name in files)


@pytest.mark.until_cut
def test_uri_nested_project_and_explicit_root_marker_choose_one_policy(project):
    nested = project / 'nested'
    _write(nested / 'pyproject.toml', '[project]\nname="nested-suite"\n')
    _write(nested / 'custom' / 'helper.py', _patch('nested.target'))
    _write(nested / 'other' / 'helper.py', _patch('nested.other'))
    _policy(nested, ['other'])
    _policy(project, ['nested/custom'])
    answer = query(_pressure_uri(nested))
    assert {row['key'] for row in answer['patch_hotspots']} == {'nested.other', 'app.target'}
    _write(project / '.reveal.yaml', 'root: true\ntest_layout:\n  additional_paths: [nested/custom]\n')
    answer = query(_pressure_uri(nested))
    assert {row['key'] for row in answer['patch_hotspots']} == {'nested.target', 'app.target'}
    assert answer['test_scope']['additional_paths'] == ['nested/custom']


@pytest.mark.until_cut
def test_uri_markerless_fallback_keeps_suite_name_and_discloses_unknown_project(tmp_path, monkeypatch):
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    suite = tmp_path / 'tests'
    _write(suite / 'helper.py', _patch('fallback.target'))
    answer = query(f'patches://{suite}')
    assert answer['total_uses'] == 1
    assert answer['test_scope']['source'] == 'scan_root_fallback'
    assert answer['test_scope']['include_anchor_name'] is True


@pytest.mark.until_cut
@pytest.mark.parametrize('view', ['raw', 'pressure', 'retired'])
def test_uri_actual_text_names_default_policy_basis_and_anchor(project, view):
    uri = (f'patches://{project}' if view == 'raw' else
           _pressure_uri(project / 'src', 'testability' if view == 'retired' else 'patches'))
    answer = query(uri)
    text = run(uri)
    assert text.returncode == 0, text.stderr
    scope = answer['test_scope']
    assert scope['basis'] in text.stdout
    assert 'anchor' in text.stdout.lower()
    assert scope['anchor'] in text.stdout


@pytest.mark.until_cut
@pytest.mark.parametrize('contents,error,exit_code', [
    ('test_layout: {additional_paths: [../bad]}\n', RequestValidationError, 2),
    ('test_layout: [\n', ConfigFailure, 3),
])
def test_uri_selected_policy_failures_keep_cli_and_api_outcomes(project, contents, error, exit_code):
    _write(project / '.reveal.yaml', contents)
    for uri in (f'patches://{project}', _pressure_uri(project / 'src'), _pressure_uri(project / 'src', 'testability')):
        with pytest.raises(error):
            query(uri)
        cli = run(uri, '--format', 'json')
        assert cli.returncode == exit_code, cli.stderr


@pytest.mark.until_cut
def test_uri_registered_sdk_matches_cli_api_and_refreshes_policy_in_one_session(project):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text

    expected = {scheme: query(_pressure_uri(project / 'src', scheme)) for scheme in ('patches', 'testability')}
    for scheme, answer in expected.items():
        cli = run(_pressure_uri(project / 'src', scheme), '--format', 'json')
        assert cli.returncode == 0, cli.stderr
        assert _facts(json.loads(cli.stdout)) == _facts(answer)

    async def scenario(session):
        for scheme, answer in expected.items():
            result = await session.call_tool('reveal_query', {'uri': _pressure_uri(project / 'src', scheme), 'provenance': True})
            assert not result.is_error, _text(result)
            assert _facts(json.loads(_text(result))) == _facts(answer)
        _policy(project, [])
        result = await session.call_tool('reveal_query', {'uri': _pressure_uri(project / 'src'), 'provenance': True})
        assert not result.is_error, _text(result)
        assert json.loads(_text(result))['summary']['total_patch_uses'] == 1
        _policy(project, ['../invalid'])
        rejected = await session.call_tool('reveal_query', {'uri': _pressure_uri(project / 'src'), 'provenance': True})
        assert rejected.is_error and 'test_layout' in _text(rejected)

    _run(project, scenario)
