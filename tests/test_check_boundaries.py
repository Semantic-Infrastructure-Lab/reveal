"""Unit tests for scripts/check_boundaries.py (the shared-seam ratchet, BACK-1515/1046/1368)."""
import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    'check_boundaries', Path(__file__).resolve().parent.parent / 'scripts' / 'check_boundaries.py')
cb = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cb)

PLAIN = 'reveal/adapters/foo.py'


def _hits(src, rel=PLAIN):
    return {rule: lines for rule, lines in cb.find_sites(src, rel).items() if lines}


@pytest.mark.parametrize('src', [
    "import os\nos.walk(p)",
    "from os import walk\nwalk(p)",
    "p.rglob('*.py')",
    "p.glob('**/*.py')",
    "p.glob(f'**/*.{ext}')",
    "import glob\nglob.glob(pat, recursive=True)",
    "def scan(d):\n    for c in d.iterdir():\n        scan(c)",
    "class A:\n    def scan(self, d):\n        for c in d.iterdir():\n            self.scan(c)",
    # BACK-1573: recursion through a second function (tree_view's renderer) ...
    "def walk(d):\n    for c in os.scandir(d):\n        visit(c)\n"
    "def visit(c):\n    walk(c.path)",
    # ... a listing helper called by a recursive function ...
    "def entries(d):\n    return sorted(d.iterdir())\n"
    "def walk(d):\n    for c in entries(d):\n        walk(c)",
    # ... and a worklist loop (D005's scandir stack).
    "def walk(root):\n    stack = [root]\n    while stack:\n"
    "        for e in os.scandir(stack.pop()):\n            stack.append(e.path)",
])
def test_walker_flagged(src):
    assert set(_hits(src)) == {'walker'}


@pytest.mark.parametrize('src', [
    "p.glob('*.py')",
    "import glob\nglob.glob(pat)",
    "def ls(d):\n    return list(d.iterdir())",
    "import ast\nast.walk(tree)",
    # One level, even called from a loop: no recursion, no worklist.
    "def ls(d):\n    return os.listdir(d)\ndef main(ds):\n    return [ls(d) for d in ds]",
    "def poll(d):\n    while True:\n        if os.listdir(d):\n            return",
])
def test_walker_not_flagged(src):
    assert _hits(src) == {}


def test_walker_home_is_the_shared_walker_function_including_nested_helpers():
    src = "def _walk_code_files(r):\n    def inner():\n        return os.walk(r)\n    return inner()"
    assert _hits(src, 'reveal/utils/path_utils.py') == {}
    # Same file, any other function: still a second walker.
    assert _hits("def other(r):\n    return os.walk(r)", 'reveal/utils/path_utils.py') == {
        'walker': [2]}


@pytest.mark.parametrize('src', [
    "import tree_sitter",
    "from tree_sitter_language_pack import get_parser",
    "def f():\n    from tree_sitter import Parser",
])
def test_tree_sitter_import_flagged(src):
    assert set(_hits(src)) == {'tree-sitter-import'}


@pytest.mark.parametrize('src, rel', [
    ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from tree_sitter import Node", PLAIN),
    ("from .tree_sitter_helpers import x", PLAIN),
    ("from tree_sitter_language_pack import get_parser", 'reveal/core/treesitter_compat.py'),
])
def test_tree_sitter_import_not_flagged(src, rel):
    assert _hits(src, rel) == {}


def test_type_checking_else_branch_is_still_checked():
    src = "if TYPE_CHECKING:\n    import tree_sitter\nelse:\n    import tree_sitter_language_pack"
    assert _hits(src) == {'tree-sitter-import': [4]}


@pytest.mark.parametrize('src', [
    "import sys\nsys.exit(1)",
    "from sys import exit as bail\nbail(2)",
    "import os\nos._exit(1)",
    "exit()",
    "raise SystemExit",
    "raise SystemExit(2)",
])
def test_exit_flagged(src):
    assert set(_hits(src)) == {'exit'}


@pytest.mark.parametrize('src', [
    "print('x')",
    "import sys\nsys.stderr.write('x')",
    "import sys\nsys.stdout.write('x')",
])
def test_print_flagged(src):
    assert set(_hits(src)) == {'print'}


DISPLAY = 'reveal/display/outline.py'


@pytest.mark.parametrize('src', [
    "def f(path):\n    return f'File: {path}'",
    "def f(analyzer):\n    return f'({analyzer.path}:2)'",
    "def f(file_path):\n    return f'{file_path}:{1}'",
])
def test_display_path_flagged(src):
    assert set(_hits(src, DISPLAY)) == {'display-path'}


@pytest.mark.parametrize('src, rel', [
    ("def f(path):\n    return f'File: {to_posix(path)}'", DISPLAY),
    ("def f(path):\n    return f'File: {path.name}'", DISPLAY),
    ("def f(name):\n    return f'File: {name}'", DISPLAY),
    ("def f(path):\n    return f'File: {path}'", PLAIN),
    ("def f(path):\n    # boundary-ok: display-path -- already a URI\n    return f'{path}'", DISPLAY),
])
def test_display_path_not_flagged(src, rel):
    assert 'display-path' not in _hits(src, rel)


_OSERROR = "try:\n    f()\nexcept OSError as exc:\n    {}\n"


# BACK-2920: the f-string alone was checked; str(), repr(), .format() and % carry the same str(OSError) text
# (BACK-2777's leak was a str() call).
@pytest.mark.parametrize('body', [
    "msg = f'{exc}'",
    "msg = str(exc)",
    "msg = repr(exc)",
    "msg = 'failed: {}'.format(exc)",
    "msg = 'failed: %s' % exc",
    "msg = '%s: %s' % (p, exc)",
], ids=['fstring', 'str', 'repr', 'format', 'percent', 'percent-tuple'])
def test_oserror_cause_flagged(body):
    assert set(_hits(_OSERROR.format(body))) == {'oserror-cause'}


@pytest.mark.parametrize('src', [
    _OSERROR.format("msg = failure_of(exc).cause"),
    _OSERROR.format("logger.debug('failed: %s', str(exc))"),
    _OSERROR.format("logging.warning(f'failed: {exc}')"),
    "try:\n    f()\nexcept ValueError as exc:\n    msg = str(exc)\n",
    _OSERROR.format("msg = str(exc)  # boundary-ok: oserror-cause -- socket error, no filename"),
], ids=['failure_of', 'logging-str', 'logging-fstring', 'not-oserror', 'boundary-ok'])
def test_oserror_cause_not_flagged(src):
    assert 'oserror-cause' not in _hits(src)


# BACK-2925: a failure record names its exception's class, so its message is the exception's text however the
# name was bound (a (path, exc) tuple list, an unannotated parameter), which except/annotation tracking cannot see.
@pytest.mark.parametrize('src', [
    "def f(entries):\n    return [{'source': p, 'cause': type(exc).__name__, 'message': str(exc)} for p, exc in entries]",
    "def f(phase, exc):\n    return {'phase': phase, 'cause': type(exc).__name__, 'message': str(exc)}",
    "def f(exc):\n    return {'cause': type(exc).__name__, 'message': repr(exc)}",
    "def f(exc):\n    return {'cause': type(exc).__name__, 'message': f'read failed: {exc}'}",
], ids=['comprehension', 'parameter', 'repr', 'fstring'])
def test_oserror_cause_failure_record_flagged(src):
    assert len(_hits(src).get('oserror-cause', [])) == 1


@pytest.mark.parametrize('src', [
    "def f(exc):\n    return {'cause': type(exc).__name__, 'message': failure_message(exc)}",
    "def f(exc, other):\n    return {'cause': type(exc).__name__, 'message': str(other)}",
    "def f(exc):\n    return {'message': str(exc)}",
    _OSERROR.format("rec = {'cause': type(exc).__name__, 'message': str(exc)}"),
], ids=['failure_message', 'different-name', 'no-type-name', 'bound-oserror-counted-once'])
def test_oserror_cause_failure_record_not_double_or_wrong(src):
    assert len(_hits(src).get('oserror-cause', [])) == (1 if 'except OSError' in src else 0)


@pytest.mark.parametrize('src', [
    "try:\n    f()\nexcept Exception:\n    pass",
    "def g():\n    try:\n        f()\n    except Exception:\n        return None",
    "def g():\n    try:\n        f()\n    except Exception:\n        return []",
    "for x in y:\n    try:\n        f()\n    except (OSError, Exception):\n        continue",
    "try:\n    f()\nexcept BaseException:\n    pass",
    "try:\n    f()\nexcept:\n    pass",
    "def g():\n    try:\n        f()\n    except Exception as e:\n        return False",
    "try:\n    f()\nexcept Exception as e:\n    log.debug('x', e)",
    "def g():\n    try:\n        f()\n    except Exception as e:\n        return str(e)",
    "def g():\n    try:\n        f()\n    except Exception:\n        return [1]",
    "def g():\n    try:\n        f()\n    except Exception:\n        x = 1\n        return x",
    "def g():\n    try:\n        f()\n    except Exception:\n        return frozenset()",
    "try:\n    f()\nexcept Exception:\n    count = 0",
])
def test_silent_except_flagged(src):
    # these broad handlers are also counted by broad-except (BACK-1059); this pins the other gate
    assert set(_hits(src)) - {'broad-except'} == {'silent-except'}


@pytest.mark.parametrize('src', [
    "try:\n    f()\nexcept OSError:\n    pass",
    "try:\n    f()\nexcept Exception:\n    raise",
    "try:\n    import yaml\nexcept Exception:\n    yaml = None",
    "try:\n    import yaml\nexcept Exception:\n    pass",
    "try:\n    f()\nexcept Exception:  # boundary-ok: silent-except -- a cache miss\n    pass",
    # BACK-1810: handing the caught exception back to the caller is disclosure
    # (test_b006_forwarding_back1430.test_caught_exception_returned_to_caller).
    "def g():\n    try:\n        f()\n    except Exception as e:\n        pass\n        return e",
])
def test_silent_except_not_flagged(src):
    assert 'silent-except' not in _hits(src)


@pytest.mark.parametrize('src', [
    "import sys\nname = sys.argv[1]",
    "import sys\nif '--copy' in sys.argv:\n    pass",
    "import sys\nsys.argv.remove('--perf')",
    "from sys import argv",
])
def test_argv_flagged(src):
    assert set(_hits(src)) == {'argv'}


@pytest.mark.parametrize('src', [
    "print(add_cli_contract_fields(report, result_type='x', source=p))",
    "from reveal.utils import results\nresults.add_cli_contract_fields(r, result_type='x', source=p)",
])
def test_subcommand_output_flagged(src):
    # BACK-1544: a runner that builds its own JSON envelope skips the outcome seam.
    hits = _hits(src, 'reveal/cli/commands/foo.py')
    assert set(hits) == {'subcommand-output'}


def test_subcommand_output_home_is_the_emitter_only():
    src = ("def emit_subcommand_result(result):\n    return add_cli_contract_fields(result)\n"
           "def other(result):\n    return add_cli_contract_fields(result)\n")
    assert _hits(src, 'reveal/cli/routing/subcommand.py') == {'subcommand-output': [4]}


def test_argv_home_is_main_only():
    # main() reads it once into an Invocation; the rest of main.py and the CLI may not.
    src = "import sys\ndef main():\n    run(sys.argv)\ndef other():\n    return sys.argv[1]"
    assert _hits(src, 'reveal/main.py') == {'argv': [5]}
    assert _hits("import sys\nsys.argv[1:]", 'reveal/cli/parser.py') == {'argv': [2]}


@pytest.mark.parametrize('src, rel', [
    ("print('x')\nsys.exit(1)", 'reveal/cli/commands/foo.py'),
    ("print('x')\nsys.exit(1)", 'reveal/main.py'),
    ("print('x')", 'reveal/rendering/adapters/foo.py'),
    ("print('x')", 'reveal/display/foo.py'),
    ("print('x')", 'reveal/adapters/foo/renderer.py'),
    ("print('x')", 'reveal/adapters/claude/render_messages.py'),
    ("class FooRenderer:\n    def render(self):\n        print('x')", PLAIN),
    ("if __name__ == '__main__':\n    print('x')\n    sys.exit(0)", PLAIN),
    ("sys.exit(1)", 'reveal/mcp_server.py'),
])
def test_exit_and_print_homes(src, rel):
    assert _hits(src, rel) == {}


def test_mcp_server_is_not_a_print_home():
    # stdout is the JSON-RPC stream there.
    assert _hits("print('x')", 'reveal/mcp_server.py') == {'print': [1]}


def test_renderer_class_does_not_excuse_exit():
    assert _hits("class FooRenderer:\n    def r(self):\n        sys.exit(1)") == {'exit': [3]}


@pytest.mark.parametrize('src', [
    "p.rglob('*')  # boundary-ok: walker -- reveal's own docs",
    "# boundary-ok: walker -- reveal's own docs\np.rglob('*')",
    "list(\n    p.rglob('*'),  # boundary-ok: walker -- multi-line call\n)",
])
def test_boundary_ok_marker_suppresses(src):
    assert _hits(src) == {}


def test_marker_is_per_rule_and_must_be_adjacent():
    assert _hits("p.rglob('*')  # boundary-ok: print -- wrong rule") == {'walker': [1]}
    assert _hits("# boundary-ok: walker -- too far\n\np.rglob('*')") == {'walker': [3]}


def test_compare_reports_regressions_and_stale_entries():
    base = {'walker': {'a.py': 2, 'b.py': 1}}
    now = {'walker': {'a.py': 3, 'c.py': 1}}
    regressions, stale = cb.compare(base, now)
    assert regressions == [('walker', 'a.py', 2, 3), ('walker', 'c.py', 0, 1)]
    assert stale == [('walker', 'b.py', 1, 0)]


@pytest.fixture
def ratchet(tmp_path, monkeypatch):
    """Point main() at a temp baseline and a fake scan result."""
    baseline = tmp_path / 'baseline.json'
    monkeypatch.setattr(cb, 'BASELINE', baseline)
    state = {'found': {rule: {} for rule in cb.RULES}}
    monkeypatch.setattr(cb, 'scan', lambda: state['found'])

    def run(found, base=None, argv=()):
        state['found'] = {rule: found.get(rule, {}) for rule in cb.RULES}
        if base is not None:
            baseline.write_text(json.dumps(base), encoding='utf-8')
        return cb.main(list(argv))
    run.baseline = baseline
    return run


def test_main_passes_at_baseline(ratchet, capsys):
    assert ratchet({'walker': {'a.py': [1, 2]}}, {'walker': {'a.py': 2}}) == 0
    assert 'boundary ratchet OK' in capsys.readouterr().out


def test_main_fails_on_growth_and_names_the_seam(ratchet, capsys):
    assert ratchet({'walker': {'a.py': [1, 2, 3]}}, {'walker': {'a.py': 2}}) == 1
    out = capsys.readouterr().out
    assert 'a.py: 2 -> 3' in out and '_walk_code_files' in out


def test_main_fails_on_stale_baseline_so_counts_only_fall(ratchet, capsys):
    assert ratchet({'walker': {'a.py': [1]}}, {'walker': {'a.py': 2}}) == 1
    assert '--update-baseline' in capsys.readouterr().out


def test_update_baseline_lowers_counts(ratchet):
    assert ratchet({'walker': {'a.py': [1]}}, {'walker': {'a.py': 2}}, ['--update-baseline']) == 0
    assert json.loads(ratchet.baseline.read_text(encoding='utf-8'))['walker'] == {'a.py': 1}


def test_update_baseline_refuses_to_raise_counts(ratchet):
    base = {'walker': {'a.py': 1}}
    assert ratchet({'walker': {'a.py': [1, 2]}}, base, ['--update-baseline']) == 1
    assert json.loads(ratchet.baseline.read_text(encoding='utf-8')) == base


def test_boundary_uses_product_handler_policy(monkeypatch):
    from reveal.rules.bugs.B006 import B006
    monkeypatch.setattr(B006, 'is_silent_handler', lambda *args: True)
    assert _hits('try:\n    f()\nexcept OSError:\n    pass')['silent-except'] == [3]


@pytest.mark.parametrize('signal', ["self.unavailable(str(e))", "self.create_detection('x', 1)",
    "return {'error': str(e)}", "logger.warning('failed: %s', e)"])
def test_shared_gate_accepts_explicit_failure_signal(signal):
    assert 'silent-except' not in _hits('try:\n    f()\nexcept Exception as e:\n    ' + signal)


# ---- splitlines (BACK-1722) -------------------------------------------------

@pytest.mark.parametrize('src', [
    "lines = content.splitlines()",
    "n = len(path.read_text(encoding='utf-8').splitlines())",
    "for i, l in enumerate(text.splitlines(keepends=True), 1):\n    pass",
])
def test_splitlines_flagged(src):
    assert set(_hits(src)) == {'splitlines'}


@pytest.mark.parametrize('src', [
    "lines = split_lines(content)",
    "lines = content.split('\\n')",
    "lines = proc.stdout.splitlines()  # boundary-ok: splitlines -- subprocess output",
    "# boundary-ok: splitlines -- subprocess output\nlines = proc.stdout.splitlines()",
])
def test_splitlines_not_flagged(src):
    assert 'splitlines' not in _hits(src)


@pytest.mark.parametrize('handler', [
    'except Exception as e:\n    raise RuntimeError("x") from e',
    'except (OSError, Exception) as e:\n    raise RuntimeError("x") from e',
    'except BaseException:\n    raise',
])
def test_broad_except_flagged_even_when_the_failure_is_surfaced(handler):
    """BACK-1059: silent-except counts hidden failures; broad-except counts unjustified breadth."""
    hits = _hits('try:\n    f()\n' + handler)
    assert hits['broad-except'] == [3]
    assert 'silent-except' not in hits


@pytest.mark.parametrize('src', [
    'try:\n    f()\nexcept OSError as e:\n    raise RuntimeError("x") from e',
    'try:\n    f()\nexcept Exception:  # boundary-ok: broad-except -- a hostile file must not end the run\n    raise',
    'try:\n    f()\nexcept Exception as e:  # noqa: BLE001 - read_text can raise encoding errors\n    raise e',
    'try:\n    import foo\nexcept Exception:\n    foo = None',
])
def test_broad_except_not_flagged(src):
    assert 'broad-except' not in _hits(src)


# lazy-cycle (BACK-2215): read from the import graph, not the per-file scanner.

def _package(root, files):
    pkg = root / 'pkg'
    pkg.mkdir()
    (pkg / '__init__.py').write_text('', encoding='utf-8')
    for name, body in files.items():
        (pkg / name).write_text(body, encoding='utf-8')
    return pkg


def test_lazy_cycle_site_is_the_deferred_back_import(tmp_path):
    pkg = _package(tmp_path, {
        'low.py': 'def helper():\n    from .high import top  # deferred upward import\n    return top()\n',
        'high.py': 'from .low import helper\n\n\ndef top():\n    return helper\n',
    })
    # the load-time edge high -> low closes the cycle too, but it is not a lazy site
    assert cb.lazy_cycle_sites(pkg, tmp_path) == {'pkg/low.py': [2]}


def test_lazy_cycle_ignores_a_downward_lazy_import(tmp_path):
    pkg = _package(tmp_path, {
        'low.py': 'def helper():\n    return 1\n',
        'high.py': 'from .low import helper\n\n\ndef top():\n    from .low import helper as h  # lazy, no cycle\n    return h()\n',
    })
    assert cb.lazy_cycle_sites(pkg, tmp_path) == {}


def test_lazy_cycle_boundary_ok_is_skipped(tmp_path):
    pkg = _package(tmp_path, {
        'low.py': 'def helper():\n    from .high import top  # boundary-ok: lazy-cycle -- test\n    return top()\n',
        'high.py': 'from .low import helper\n\n\ndef top():\n    return helper\n',
    })
    assert cb.lazy_cycle_sites(pkg, tmp_path) == {}


def test_main_names_the_lazy_cycle_fix(ratchet, capsys):
    assert ratchet({'lazy-cycle': {'reveal/x.py': [7]}}, {'lazy-cycle': {}}) == 1
    out = capsys.readouterr().out
    assert '[lazy-cycle] reveal/x.py: 0 -> 1  lines [7]' in out and 'move the function down a layer' in out


_BROAD = "try:\n    f()\nexcept Exception as exc:\n    {}\n"


# BACK-3165: a broad handler catches an OSError too, so a record field holding its text holds the host path.
@pytest.mark.parametrize('body', [
    "self.diagnostics['parse'] = {'status': 'unavailable', 'reason': str(exc)}",
    "record['reason'] = str(exc)",
    "entries.append({'message': f'{name} failed: {exc}'})",
    "rows.append(Record(reason=str(exc)))",
], ids=['dict', 'subscript', 'second-name-of-an-fstring', 'keyword'])
def test_a_record_field_of_a_broad_handler_is_flagged(body):
    assert _hits(_BROAD.format(body)).get('oserror-cause') == [4]


@pytest.mark.parametrize('src', [
    _BROAD.format("record['reason'] = failure_message(exc)"),
    _BROAD.format("record = {'reason': str(other)}"),
    _BROAD.format("logger.warning('failed', extra={'reason': str(exc)})"),
    _BROAD.format("record['reason'] = str(exc)  # boundary-ok: oserror-cause -- a socket error, no filename"),
    "try:\n    f()\nexcept ValueError as exc:\n    record['reason'] = str(exc)\n",
], ids=['failure_message', 'another-name', 'logging', 'boundary-ok', 'narrow-not-oserror'])
def test_a_record_field_without_the_text_is_not_flagged(src):
    assert 'oserror-cause' not in _hits(src)


def test_oserror_cause_resolves_module_level_exception_tuple():
    """BACK-2923: except _ENTRY_ERRORS as e where _ENTRY_ERRORS = (OSError, ...) is caught by oserror-cause."""
    src = (
        "_IO_ERRORS = (OSError, ValueError)\n"
        "_ALL_ERRORS = (*_IO_ERRORS, KeyError)\n"
        "def read(p):\n"
        "    try:\n"
        "        return open(p).read()\n"
        "    except _ALL_ERRORS as e:\n"
        "        return str(e)\n"
    )
    assert _hits(src) == {'oserror-cause': [7]}
    non_os = (
        "_PARSE_ERRORS = (ValueError, KeyError)\n"
        "def parse(x):\n"
        "    try:\n"
        "        return int(x)\n"
        "    except _PARSE_ERRORS as e:\n"
        "        return str(e)\n"
    )
    assert 'oserror-cause' not in _hits(non_os)
