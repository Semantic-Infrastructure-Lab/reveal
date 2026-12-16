"""Shared pytest fixtures and configuration for reveal test suite.

This module provides common fixtures for test isolation, temporary files,
and adapter registry management to prevent test pollution and reduce duplication.
"""

import dataclasses
import multiprocessing
import os
import pytest
import sys
import tempfile
import shutil
from pathlib import Path
from typing import Generator, List
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr


def _run_reveal_direct(*args):
    """Run reveal in-process to avoid subprocess startup overhead.

    Equivalent to subprocess.run([sys.executable, '-m', 'reveal.main'] + list(args))
    but 10-20x faster: no interpreter startup, warm tree-sitter cache across calls.

    Returns an object with .returncode, .stdout, .stderr attributes.
    Safe for use within a single xdist worker (tests in a worker run serially).
    """
    from reveal.main import main

    old_argv = sys.argv
    sys.argv = ['reveal'] + [str(a) for a in args]
    buf_out = StringIO()
    buf_err = StringIO()
    rc = 0
    try:
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            try:
                main()
            except SystemExit as e:
                rc = e.code if isinstance(e.code, int) else 0
    finally:
        sys.argv = old_argv

    class _Result:
        __slots__ = ('returncode', 'stdout', 'stderr')

        def __init__(self, returncode, stdout, stderr):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    return _Result(rc, buf_out.getvalue(), buf_err.getvalue())


# The keys of the invalid-request document a refused request answers in JSON mode: the envelope and the error, no
# answer data (declared._invalid_answer).
_INVALID_REQUEST_KEYS = frozenset({'contract_version', 'type', 'source', 'source_type', 'meta', 'error'})


def invalid_request_document(result):
    """The invalid-request JSON document of a refused request (exit 2, the one ``invalid_request`` error, nothing of
    an answer beside it), or None. A refusal answers no part of the request; in JSON mode it says so in this document
    on stdout, on every noun and on a path read (BACK-2756), where stdout used to be empty."""
    import json
    if result.returncode != 2:
        return None
    try:
        document = json.loads(result.stdout)
    except ValueError:
        return None
    if not isinstance(document, dict) or not set(document) <= _INVALID_REQUEST_KEYS:
        return None
    errors = (document.get('meta') or {}).get('errors') or []
    return document if [error.get('code') for error in errors] == ['invalid_request'] and document.get('error') else None


def refused_without_answer(result, fmt: str) -> bool:
    """A refused request printed no answer: empty stdout in text mode, the invalid-request document alone in JSON."""
    return result.stdout == '' if fmt != 'json' else invalid_request_document(result) is not None


def without_retirement_notes(answer):
    """*answer* without its ``retired_spelling`` warnings: what a legacy spelling answers besides its note.
    api.query notes legacy spellings as the CLI does (BACK-2654), so answers given in a legacy and a canonical
    spelling compare equal once the note -- the designed difference -- is set aside."""
    meta = answer.get('meta') if isinstance(answer, dict) else None
    if isinstance(meta, dict) and isinstance(meta.get('warnings'), list):
        meta['warnings'] = [w for w in meta['warnings'] if not (isinstance(w, dict) and w.get('code') == 'retired_spelling')]
    return answer


def _assert_same_answer_source_spelling(*answers):
    """Compare every field; normalize only the source path's separator spelling and set aside the URI request's own note
    (BACK-2716), which each transport says in its own form."""
    from reveal.utils.path_utils import to_posix
    first, *rest = (without_request_notes(answer) for answer in answers)
    expected = {**first, 'source': to_posix(first['source'])}
    for answer in rest:
        assert {**answer, 'source': to_posix(answer['source'])} == expected


def _run_reveal_in(cwd, *args, stdin=None):
    """_run_reveal_direct from *cwd*, with *stdin* (a str) as sys.stdin: the in-process form of
    ``subprocess.run([sys.executable, '-m', 'reveal', *args], cwd=cwd, input=stdin)``, for tests
    that do not test the process itself (BACK-2144: a spawn per call made such files ~60 s)."""
    saved_cwd, saved_stdin = os.getcwd(), sys.stdin
    os.chdir(cwd)
    if stdin is not None:
        sys.stdin = StringIO(stdin)
    try:
        return _run_reveal_direct(*args)
    finally:
        os.chdir(saved_cwd)
        sys.stdin = saved_stdin


def sliced_structure(analyzer, head=None, tail=None, range=None, **kwargs) -> dict:
    """``analyzer``'s structure cut as ``reveal FILE --head N`` cuts it (BACK-1548).

    An analyzer never sees --head/--tail/--range; the caller cuts its result.
    """
    structure = analyzer.get_structure(**kwargs)
    analyzer.cut_structure(structure, head, tail, range)
    return structure


def native(posix_path: str) -> str:
    """Convert a POSIX path string to the platform-native string form.

    Use this in assertions that compare path strings from production code,
    which stores paths using ``str(Path(...))``.  On Linux the result is
    identical to the input; on Windows forward slashes become backslashes.

    Example::

        assert result['file'] == native('/fake/x.py')
        assert native('src/main.py') in structure['path']
    """
    return str(Path(posix_path))


# A patch made in the test process (a dying worker, a call counter) reaches a pool worker
# only when the worker is forked from it. Python 3.14 on Linux (forkserver) and macOS and
# Windows (spawn) do not fork by default, so such a test fails there, or passes without
# seeing the workers at all (991424a3; reveal:// rule V036 finds them).
needs_forked_workers = pytest.mark.skipif(
    multiprocessing.get_context().get_start_method() != "fork",
    reason="the default pool does not fork, so a patch in this process never reaches its workers",
)


# Adapters that only tests register, never `import reveal.adapters`: a mock 'test'
# adapter, and the scaffold 'demo' adapter that tests/test_demo_adapter.py imports.
# Whether they are in the registry depends on which tests ran first in the process.
TEST_ONLY_SCHEMES = frozenset({'test', 'demo'})


def production_schemes() -> List[str]:
    """Registered adapter schemes, minus the ones only tests register."""
    from reveal import adapters  # noqa: F401  (registers every production adapter)
    from reveal.adapters.base import list_supported_schemes
    return sorted(s for s in list_supported_schemes() if s not in TEST_ONLY_SCHEMES)


@pytest.fixture
def hosted() -> Generator[None, None, None]:
    """Run the test inside one host request.

    Request-owned validated caches (the calls callers and reference indexes) are read and
    stored only inside a host request (BACK-2109, BACK-2474); a test of their warm reuse,
    eviction or stored content needs one.
    """
    from reveal.utils.request_cache import host_request
    with host_request():
        yield


@pytest.fixture
def settled_hints(monkeypatch):
    """Every one-time breadcrumb hint counts as already shown.

    ``_show_hint_once`` and ``_show_breadcrumb_hint_once`` remember what they printed under the
    user data directory, so in a fresh home (CI) the first breadcrumb run of a test prints lines
    the second run suppresses, while a developer's home has seen them all and both runs match.
    A test that compares two breadcrumb runs as one answer needs this fixture, or it passes
    locally and fails on every CI job.
    """
    monkeypatch.setattr('reveal.utils.breadcrumbs._show_hint_once', lambda hint_id, lines: False)
    monkeypatch.setattr('reveal.utils.breadcrumbs._show_breadcrumb_hint_once', lambda: None)


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for test files.

    Automatically cleaned up after test completes.

    Example:
        def test_file_creation(temp_dir):
            test_file = temp_dir / "test.txt"
            test_file.write_text("content")
            assert test_file.exists()
    """
    tmp = tempfile.mkdtemp()
    try:
        yield Path(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def temp_file(temp_dir: Path) -> Generator[Path, None, None]:
    """Create a temporary file in a temporary directory.

    File is empty by default. Test can write content as needed.
    Automatically cleaned up after test completes.

    Example:
        def test_file_reading(temp_file):
            temp_file.write_text("test content")
            result = process_file(temp_file)
            assert result == "test content"
    """
    file_path = temp_dir / "test_file.txt"
    file_path.touch()
    yield file_path


@pytest.fixture
def sample_python_code() -> str:
    """Provide sample Python code for testing analyzers.

    Returns well-formed Python code with functions, classes, and imports.
    Useful for analyzer and parser tests.
    """
    return '''"""Sample module for testing."""

import os
from typing import List


class Calculator:
    """A simple calculator class."""

    def __init__(self):
        self.result = 0

    def add(self, x: int, y: int) -> int:
        """Add two numbers."""
        return x + y

    def multiply(self, x: int, y: int) -> int:
        """Multiply two numbers."""
        return x * y


def process_data(items: List[str]) -> List[str]:
    """Process a list of items."""
    return [item.upper() for item in items]


if __name__ == "__main__":
    calc = Calculator()
    print(calc.add(2, 3))
'''


@pytest.fixture
def sample_javascript_code() -> str:
    """Provide sample JavaScript code for testing analyzers."""
    return '''/**
 * Sample JavaScript module for testing
 */

class Calculator {
  constructor() {
    this.result = 0;
  }

  add(x, y) {
    return x + y;
  }

  multiply(x, y) {
    return x * y;
  }
}

function processData(items) {
  return items.map(item => item.toUpperCase());
}

module.exports = { Calculator, processData };
'''


@pytest.fixture
def sample_json_data() -> dict:
    """Provide sample JSON data structure for testing."""
    return {
        "name": "test_project",
        "version": "1.0.0",
        "dependencies": {
            "requests": "^2.28.0",
            "pytest": "^7.0.0"
        },
        "config": {
            "debug": False,
            "timeout": 30,
            "retries": 3
        }
    }


# Nests five levels (if > for > else-if > while > if), so every function clears the hotspot
# "depth > 4" cut; four levels cleared it only while a construct's keyword token counted too (BACK-2543).
_PROBE_COMPLEX = '''
def complex_{i}(x, y=0):
    total = 0
    if x > 0:
        if x > 10:
            if x > 100:
                return "huge"
            return "big"
        for k in range(x):
            if k % 2 == 0:
                total += k
            elif k % 3 == 0:
                total -= k
            else:
                while total > 50:
                    if total % 7 == 0:
                        total -= 1
                    total //= 2
    elif x < 0:
        while x < 0:
            x += 1
    try:
        total += int(os.getenv("N{i}", "0"))
    except ValueError:
        pass
    return total + y
'''


def write_gitignore_probe_files(root: Path) -> List[str]:
    """Populate *root* for --no-gitignore probes (BACK-1386); returns the paths to commit.

    Everything named *ignored* is git-ignored, and each file gives a different walker
    something to see: a Protocol (contracts), env/subprocess (surface, testability),
    imports (imports/deps/depends/architecture), a complex function (hotspots), the
    callee of a.a (trace), a patched test (patches/testability) and a doc (markdown).
    The caller runs `git init` and commits the returned paths.
    """
    (root / 'a.py').write_text('from ignored import helper\n\n\ndef a():\n    return helper()\n',
                               encoding='utf-8')
    (root / 'a.md').write_text('# Title\n\nTracked doc.\n', encoding='utf-8')
    (root / 'tests').mkdir(exist_ok=True)
    (root / 'tests' / 'test_a.py').write_text(
        'from a import a\n\n\ndef test_a():\n    assert a() is not None\n', encoding='utf-8')
    tangled = '\n'.join(
        f'    if x == {i}:\n        x += {i}\n    elif x > {i} and x < {i * 3 + 1}:\n        x -= 1'
        for i in range(12))
    (root / 'ignored.py').write_text(
        'import os\nimport subprocess\nfrom typing import Protocol\n\nimport a\n\n\n'
        'class Probe(Protocol):\n    def run(self) -> int: ...\n\n\n'
        "def helper():\n    subprocess.run(['true'])\n    return os.environ['PROBE_ENV']\n\n\n"
        'def b():\n    return a.a()\n\n\n'
        f'def tangled(x):\n{tangled}\n    return x\n', encoding='utf-8')
    (root / 'tests' / 'test_ignored.py').write_text(
        "from unittest import mock\n\n\n@mock.patch('a.helper')\ndef test_b(m):\n    assert m\n",
        encoding='utf-8')
    (root / 'ignored.md').write_text('# Ignored\n\nIgnored doc.\n', encoding='utf-8')
    (root / '.gitignore').write_text('*ignored*\n', encoding='utf-8')
    return ['a.py', 'a.md', 'tests/test_a.py', '.gitignore']


@pytest.fixture(scope="session")
def flag_probe_corpus(tmp_path_factory) -> Path:
    """A small Python project that overflows every default cap the flag-matrix probes lift.

    Replaces probing reveal's own reveal/ and reveal/adapters trees (BACK-1451): those
    cost 6-59s per probe and ran baseline + changed. Sized past each cap a probe relies
    on: 30 complex modules (hotspot/overview/stats/ast top-N), 8 subpackages
    (architecture's top=5 components), a pyproject.toml so depends:// resolves the
    chained imports, and 3 patches per production function (testability's
    min_patches=3, top=20 groups; patches:// cap). Layout: <root>/pkg, <root>/tests.
    """
    root = tmp_path_factory.mktemp("flag_probe_corpus")
    pkg, tests, subpackages = root / "pkg", root / "tests", 8
    tests.mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "pkg"\nversion = "0"\n', encoding="utf-8")
    for s in range(subpackages):
        (pkg / f"sub{s}").mkdir(parents=True)
        (pkg / f"sub{s}" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for i in range(30):
        sub = f"sub{i % subpackages}"
        src = "import os\nimport json\n"
        if i:
            src += f"from pkg.sub{(i - 1) % subpackages} import mod{i - 1}\n"
        src += _PROBE_COMPLEX.format(i=i)
        src += f"\n\ndef helper_{i}():\n"
        src += (f"    return complex_{i}(1) + mod{i - 1}.helper_{i - 1}()\n" if i
                else f"    return complex_{i}(1)\n")
        src += (f"\n\nclass Thing{i}:\n    def run(self):\n        return helper_{i}()\n\n"
                f"    def dump(self):\n        return json.dumps({{'i': {i}}})\n")
        (pkg / sub / f"mod{i}.py").write_text(src, encoding="utf-8")
        test = f"from unittest.mock import patch\nfrom pkg.{sub} import mod{i}\n"
        for t in range(3):
            test += (f"\n\n@patch('pkg.{sub}.mod{i}.complex_{i}', return_value={t})\n"
                     f"def test_complex_{i}_{t}(complex_fn):\n"
                     f"    assert mod{i}.complex_{i}({t}) == {t}\n")
        (tests / f"test_mod{i}.py").write_text(test, encoding="utf-8")
    return root


# Registry isolation fixtures
# These would require understanding reveal's adapter registry internals
# Placeholder for future implementation:
#
# @pytest.fixture
# def isolated_adapter_registry():
#     """Isolate adapter registry for tests that modify it.
#
#     Saves registry state before test, restores after.
#     Prevents pollution from tests that register adapters.
#     """
#     # TODO: Implement registry save/restore
#     # from reveal.adapters.base import _adapter_registry
#     # original_state = _adapter_registry.copy()
#     # yield
#     # _adapter_registry.clear()
#     # _adapter_registry.update(original_state)
#     pass


# Test markers (also defined in pyproject.toml)
def pytest_configure(config):
    """Register custom markers."""
    config.pluginmanager.register(_UntilCutDeselection(), "reveal-until-cut-deselection")
    config.addinivalue_line("markers", "unit: fast unit tests (< 0.1s each)")
    config.addinivalue_line("markers", "integration: integration tests (subprocess-based, slower)")
    config.addinivalue_line("markers", "slow: tests taking > 1s each")
    config.addinivalue_line("markers", "real_worker_pool: needs reveal's own ProcessPoolExecutor "
                            "(clears the suite-wide REVEAL_MAX_WORKERS=1)")
    config.addinivalue_line("markers", "disk_cache: reads reveal's disk cache back; the test runs with "
                            "REVEAL_DISK_CACHE unset whatever the ambient env says (BACK-1677)")
    # xdist already saturates the cores; reveal's internal pools on top only add contention
    # (flag-matrix tests: 178s -> 103s). Explicit developer overrides win.
    os.environ.setdefault("REVEAL_MAX_WORKERS", "1")


_SHARD_DURATIONS = Path(__file__).with_name("windows_test_durations.json")


def _recorded_file_costs():
    """{test file: Windows worker-seconds} from tests/windows_test_durations.json (BACK-1747)."""
    import json
    return json.loads(_SHARD_DURATIONS.read_text(encoding="utf-8"))["files"]


def shard_files(files, total, costs):
    """Assign each test file to one of *total* shards: heaviest first, to the lightest shard.

    A file missing from *costs* counts as the median recorded cost, so a new file lands
    somewhere sensible until the record is regenerated. Ties break on crc32 of the path (stable
    across runs and platforms, unlike hash()), so the result depends only on the set of files.
    Returns {file: 0-based shard index}.
    """
    import statistics
    import zlib
    default = statistics.median(costs.values()) if costs else 1.0
    order = sorted(set(files), key=lambda f: (-costs.get(f, default), zlib.crc32(f.encode()), f))
    load = [0.0] * total
    assignment = {}
    for name in order:
        lightest = min(range(total), key=lambda i: (load[i], i))
        assignment[name] = lightest
        load[lightest] += costs.get(name, default)
    return assignment


class _UntilCutDeselection:
    """`until_cut` tests checked a retired spelling while it still answered. Since the cut (BACK-2718) it is refused, so
    they are deselected until BACK-2939 deletes them with the code they exercised. A plugin of its own, so the shard
    hook below stays a pure partition of what it is given."""

    @staticmethod
    def pytest_collection_modifyitems(config, items):
        retired = [item for item in items if item.get_closest_marker("until_cut")]
        if retired:
            config.hook.pytest_deselected(items=retired)
            items[:] = [item for item in items if not item.get_closest_marker("until_cut")]


def pytest_collection_modifyitems(config, items):
    """REVEAL_TEST_SHARD=i/n keeps only shard i of n (1-based), split by test file.

    CI splits the Windows legs in two: they ran the suite in ~20 min against 7-9 min
    on Linux/macOS, so they alone set the run's wall time. Whole files stay together
    (module fixtures run once). Files are balanced by their recorded Windows cost
    (tests/windows_test_durations.json, regenerated with scripts/windows_test_durations.py);
    crc32 of the path split them 980 s / 3526 s. Unset, everything runs.
    """
    spec = os.environ.get("REVEAL_TEST_SHARD")
    if not spec:
        return
    index, total = (int(part) for part in spec.split("/"))
    if not 1 <= index <= total:
        raise pytest.UsageError(f"REVEAL_TEST_SHARD={spec}: want i/n with 1 <= i <= n")
    test_files = [item.nodeid.split("::", 1)[0] for item in items]
    owner = shard_files(test_files, total, _recorded_file_costs())
    keep, drop = [], []
    for item, test_file in zip(items, test_files):
        (keep if owner[test_file] == index - 1 else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


@pytest.fixture(autouse=True)
def _serial_workers_unless_pool_test(request, monkeypatch):
    if request.node.get_closest_marker("real_worker_pool"):
        monkeypatch.delenv("REVEAL_MAX_WORKERS", raising=False)


_CHECKOUT = Path(__file__).resolve().parents[1]


def _is_checkout_scan_root(root) -> bool:
    """True when ``root`` is the checkout or one of its ancestors (a scan there walks the repo)."""
    return _CHECKOUT.is_relative_to(Path(root).resolve())


@pytest.fixture(autouse=True)
def _checkout_scan_guard(request, monkeypatch):
    """Fail a test whose imports/depends request resolves its scan root at the checkout or above
    (BACK-2159). Since the ``scope=root`` default (BACK-1054 S2) a fixture or a ``reveal/`` path
    under the checkout walks and resolves the whole repo: 3.4 s instead of 0.21 s per call, and the
    pytest CPU rose 30%. Copy the fixture to ``tmp_path_factory`` or add ``&scope=path``; a test
    that really exercises repo-root resolution carries ``@pytest.mark.scans_checkout``. In-process
    only: a scan in a spawned ``python -m reveal`` is not seen."""
    from reveal.analyzers.imports import resolution
    real = resolution.choose_scan_root
    hits = []

    def watched(target, raw_root=None):
        chosen = real(target, raw_root)
        if _is_checkout_scan_root(chosen.root):
            hits.append(f"{target} -> {chosen.root} ({chosen.source})")
        return chosen

    monkeypatch.setattr(resolution, "choose_scan_root", watched)
    yield
    if hits and not request.node.get_closest_marker("scans_checkout"):
        pytest.fail(
            "scan root resolved at the checkout (scope=root walks the whole repo): "
            + "; ".join(hits[:3])
            + " -- add &scope=path, copy the fixture to tmp_path_factory, or mark the test "
            "@pytest.mark.scans_checkout (BACK-2159)",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _disk_cache_marker(request, monkeypatch):
    """``@pytest.mark.disk_cache`` (BACK-1677): the test reads the disk cache back, so it needs
    the cache ON. ci-local.sh and wt-check.sh export REVEAL_DISK_CACHE=0 for the whole run, which
    made such tests fail only there. The marker removes the ambient switch; tests that exercise
    the switch itself still setenv it explicitly. tests/test_disk_cache_marker_guard.py fails a
    test file that points the cache at a dir without marking itself or naming the switch."""
    if request.node.get_closest_marker("disk_cache"):
        monkeypatch.delenv("REVEAL_DISK_CACHE", raising=False)


# Module-level caches that outlive a test inside an xdist worker (BACK-1440). Three leaks so
# far: I002 `_graph_cache` (Windows TestI002Preload got {}), `cli.defaults._parser_defaults`
# (fixed at source, lru_cache(1)), and the adapter registry (test plugin adapters). Anything
# keyed by a path or env-derived value belongs here. A module that no test has imported yet has
# nothing cached, so only ``sys.modules`` is consulted: the fixture never imports (cheap, and it
# cannot change which modules a test sees loaded). A listed name that no longer exists fails the
# fixture loudly, so renames cannot silently drop a cache from the sweep.
_MODULE_CACHES = (
    ('reveal.config', '_path_resolve_cache'),
    ('reveal.utils.path_utils', '_marker_root_cache'),
    ('reveal.core.treesitter_parse', '_parse_recent'),
    ('reveal.core.disk_cache', '_ns_counts'),
    ('reveal.rules.imports.I002', '_graph_cache'),
    ('reveal.rules.imports.I003', '_config_cache'),
    ('reveal.rules.imports._dep_reconciliation', '_scan_cache'),
    ('reveal.rules.scan_caches', '_preload_failures'),
    ('reveal.rules', '_effective_codes_cache'),
    ('reveal.rules.links.L001', '_anchor_cache'),
    ('reveal.rules.maintainability.M102', '_import_cache'),
    ('reveal.rules.urls.U502', '_pyproject_dir_cache'),
    ('reveal.rules.urls.U502', '_canonical_url_cache'),
    ('reveal.rules.duplicates.D005', '_project_index'),
    ('reveal.rules.types.T006', '_project_index'),
    ('reveal.adapters.calls.index', '_INDEX_CACHE'),
    ('reveal.adapters.calls.index', '_CALLEE_CACHE'),
    ('reveal.analyzers.imports.build_cache', '_GRAPH_MEMO'),
    ('reveal.analyzers.imports.bindings', '_BOUND_NAMES'),
    ('reveal.analyzers.imports.javascript', '_TSCONFIG_FIND_CACHE'),
    ('reveal.analyzers.imports.javascript', '_TSCONFIG_ALIAS_CACHE'),
    ('reveal.analyzers.imports.javascript', '_WORKSPACE_PACKAGES_CACHE'),
    ('reveal.analyzers.imports.python', '_python_project_inventory'),
    ('reveal.analyzers.imports.rust', '_rust_crate_inventory'),
    ('reveal.analyzers.imports.generic', '_ruby_gem_inventory'),
    # ImportsDiskCache in-process layers, keyed by absolute path (BACK-2083).
    ('reveal.analyzers.imports.python', '_IMPORTS_CACHE'),
    ('reveal.analyzers.imports.javascript', '_IMPORTS_CACHE'),
    ('reveal.analyzers.imports.go', '_IMPORTS_CACHE'),
    ('reveal.analyzers.imports.rust', '_IMPORTS_CACHE'),
    ('reveal.analyzers.imports.zig', '_IMPORTS_CACHE'),
    ('reveal.analyzers.imports.generic', '_IMPORTS_CACHE'),
)


def _clear_module_caches():
    for mod_name, attr in _MODULE_CACHES:
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        cache = getattr(mod, attr)
        (cache.cache_clear if hasattr(cache, 'cache_clear') else cache.clear)()


@pytest.fixture(autouse=True)
def _reset_module_caches():
    """Start and end every test with the module-level caches empty (BACK-1440)."""
    _clear_module_caches()
    yield
    _clear_module_caches()


@pytest.fixture(autouse=True)
def _reset_gitignore_state():
    """--no-gitignore is process state (BACK-1386): a test that runs apply_global_flags
    with it, or a cached `git ls-files` answer for a reused tmp repo, must not leak into
    the next test in the same worker."""
    from reveal.utils.gitignore import clear_cache, set_gitignore_enabled
    set_gitignore_enabled(True)
    clear_cache()
    yield
    set_gitignore_enabled(True)
    clear_cache()


@pytest.fixture(autouse=True)
def _reset_provenance_state():
    """--provenance is process state (BACK-2086): a test that runs a CLI with it, or sets it
    directly, must not make the next test in the same worker print an `execution` block."""
    from reveal.utils.json_utils import set_provenance_enabled
    set_provenance_enabled(False)
    yield
    set_provenance_enabled(False)


# Test files that still type a retiring spelling (BACK-2938), one path per line. Every other file, a new one included,
# runs with the retirement table as the cut leaves it, so a retiring spelling there is refused. The list only shrinks
# (tests/test_cut_pending_ratchet_back2938.py). A test in an unlisted file that checks a retiring spelling itself carries
# `@pytest.mark.until_cut`. An unlisted test that is refused a spelling fails even if its assertions pass (a test that
# compares answers, or returns early on a non-zero exit, would pass on the refusal): one that means to be refused carries
# `@pytest.mark.expects_refusal`. In-process only: a `reveal` subprocess keeps the shipped stages.
CUT_PENDING_FILE = Path(__file__).parent / 'cut_pending.txt'
CUT_PENDING = frozenset(CUT_PENDING_FILE.read_text(encoding='utf-8').split())
_CUT_REFUSED = pytest.StashKey[list]()  # the spellings an unlisted test was refused without meaning to be
_CUT_SHIPPED = pytest.StashKey[dict]()  # the retirement rows to put back after an unlisted test


@pytest.fixture(scope='session')
def _cut_table():
    """The rows as shipped, the same rows at the error stage, and the generated-row hook at the error stage."""
    from reveal.cli import invocation
    shipped = dict(invocation.RETIREMENTS)
    errored = {key: dataclasses.replace(row, stage='error') for key, row in shipped.items()}
    generated = invocation._shared_name_retirement

    def generated_at_error(key):
        row = generated(key)
        return row and dataclasses.replace(row, stage='error')
    return shipped, errored, generated_at_error


@pytest.fixture(autouse=True)
def _cut_stage(request, monkeypatch, _cut_table):
    listed = request.path.relative_to(request.config.rootpath).as_posix() in CUT_PENDING
    if listed or request.node.get_closest_marker('until_cut'):
        yield
        return
    from reveal.cli import invocation
    shipped, errored, generated_at_error = _cut_table
    request.node.stash[_CUT_SHIPPED] = shipped
    invocation.RETIREMENTS.update(errored)  # in place: other modules hold the dict itself
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    monkeypatch.setattr(invocation, '_shared_name_retirement', generated_at_error)
    refused = []
    build_error = invocation.RetiredSpellingError.__init__

    def record(error, key, entry):
        if key not in shipped or shipped[key].stage != 'error':  # already refused as shipped: not a pending spelling
            refused.append(key)
        build_error(error, key, entry)
    monkeypatch.setattr(invocation.RetiredSpellingError, '__init__', record)
    if not request.node.get_closest_marker('expects_refusal'):
        request.node.stash[_CUT_REFUSED] = refused
    yield
    if refused and not request.node.get_closest_marker('expects_refusal'):
        pytest.fail(_refusal_message(refused), pytrace=False)


def _refusal_message(refused):
    return f'retiring spelling refused during this test: {sorted(set(refused))}'


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """Restore the rows after every fixture has finished: a test's own `monkeypatch.setitem` on the table saves
    an errored row and puts it back when it is undone, which leaked into later tests on the same worker."""
    try:
        return (yield)
    finally:
        shipped = item.stash.get(_CUT_SHIPPED, None)
        if shipped is not None:
            from reveal.cli import invocation
            invocation.RETIREMENTS.update(shipped)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """An `xfail` mark absorbs the teardown failure above, so the refusal is put back as an error."""
    report = yield
    refused = item.stash.get(_CUT_REFUSED, None)
    if refused and report.when == 'teardown' and hasattr(report, 'wasxfail'):
        del report.wasxfail
        report.outcome, report.longrepr = 'failed', _refusal_message(refused)
    return report


# The one note of a retiring URI request (BACK-2716): only the URI spelling carries it, so a parity check between a URI
# request and its subcommand twin compares everything else.
import re as _re
_REQUEST_NOTE_TEXT = _re.compile(r'^(?:note: )?an? \w+:// (?:request|query string) is deprecated(?: and works until \d+\.0)?; use ')


def is_request_note(entry) -> bool:
    """Whether a ``meta.warnings`` entry is that note."""
    return (isinstance(entry, dict) and entry.get('code') == 'retired_spelling'
            and bool(_REQUEST_NOTE_TEXT.search(str(entry.get('message')))))


def is_tool_note(entry) -> bool:
    """Whether a ``meta.warnings`` entry is the note of a replaced MCP tool (BACK-2872): only that transport says it."""
    return (isinstance(entry, dict) and entry.get('code') == 'retired_spelling'
            and str(entry.get('field')).startswith('mcp:'))


def without_request_notes(document):
    """A copy of a JSON answer without the notes only its spelling or transport carries: the URI request's own note and a
    replaced MCP tool's (nothing else is touched)."""
    import copy
    result = copy.deepcopy(document)
    for key in ('meta', 'metadata'):  # imports' metadata is an alias of meta (BACK-2601): both carry the note
        meta = result.get(key) if isinstance(result, dict) else None
        if isinstance(meta, dict) and isinstance(meta.get('warnings'), list):
            meta['warnings'] = [w for w in meta['warnings'] if not (is_request_note(w) or is_tool_note(w))]
    return result


def without_request_note_lines(text: str) -> str:
    """Stderr or text output without the request note's line."""
    return ''.join(line for line in text.splitlines(keepends=True) if not _REQUEST_NOTE_TEXT.search(line))


def covered_note_text(line):
    """A stderr line that is the note of a ``param:``/``value:`` spelling the URI's request note replaces (BACK-2716)."""
    from reveal.cli.invocation import RETIREMENTS, request_note_covers
    return any(line == f'note: {entry.text}\n' for key, entry in RETIREMENTS.items() if request_note_covers(key))


def without_covered_notes(document):
    """The subcommand's JSON answer without the per-spelling notes the URI's one request note replaces: the URI twin names
    that spelling inside the request note's own replacement instead (nothing else is touched)."""
    import copy
    from reveal.cli.invocation import request_note_covers
    result = copy.deepcopy(document)
    meta = result.get('meta') if isinstance(result, dict) else None
    if isinstance(meta, dict) and meta.get('warnings'):
        meta['warnings'] = [w for w in meta['warnings'] if not (
            w.get('code') == 'retired_spelling' and request_note_covers(str(w.get('field'))))]
    return result


def subcommand_twin(subcommand_doc, uri_doc):
    """The subcommand's JSON answer as it compares with ``without_request_notes(uri_doc)``: without the per-spelling
    notes the URI's request note replaces, unless the URI said none (a retiring word with no canonical form, BACK-2751),
    in which case the URI says each spelling's own row and both answers keep them."""
    meta = uri_doc.get('meta') if isinstance(uri_doc, dict) else None
    said = isinstance(meta, dict) and any(is_request_note(w) for w in meta.get('warnings') or [])
    return without_covered_notes(subcommand_doc) if said else subcommand_doc


_SPELLED_LABEL = _re.compile(r'^Error \((?:reveal ([\w-]+)|([\w-]+)://)\): ', _re.MULTILINE)


def without_spelled_label(stderr: str) -> str:
    """The error line's label echoes the spelling, ``Error (reveal NAME)`` or ``Error (NAME://)``, as the note does, so a
    twin comparison reads the line with its label as ``Error (NAME)`` (BACK-2749, Scott 2026-12-01; COMMAND_MODEL
    "Legacy operations": only the spelling and its note differ). test_error_label_spelling_back2749 asserts each label."""
    return _SPELLED_LABEL.sub(lambda m: f'Error ({m.group(1) or m.group(2)}): ', stderr)


def twin_stderr(text: str) -> str:
    """Stderr without the request note, without the notes of spellings that request note replaces, and with the
    error line's spelled label read as ``Error (NAME)`` (``without_spelled_label``)."""
    return ''.join(line for line in without_spelled_label(without_request_note_lines(text)).splitlines(keepends=True)
                   if not covered_note_text(line))


_MCP_REQUEST_NOTE = _re.compile(r'\[note: an? \w+:// (?:request|query string) is deprecated(?: and works until \d+\.0)?; use [^\n]*\]\n?')


_MCP_TOOL_NOTE = _re.compile(r'\n?\[note: reveal_(?:query|trace|review) is deprecated(?: and works until \d+\.0)?; use [^\n]*\]')


def without_mcp_tool_note(text: str) -> str:
    """An MCP tool result without a replaced tool's ``[note: ...]`` line (BACK-2872). The note follows the answer, so
    compare the result with its trailing newlines stripped."""
    return _MCP_TOOL_NOTE.sub('', text)


def without_mcp_request_note(text: str) -> str:
    """An MCP tool result without the request note's ``[note: ...]`` block (BACK-2716) and a replaced tool's own
    (BACK-2872)."""
    return _MCP_REQUEST_NOTE.sub('', without_mcp_tool_note(text))


@pytest.fixture(scope='session')
def _parity_project_dir(tmp_path_factory) -> tuple[Path, Path, Path]:
    """Session-scoped read-only fixture tree for ``test_declared_parity_back2053.project`` (BACK-2906).

    Building Claude/Codex homes, SQLite DB, OpenPyXL workbook and a pygit2 repo once per worker removes
    ~300ms of per-test disk I/O across all parity tests. Callers that mutate the tree must restore it in
    a ``finally`` block.
    """
    import sqlite3
    from contextlib import closing
    import pygit2
    from claude_session_fixture import build_claude_home
    from codex_session_fixture import build_codex_home
    from test_declared_parity_back2053 import APP
    from test_retirements_back2066 import sample_workbook

    base = tmp_path_factory.mktemp('parity_project')
    claude = build_claude_home(base / 'home')
    codex = build_codex_home(base / 'codex-home')
    with closing(sqlite3.connect(base / 'app.db')) as connection, connection:
        connection.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY);'
                                 'CREATE TABLE posts(id INTEGER, user_id INTEGER REFERENCES users(id));'
                                 'INSERT INTO posts VALUES (1, 9);')
    sample_workbook(base)
    root = base / 'proj'
    (root / 'tests').mkdir(parents=True)
    (root / 'app.py').write_text(APP, encoding='utf-8')
    (root / 'data.json').write_text('{"items": [1, 2]}', encoding='utf-8')
    (root / 'tests' / 'test_app.py').write_text(
        'from app import serve\n\n\ndef test_serve():\n    assert serve("") is None\n', encoding='utf-8')
    repo = pygit2.init_repository(str(root))
    for file in ('app.py', 'data.json', 'tests/test_app.py'):
        repo.index.add(file)
    repo.index.write()
    sig = pygit2.Signature('Fixture', 'fixture@example.com', 1700000000, 0)
    repo.create_commit('HEAD', sig, sig, 'fixture', repo.index.write_tree(), [])
    return base, claude, codex


@pytest.fixture(scope='session')
def _conformance_workspace_dir(tmp_path_factory) -> tuple[Path, Path, Path]:
    """Session-scoped read-only fixture tree for ``test_vocabulary_conformance_back2654.workspace`` (BACK-2906).

    Shared across conformance and backstop test modules; any test that writes temporary files into it
    must remove them in a ``finally`` block.
    """
    import sqlite3
    from contextlib import closing
    import pygit2
    from claude_session_fixture import build_claude_home
    from codex_session_fixture import build_codex_home
    from test_declared_parity_back2053 import APP
    from test_retirements_back2066 import SOURCE, commit_sample, sample_database, sample_workbook

    base = tmp_path_factory.mktemp('conformance_ws')
    claude = build_claude_home(base / 'home')
    codex = build_codex_home(base / 'codex-home')
    with closing(sqlite3.connect(base / 'app.db')) as connection, connection:
        connection.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY);'
                                 'CREATE TABLE posts(id INTEGER, user_id INTEGER REFERENCES users(id));'
                                 'INSERT INTO posts VALUES (1, 9);')
    root = base / 'proj'
    (root / 'tests').mkdir(parents=True)
    (root / 'app.py').write_text(APP, encoding='utf-8')
    (root / 'data.json').write_text('{"items": [1, 2]}', encoding='utf-8')
    (root / 'rows.json').write_text('[{"name": "a", "n": 1}, {"name": "b", "n": 2}]', encoding='utf-8')
    (root / 'guide.md').write_text('---\ntitle: Guide\nn: 3\n---\n# Guide\n\nBody text.\n', encoding='utf-8')
    (root / 'tests' / 'test_app.py').write_text(
        'from app import serve\n\n\ndef test_serve():\n    assert serve("") is None\n', encoding='utf-8')
    repo = pygit2.init_repository(str(root))
    for file in ('app.py', 'data.json', 'tests/test_app.py'):
        repo.index.add(file)
    repo.index.write()
    signature = pygit2.Signature('Fixture', 'fixture@example.com', 1700000000, 0)
    repo.create_commit('HEAD', signature, signature, 'fixture', repo.index.write_tree(), [])
    sample = base / 'sample' / 'sample.py'
    sample.parent.mkdir()
    sample.write_text(SOURCE, encoding='utf-8')
    (sample.parent / 'test_sample.py').write_text(
        'from unittest import mock\n\n\n@mock.patch("sample.os.getcwd")\ndef test_it(m):\n    assert m\n', encoding='utf-8')
    (sample.parent / 'rows.json').write_text('[{"n": 1}, {"n": 2}]', encoding='utf-8')
    sample_database(sample.parent)
    sample_workbook(sample.parent)
    sample_workbook(base)
    commit_sample(sample)
    return base, claude, codex


@pytest.fixture(scope='session')
def _rich_workspace_dir(tmp_path_factory, _conformance_workspace_dir: tuple[Path, Path, Path]) -> tuple[Path, Path, Path]:
    """Session-scoped read-only enriched fixture tree for ``legacy_modifier_fixture.rich`` (BACK-2906)."""
    from legacy_modifier_fixture import enrich

    src_base, src_claude, src_codex = _conformance_workspace_dir
    base = tmp_path_factory.mktemp('rich_ws') / 'ws'
    shutil.copytree(src_base, base)
    enrich(base / 'proj')
    return base, base / src_claude.relative_to(src_base), base / src_codex.relative_to(src_base)
