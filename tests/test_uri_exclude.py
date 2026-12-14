"""BACK-1257: --exclude must work on uri:// adapters, not just `check`.

Only overview:// and stats:// ever read a ?exclude= query param (BACK-1042), so
`--exclude` on ast://, calls://, hotspots:// and friends was parsed, warned
about on stderr, and otherwise discarded -- while `reveal check --exclude` on
the same tree filtered correctly. Reported externally after BACK-1249 (which
fixed the *matcher*, not whether it was ever invoked on the URI path).
"""

import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.component


@pytest.fixture
def tree(tmp_path):
    """A tree with a vendored subdir that dominates any complexity ranking."""
    vendor = tmp_path / 'app' / 'assets'
    vendor.mkdir(parents=True)
    core = tmp_path / 'app' / 'models'
    core.mkdir(parents=True)

    def noisy_py(path, name, branches):
        body = '\n'.join(f'    if x == {i}: return {i}' for i in range(branches))
        path.write_text(f'def {name}(x):\n{body}\n    return None\n')

    def noisy_js(path, name, branches):
        body = '\n'.join(f'  if (x === {i}) return {i};' for i in range(branches))
        path.write_text(f'function {name}(x) {{\n{body}\n  return null;\n}}\n')

    for i in range(3):
        noisy_js(vendor / f'bundle_{i}.min.js', f'v{i}', 30)
        noisy_py(vendor / f'lib_{i}.py', f'vendorfn{i}', 30)
    for i in range(2):
        noisy_py(core / f'model_{i}.py', f'corefn{i}', 30)
    return tmp_path


AST = ('ast', '.', '--where', 'complexity>3')


def _query(tree, request, *flags, key):
    proc = subprocess.run(
        [sys.executable, '-m', 'reveal', *request, *flags, '--format', 'json'],
        capture_output=True, text=True, encoding='utf-8', cwd=str(tree), timeout=600,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)[key]


def test_ast_honors_exclude(tree):
    """Their row 1: ast:// total_results was 19/19/19 regardless of the flag."""
    baseline = _query(tree, AST, key='total_results')
    filtered = _query(tree, AST, '--exclude', 'app/assets/*',
                      key='total_results')
    assert baseline > filtered > 0, (
        f'--exclude did not reduce ast:// results ({baseline} -> {filtered})'
    )


def test_ast_honors_bare_trailing_slash_directory_pattern(tree):
    """BACK-1249's pattern form must work on the URI path too."""
    baseline = _query(tree, AST, key='total_results')
    filtered = _query(tree, AST, '--exclude', 'app/assets/',
                      key='total_results')
    assert filtered < baseline


def test_ast_honors_file_shaped_pattern(tree):
    """Directory pruning alone can't do this one -- it needs the yield-site
    check in is_code_file, not just is_skippable_dir."""
    baseline = _query(tree, AST, key='total_results')
    filtered = _query(tree, AST, '--exclude', '*.min.js',
                      key='total_results')
    assert filtered < baseline


def test_pack_honors_file_shaped_exclude(tree):
    """BACK-1266 follow-up (2026-09-02): pack:// already threaded its own
    ?exclude= query param all the way to a file-shaped should_skip_file()
    check (BACK-1196) -- it just never received the CLI --exclude flag,
    since 'pack' predated BACK-1196 and was never added to
    _EXCLUDE_AWARE_SCHEMES."""
    baseline = _query(tree, ('pack', '.'), key='files')
    filtered = _query(tree, ('pack', '.'), '--exclude', '*.min.js', key='files')
    assert len(filtered) < len(baseline)


def test_contracts_honors_file_shaped_exclude(tmp_path):
    """BACK-1266 follow-up (2026-09-02): contracts://'s Go/Rust/Ruby/C++
    collectors had their own os.walk with directory pruning only -- no
    per-file path_is_excluded() check, unlike the Python path (which
    reuses ast/analysis.py's collect_structures and got this for free)."""
    (tmp_path / 'main.go').write_text(
        'package main\n\ntype Speaker interface {\n\tSpeak() string\n}\n\nfunc main() {}\n'
    )
    (tmp_path / 'generated.pb.go').write_text(
        'package main\n\ntype Generated interface {\n\tDo() string\n}\n'
    )
    baseline = _query(tmp_path, ('contracts', '.'), key='total_contracts')
    filtered = _query(tmp_path, ('contracts', '.'), '--exclude', '*.pb.go',
                       key='total_contracts')
    assert filtered < baseline


@pytest.mark.until_cut
@pytest.mark.parametrize('uri,pattern,key', [
    ('ast://.?complexity>3', 'app/assets/*', 'total_results'),
    ('pack://.', '*.min.js', 'files'),
    ('contracts://.', '*.pb.go', 'total_contracts'),
], ids=['ast', 'pack', 'contracts'])
def test_the_uri_form_honors_exclude(tree, uri, pattern, key):
    for name in ('main.go', 'generated.pb.go'):
        (tree / name).write_text('package main\n\ntype Named interface {\n\tName() string\n}\n', encoding='utf-8')
    baseline = _query(tree, (uri,), key=key)
    filtered = _query(tree, (uri,), '--exclude', pattern, key=key)
    size = len if key == 'files' else int
    assert size(filtered) < size(baseline)


def test_check_subcommand_still_honors_exclude(tree):
    """The one form that already worked must not regress."""
    def files_checked(*flags):
        out = subprocess.run(
            [sys.executable, '-m', 'reveal', 'check', '.', '--exit-zero',
             '--format', 'json', *flags],
            capture_output=True, text=True, encoding='utf-8', cwd=str(tree), timeout=600,
        )
        return json.loads(out.stdout)['summary']['files_checked']

    assert files_checked() > files_checked('--exclude', 'app/assets/*')


def test_ast_honors_reveal_ignore_env_var(tree):
    """BACK-1266: REVEAL_IGNORE was wired into _walk_code_files (the `check`
    walker, BACK-1201) but is_skippable_dir -- the choke point every URI-form
    adapter routes through -- never consulted it, so ast:// (and friends)
    stayed blind to REVEAL_IGNORE the same way they were blind to --exclude
    before BACK-1257."""
    import os

    def total(env_extra):
        env = {**os.environ, **env_extra}
        proc = subprocess.run(
            [sys.executable, '-m', 'reveal', *AST, '--format', 'json'],
            capture_output=True, text=True, encoding='utf-8', cwd=str(tree), timeout=600, env=env,
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)['total_results']

    baseline = total({})
    filtered = total({'REVEAL_IGNORE': 'app/assets/*'})
    assert baseline > filtered > 0, (
        f'REVEAL_IGNORE did not reduce ast:// results ({baseline} -> {filtered})'
    )


def test_reveal_ignore_and_cli_exclude_combine(tree):
    """Different patterns from each source both apply -- one doesn't shadow
    the other."""
    import os

    def total(env_extra, *flags):
        env = {**os.environ, **env_extra}
        proc = subprocess.run(
            [sys.executable, '-m', 'reveal', *AST, *flags, '--format', 'json'],
            capture_output=True, text=True, encoding='utf-8', cwd=str(tree), timeout=600, env=env,
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)['total_results']

    ignore_only = total({'REVEAL_IGNORE': 'app/assets/*.min.js'})
    both = total({'REVEAL_IGNORE': 'app/assets/*.min.js'}, '--exclude', 'app/assets/*.py')
    assert both < ignore_only, (
        'combining REVEAL_IGNORE with --exclude did not filter more than '
        f'REVEAL_IGNORE alone ({ignore_only} -> {both})'
    )


def test_scope_does_not_leak_between_dispatches(tree):
    """The walk scope is process-global; a long-lived host (the MCP server)
    must not see one request's --exclude applied to the next."""
    from pathlib import Path

    from reveal.utils.exclusions import (
        active_exclusions, exclusion_scope, path_is_excluded,
    )

    with exclusion_scope(Path(tree), ['app/assets/*']):
        assert path_is_excluded(Path(tree) / 'app' / 'assets' / 'lib_0.py')
    assert active_exclusions() == (None, ())
    assert not path_is_excluded(Path(tree) / 'app' / 'assets' / 'lib_0.py')
