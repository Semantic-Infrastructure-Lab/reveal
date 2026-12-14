"""Routing-seam conformance: global flag x subcommand matrix (BACK-1362, subcommand dimension).

`tests/test_flag_routing_matrix.py` covers the URI (`scheme://...`) path. Subcommands
(`reveal overview`, `reveal check`, ...) are a separate invocation path: each builds its
own `argparse.ArgumentParser` in `reveal/cli/commands/<name>.py` (see `reveal.cli.invocation.COMMANDS`),
so declaring one of the five global flags there is a per-subcommand choice, not something
inherited automatically the way `--format`/`--copy` are via `_build_global_options_parser()`.

This surfaced a distinct bug shape from the URI dimension: a subcommand parser *inheriting*
--verbose from the shared parent, with nothing in that subcommand's own code ever reading
`args.verbose` -- accepted, parsed, and silently thrown away. Found and fixed for
architecture/deps/testability this session (BACK-1362); this test locks the
finding in so a future subcommand can't regress the same way unnoticed.

Cell classification, per (subcommand, flag):
  not-declared     the subcommand's own parser doesn't accept the flag at all -- passing it
                    is a loud `argparse` error ("unrecognized arguments"), which already
                    satisfies BACK-1362's bar (honored or loudly rejected). Auto-classified,
                    no review needed.
  declared-read     the flag is declared AND read (directly, or via a small documented
                    cross-file forward -- see _CROSS_FILE_READERS) somewhere in scope.
                    Still needs a hand `review: honored` plus, ideally, a PROBES entry
                    proving an output difference -- "read" doesn't guarantee "used".
  declared-global   the flag is declared and applied process-wide by
                    cli/global_flags.apply_global_flags, which every entry path calls after
                    parsing (BACK-1386: --no-gitignore switches every walker at once). Still
                    needs a hand `review: honored` plus a PROBES entry.
  declared-unused   the flag is declared but no read was found anywhere in scope -- the
                    silent-no-op shape. Must carry `review: not-applicable` with a reason
                    (nothing in this subcommand's output changes based on the flag) or
                    `review: honored` if the automated scan simply missed the wiring
                    (extend _CROSS_FILE_READERS instead of guessing). An unreviewed cell
                    here fails CI. At runtime a not-applicable flag is no longer silent:
                    the flag ledger names it (BACK-1539, tests/test_flag_ledger.py
                    section 4).

Regenerate with `python tests/test_subcommand_flag_matrix.py --write` (keeps hand-written
`review`/`reason` fields, exactly like the URI matrix's `--write`).
"""
import ast
import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
import yaml

from conftest import write_gitignore_probe_files

MATRIX_PATH = Path(__file__).parent / 'subcommand_flag_matrix.yaml'
REVEAL_PKG = Path(__file__).resolve().parent.parent / 'reveal'

# Keep in step with test_flag_routing_matrix.py's FLAGS -- same five global flags, other
# invocation path.
FLAGS = ('verbose', 'all', 'since', 'until', 'respect_gitignore')

# The live subcommand table (reveal/cli/invocation.py), read without importing main.py.
from reveal.cli.invocation import COMMANDS as SUBCOMMANDS, RETIREMENTS  # noqa: E402

# A flag genuinely read by a different module than the subcommand's own, because the
# subcommand forwards `args` wholesale into a shared helper (e.g. check -> file_checker).
# Extend this, don't guess at cross-file wiring by other means.
_CROSS_FILE_READERS = {
    'check': ('reveal/cli/file_checker.py',),
    'claude': ('reveal/adapters/claude/adapter.py', 'reveal/adapters/claude/pagination.py'),
}

# Cells provably honored by an observable output difference (mirrors PROBES in
# test_flag_routing_matrix.py). (subcommand, flag) -> (extra argv, value for the flag).
# `{pkg}`/`{tests}` are conftest's flag_probe_corpus (BACK-1451), `{tree}` probe_tree below.
PROBES = {
    ('claude', 'verbose'): (['session/my-session', '--view', 'messages', '--base-path', '{claude}'], True),
    ('claude', 'since'): (['sessions', '--base-path', '{claude}'], '2099-01-01'),
    ('claude', 'until'): (['sessions', '--base-path', '{claude}'], '1900-01-01'),
    ('architecture', 'verbose'): (['{pkg}'], True),
    ('deps', 'verbose'): (['{pkg}'], True),
    ('imports', 'verbose'): (['{pkg}', '--importers'], True),
    ('testability', 'verbose'): (['{pkg}', '--test-paths', '{tests}'], True),
    ('check', 'respect_gitignore'): (['{tree}'], False),
    # BACK-1386: every walking subcommand, via apply_global_flags (probe_tree's *ignored*).
    ('architecture', 'respect_gitignore'): (['{tree}'], False),
    ('ast', 'respect_gitignore'): (['{tree}'], False),
    ('markdown', 'respect_gitignore'): (['{tree}'], False),
    ('contracts', 'respect_gitignore'): (['{tree}'], False),
    ('deps', 'respect_gitignore'): (['{tree}'], False),
    ('imports', 'respect_gitignore'): (['{tree}'], False),
    ('metrics', 'respect_gitignore'): (['{tree}'], False),
    ('pack', 'respect_gitignore'): (['{tree}'], False),
    ('surface', 'respect_gitignore'): (['{tree}'], False),
    ('testability', 'respect_gitignore'): (['{tree}'], False),
    ('trace', 'respect_gitignore'): (['{tree}', '--from', 'a'], False),
    ('calls', 'respect_gitignore'): (['{tree}', '--sort=-callers'], False),
    ('overview', 'respect_gitignore'): (['{tree}'], False),
    ('overview', 'all'): (['{pkg}'], True),
}

_FLAG_TO_CLI = {
    'verbose': '--verbose',
    'all': '--all',
    'since': '--since',
    'until': '--until',
    'respect_gitignore': '--no-gitignore',  # value=False means "pass --no-gitignore"
}


def _own_source(spec):
    """The source file a hand-written subcommand reads its flags in; declared nouns have none (the
    declaration and the shared runner own them)."""
    if spec.declared_adapter:
        return ''
    return 'reveal/' + spec.module.split('reveal.', 1)[1].replace('.', '/') + '.py'


def _module_reads_flag(rel_path: str, flag: str) -> bool:
    path = REVEAL_PKG.parent / rel_path if not rel_path.startswith('reveal/') else REVEAL_PKG / rel_path[len('reveal/'):]
    if not path.exists():
        return False
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        is_getattr = (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == 'getattr' and len(node.args) >= 2
            and isinstance(node.args[0], ast.Name) and node.args[0].id == 'args'
            and isinstance(node.args[1], ast.Constant) and node.args[1].value == flag)
        is_attr = (
            isinstance(node, ast.Attribute) and node.attr == flag
            and isinstance(node.value, ast.Name) and node.value.id == 'args')
        if is_getattr or is_attr:
            return True
    return False


def _declared_spec_carries_flag(spec, flag):
    if any(name == flag for name, _ in spec.cli_flags):
        return True
    if spec.cli is None:
        return spec.type == 'boolean' and spec.name == flag
    return (spec.cli.dest or spec.name) == flag


def _reads_via_shared_seam(name, flag):
    """A subcommand can also route a flag through flag_specs.inject_query_flags -- the
    same generic seam URI adapters use (BACK-1377 shared overview.py with handle_uri).
    That reads args via a variable dest (getattr(args, spec.dest)), not the literal
    `args.<flag>` _module_reads_flag looks for, and is gated on the target adapter's own
    CLI_QUERY_FLAGS declaration, not on anything visible in the subcommand's source."""
    declared = bool(SUBCOMMANDS[name].declared_adapter)
    if not declared:
        src = (REVEAL_PKG.parent / _own_source(SUBCOMMANDS[name])).read_text(encoding='utf-8')
        if 'inject_query_flags' not in src:
            return False
    from reveal.adapters.base import get_adapter_class
    try:
        adapter_cls = get_adapter_class(name)
    except Exception:
        return False
    if declared:
        import inspect
        from reveal.adapters.base import get_renderer_class
        # Declared nouns also reach the existing presentation owner, which
        # expands ACCEPTS_TOP renderers without widening their analysis.
        if flag == 'all' and getattr(get_renderer_class(name), 'ACCEPTS_TOP', False) is True:
            return True
        # The declared runner binds a flag whose FlagSpec has a declared binding from the noun's declarations
        # (--verbose: its legacy word verbose, else detail=full, else exit 2; BACK-2654 rule 4).
        from reveal.cli.routing.flag_specs import FLAG_SPECS
        if any(spec.dest == flag and spec.declared_binding is not None for spec in FLAG_SPECS):
            return True
        # The declared runner binds --all through the URI form's own --all declaration (CLI_QUERY_FLAGS, re-keyed to
        # the selected answer's cap; BACK-2654 item 1c); a noun that declares none leaves it to the ledger's note.
        if flag == 'all' and getattr(adapter_cls, 'CLI_QUERY_FLAGS', {}).get('all'):
            return True
        # A declared parameter bound to the flag's dest is read where the adapter applies it.
        if any(_declared_spec_carries_flag(spec, flag) for spec in adapter_cls.PARAM_SPECS):
            return True
        if any(_module_reads_flag(path, flag) for path in _CROSS_FILE_READERS.get(name, ())):
            return True
        # The declared runner uses the URI owner's named-argument forwarding.
        return flag in inspect.signature(adapter_cls.get_structure).parameters
    return bool(getattr(adapter_cls, 'CLI_QUERY_FLAGS', {}).get(flag))


def derive_matrix():
    matrix = {}
    for name, spec in SUBCOMMANDS.items():
        parser, _ = spec.load()
        dests = {a.dest for a in parser._actions}
        own_rel = _own_source(spec)
        cross_files = _CROSS_FILE_READERS.get(name, ())
        cells = {}
        for flag in FLAGS:
            if flag not in dests:
                cells[flag] = []
                continue
            read = ((bool(own_rel) and _module_reads_flag(own_rel, flag))
                    or any(_module_reads_flag(f, flag) for f in cross_files)
                    or _reads_via_shared_seam(name, flag))
            if read:
                cells[flag] = ['declared-read']
            elif _module_reads_flag('reveal/cli/global_flags.py', flag):
                cells[flag] = ['declared-global']
            else:
                cells[flag] = ['declared-unused']
        matrix[name] = cells
    return matrix


def load_recorded():
    return yaml.safe_load(MATRIX_PATH.read_text(encoding='utf-8'))['subcommands']


def _default_reason(name, flag):
    return (f'--{flag} is not declared on `reveal {name}`\'s own parser -- '
            'argparse rejects it loudly (unrecognized arguments), not a silent gap')


def write_matrix():
    old = load_recorded() if MATRIX_PATH.exists() else {}
    out = {}
    for name, cells in derive_matrix().items():
        out[name] = {}
        for flag, via in cells.items():
            prev = (old.get(name) or {}).get(flag) or {}
            cell = {'via': via}
            if not via:
                cell['review'] = 'not-applicable'
                cell['reason'] = prev.get('reason') or _default_reason(name, flag)
            else:
                cell['review'] = prev.get('review', 'unreviewed')
                if prev.get('reason'):
                    cell['reason'] = prev['reason']
            out[name][flag] = cell
    header = (
        '# Generated by tests/test_subcommand_flag_matrix.py --write (BACK-1362).\n'
        '# `via` is derived from code; `review`/`reason` are hand-written for declared cells:\n'
        '# honored (say how you proved it, ideally a PROBES entry) or not-applicable (say why).\n')
    MATRIX_PATH.write_text(
        header + yaml.safe_dump({'flags': list(FLAGS), 'paths': ['subcommand'], 'subcommands': out},
                                 sort_keys=True), encoding='utf-8')


# --------------------------------------------------------------------------- tests

def test_recorded_matrix_matches_derived_channels():
    derived, recorded = derive_matrix(), load_recorded()
    assert set(recorded) == set(derived), (
        f'subcommands added/removed: {sorted(set(recorded) ^ set(derived))} -- '
        'run `python tests/test_subcommand_flag_matrix.py --write` and classify')
    drift = [(s, f, recorded[s][f]['via'], via)
             for s, cells in derived.items() for f, via in cells.items()
             if recorded[s][f]['via'] != via]
    assert not drift, f'flag declaration/wiring changed (subcommand, flag, recorded, derived): {drift}'


def test_every_cell_is_classified():
    bad = []
    for name, cells in load_recorded().items():
        for flag, cell in cells.items():
            review = cell.get('review')
            if review not in ('honored', 'not-applicable'):
                bad.append((name, flag, review))
            elif review == 'not-applicable' and not cell.get('reason'):
                bad.append((name, flag, 'not-applicable needs a reason'))
    assert not bad, f'unclassified cells: {bad}'


def test_probes_only_target_honored_cells():
    recorded = load_recorded()
    for (name, flag) in PROBES:
        assert recorded[name][flag]['review'] == 'honored', f'{name}/{flag} has a probe but is not marked honored'


def _run_subcommand(name, argv):
    spec = SUBCOMMANDS[name]
    parser, runner = spec.load()
    args = parser.parse_args(argv)
    from reveal.cli.global_flags import apply_global_flags
    apply_global_flags(args)
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        try:
            runner(args)
        except SystemExit:
            pass
    return out.getvalue()


@pytest.fixture(scope='module')
def probe_tree(tmp_path_factory):
    import subprocess

    root = tmp_path_factory.mktemp('subcommand_probe_tree')
    tracked = write_gitignore_probe_files(root)
    git = ['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@t']
    subprocess.run([*git, 'init', '-q'], check=True)
    subprocess.run([*git, 'add', *tracked], check=True)
    subprocess.run([*git, 'commit', '-q', '-m', 'init', '--date', '2020-01-01T00:00:00'],
                   check=True, env={**__import__('os').environ, 'GIT_COMMITTER_DATE': '2020-01-01T00:00:00'})
    return root


@pytest.fixture(scope='module')
def claude_store(tmp_path_factory):
    from claude_session_fixture import build_claude_home
    home = build_claude_home(tmp_path_factory.mktemp('claude-flags'))
    for path in (home / 'projects').rglob('*.jsonl'):
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('Fixed', 'Fixed ' + 'explanation ' * 100), encoding='utf-8')
    return home / 'projects'


# The current spelling of each flag that has one; the matrix flag name stays the parser dest.
_CURRENT_CLI = {'verbose': ['--detail', 'full'], 'respect_gitignore': ['--respect-gitignore', 'off']}
_RETIRING_NOUNS = {name for name, _ in PROBES if f'subcommand:{name}' in RETIREMENTS}


@pytest.mark.parametrize('name,flag', sorted(key for key in PROBES if key[0] not in _RETIRING_NOUNS))
def test_honored_cell_changes_output(name, flag, probe_tree, flag_probe_corpus, claude_store, monkeypatch):
    _assert_flag_changes_output(name, flag, _CURRENT_CLI.get(flag), probe_tree, flag_probe_corpus, claude_store,
                                monkeypatch)


@pytest.mark.until_cut
@pytest.mark.parametrize('name,flag', sorted(key for key in PROBES
                                             if key[0] in _RETIRING_NOUNS or key[1] in _CURRENT_CLI))
def test_honored_cell_changes_output_in_its_retiring_spelling(
        name, flag, probe_tree, flag_probe_corpus, claude_store, monkeypatch):
    _assert_flag_changes_output(name, flag, None, probe_tree, flag_probe_corpus, claude_store, monkeypatch)


def _assert_flag_changes_output(name, flag, spelling, probe_tree, flag_probe_corpus, claude_store, monkeypatch):
    argv, value = PROBES[name, flag]
    # Relative {pkg}/{tests}, as the reveal/ probes were (see test_flag_routing_matrix.py).
    monkeypatch.chdir(flag_probe_corpus)
    argv = [a.replace('{tree}', str(probe_tree)).replace('{pkg}', 'pkg').replace('{tests}', 'tests').replace('{claude}', str(claude_store))
            for a in argv]
    baseline = _run_subcommand(name, argv)
    cli_flag = _FLAG_TO_CLI[flag]
    if spelling:
        changed_argv = [*argv, *spelling]
    elif flag == 'respect_gitignore':
        changed_argv = [*argv, '--no-gitignore']
    elif isinstance(value, bool):
        changed_argv = [*argv, cli_flag]
    else:
        changed_argv = [*argv, cli_flag, str(value)]
    changed = _run_subcommand(name, changed_argv)
    assert baseline != changed, (
        f'`reveal {name}` claims --{flag} is honored but output is identical with/without it')


if __name__ == '__main__':
    if '--write' in sys.argv:
        write_matrix()
        print(f'wrote {MATRIX_PATH}')
    else:
        print(yaml.safe_dump(derive_matrix(), sort_keys=True))
