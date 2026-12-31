"""M102: Orphan file detector.

Detects Python files that are not imported anywhere in the package.
These are often dead code left behind after refactoring.
"""

import ast
import logging
import re
from ...utils.request_cache import register_request_cache, register_validated_cache
from pathlib import Path
from typing import List, Dict, Any, Optional, Set, Iterable, Sequence

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ...utils.gitignore import gitignore_enabled
from ...utils.path_utils import (
    EVIDENCE,
    _walk_code_files,
    TestLayout,
    is_unsafe_scan_root,
    python_package_top,
    resolve_project_root,
    to_posix,
    to_relative_display,
    traversal_failed_warning,
    failure_of,
)
from ...utils.pyparse import parse_python
from ...utils.shown_names import noted_name
from ...reveal_types import PathFailure
from ...config import RevealConfig, config_for_file

logger = logging.getLogger(__name__)

# Module-level cache: package_root → set of imported names.
# Built once per package per process; safe because files don't change mid-run.
_import_cache: Dict[Path, Set[str]] = {}


class _ImportSet(set):
    """The existing mutable import set with picklable discovery facts."""

    def __init__(self, values: Iterable[str] = (), *,
                 traversal_failures: Sequence[PathFailure] = (),
                 file_read_failures: Sequence[PathFailure] = ()):
        super().__init__(values)
        self.traversal_failures = tuple(traversal_failures)
        self.file_read_failures = tuple(file_read_failures)
        # The walk honours the gitignore switch, so the import set depends on it.
        self.gitignore = gitignore_enabled()


def select_test_layout(target: Path) -> TestLayout:
    """Select role policy independently of M102's Python importer/package root."""
    target = target.resolve()
    layout = TestLayout.for_path(target, fallback_root=target)
    return RevealConfig.get(layout.anchor).apply_test_layout(layout)


def _disclosure_roots(files: List[Path], select, test_layout: Optional[TestLayout] = None) -> Set[Path]:
    """Eligible/configured targets, not a ledger of actual rule execution."""
    from .. import RuleRegistry, _as_checked
    from ..profiles import typed
    rule = M102()
    rule.test_layout = test_layout
    roots = set()
    for file in files:
        path = Path(_as_checked(str(file)))
        if not rule.matches_target(str(path)) or rule._is_entry_point(path):
            continue
        if not typed(select) and not RuleRegistry.runs_by_config(M102, config_for_file(path), select):
            continue
        if rule._is_test_file(path):
            continue
        root = _project_root(path)
        if root is None or not rule._get_module_name(path, root):
            continue
        roots.add(root)
    return roots


def get_scan_disclosures(files: Optional[List[Path]] = None, *, select=None,
                         test_layout: Optional[TestLayout] = None) -> List[str]:
    """Disclose cached importer loss for the requested eligible M102 roots."""
    roots = _disclosure_roots(files, select, test_layout) if files is not None else None
    messages = []
    for root, imports in _import_cache.items():
        if roots is not None and root not in roots:
            continue
        warning = traversal_failed_warning(getattr(imports, 'traversal_failures', ()), root)
        if warning:
            messages.append(f"M102: importer discovery under {to_posix(root)} is incomplete: {warning['message']}; "
                            'orphan findings and removal suggestions may be false positives because imports may be missing')
        failures = getattr(imports, 'file_read_failures', ())
        if failures:
            messages.append(_file_read_disclosure(failures, root))
    return messages


def _file_read_disclosure(failures: Sequence[PathFailure], root: Path) -> str:
    """Bound source display without losing the inventory's actual read-failure count."""
    shown = sorted(failures, key=lambda failure: failure.path or '')[:5]
    details = '; '.join(
        f"{to_relative_display(path, root) if path else '<unknown>'} ({cause})"
        for path, cause in shown)
    more = f' and {len(failures) - len(shown)} more' if len(failures) > len(shown) else ''
    return (f'M102: importer evidence under {to_posix(root)} is incomplete: '
            f'{len(failures)} importer file read(s) failed: {details}{more}; '
            'orphan findings and removal suggestions may be false positives because imports may be missing')

# What makes a directory a Python project for a file outside any package.
_PYTHON_BUILD_MARKERS = ('pyproject.toml', 'setup.py')

# Compiled regexes for fast import extraction (replaces ast.parse + ast.walk in scan)
# Handles both `import X` (including `import X, Y`) and `from X import Y, Z`.
# Leading whitespace is allowed to catch imports inside functions/blocks.
_RE_IMPORT = re.compile(r'^\s*import\s+([\w.]+(?:\s*,\s*[\w.]+)*)', re.MULTILINE)
_RE_FROM = re.compile(r'^\s*from\s+([\w.]+)\s+import\s+([^\n(#]+)', re.MULTILINE)
# Multi-line: `from X import (\n    Y, Z\n)` — captures everything inside the parens
_RE_FROM_PAREN = re.compile(r'^\s*from\s+([\w.]+)\s+import\s*\(([^)]+)\)', re.MULTILINE | re.DOTALL)
# String literals that look like dotted module paths — catches dynamic imports:
# importlib.import_module('pkg.sub.mod'), dispatch tables ('pkg.sub': ...), etc.
# Requires at least two dots (three parts) to avoid false positives on short strings.
_RE_MODULE_STRING = re.compile(r'''['"]([a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*){2,})['"]''')
# A loader that imports by name: import_module(f'pkg.sub.{name}') (BACK-2221). The names
# it can be handed are the module-level tables of bare string names declared beside it
# (`SCHEMES = ('a', 'b')`, also list/set/frozenset), e.g. registry.BUILTIN_SCHEMES.
_RE_NAME_LOADER = re.compile(r'''import_module\(\s*f['"]([a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*)\.\{\w+\}['"]''')
_RE_NAME_TABLE = re.compile(
    r'^[A-Za-z_]\w*\s*(?::[^=\n]+)?=\s*(?:\w+\()?[(\[{]([^()\[\]{}]*)[)\]}]', re.MULTILINE)
_RE_NAME_TABLE_BODY = re.compile(r'''(?:\s*['"]([a-zA-Z_]\w*)['"]\s*,?)+\s*''')
_RE_COMMENT = re.compile(r'#[^\n]*')
_RE_QUOTED_NAME = re.compile(r'''['"]([a-zA-Z_]\w*)['"]''')


def _resolve_relative_import(
        module: str, file_path: Path, package_root: Path) -> Optional[str]:
    """Convert a relative import like '.analysis' or '..base' to its absolute name.

    Args:
        module: Raw module string from source, e.g. '.analysis', '..base', '.'
        file_path: Absolute path of the file containing the import
        package_root: Root of the package (directory containing pyproject.toml etc.)

    Returns:
        Absolute dotted module name, or None if it can't be resolved
    """
    dots = len(module) - len(module.lstrip('.'))
    rest = module.lstrip('.')

    try:
        rel = file_path.relative_to(package_root)
        pkg_parts = list(rel.parts[:-1])  # directories only — strip filename
        # Each extra dot beyond the first goes up one level
        go_up = dots - 1
        if go_up > len(pkg_parts):
            return None
        if go_up > 0:
            pkg_parts = pkg_parts[:len(pkg_parts) - go_up]
        if rest:
            pkg_parts.append(rest)
        return '.'.join(pkg_parts) if pkg_parts else None
    except ValueError:
        return None


def _import_name(path: Path) -> Optional[str]:
    """The dotted name real importers write, from the ``__init__.py`` chain.

    BACK-1259: this is the path relative to the directory that would sit on
    sys.path, as opposed to _get_module_name's project-root-relative name, which
    gains a prefix on a src/ layout ('src.mypkg.worker' where every importer
    writes 'mypkg.worker'). None when the file isn't inside a package.
    """
    top = python_package_top(path)
    if top is None:
        return None
    parts = list(path.relative_to(top.parent).with_suffix('').parts)
    if parts[-1] == '__init__':
        parts.pop()
    return '.'.join(parts)


def _project_root(path: Path) -> Optional[Path]:
    """The project whose Python files are this module's possible importers.

    BACK-1372: the shared ceiling-bounded resolver (BACK-612) -- ``.reveal.yaml
    root:true``, then a package marker, then the VCS root, then the top of the
    ``__init__.py`` chain -- instead of M102's own two climbs. Those disagreed:
    the module-name root stopped at any ``setup.py`` (home-assistant's
    ``homeassistant/setup.py`` is a module) while the BACK-1259 importer scan
    climbed past it, so every file paid for two scans, one of them the whole
    project (BACK-1429: ~46% of an overview's runtime). The resolver skips a
    marker inside a package dir, so one root answers both. None when nothing
    safe is found: the scan is an unbounded walk, and a package sitting
    directly in $HOME or /tmp must not make it read every file under that.

    A file outside any package is a module only in a Python project: a loose
    script under a bare ``.git`` root (or a package.json) is nobody's import
    target, so it gets None too -- the applicability M102 had before.
    """
    root = resolve_project_root(path, python_init_chain=True)
    if root is None or is_unsafe_scan_root(root):
        return None
    if python_package_top(path) is None and not any(
            (root / marker).exists() for marker in _PYTHON_BUILD_MARKERS):
        return None
    return root


def _add_module_and_parents(imports: Set[str], module: str) -> None:
    """Add a module name and all its parent packages to the imports set."""
    imports.add(module)
    parts = module.split('.')
    for i in range(1, len(parts)):
        imports.add('.'.join(parts[:i]))


def _resolve_import_module(
        module: str,
        file_path: Optional[Path],
        package_root: Optional[Path]) -> Optional[str]:
    """Resolve a raw module string to an absolute name, or None to skip."""
    if module.startswith('.'):
        if file_path and package_root:
            return _resolve_relative_import(module, file_path, package_root)
        return None  # relative but no context — skip
    return module


def _add_named_imports(imports: Set[str], module: str, names_str: str, strip_backslash: bool = False) -> None:
    """Add 'module.name' entries for each name in a comma-separated names string."""
    for name in names_str.split(','):
        name = name.strip()
        if strip_backslash:
            name = name.rstrip('\\').strip()
        name = name.split()[0] if name else ''
        if name and name != '*':
            imports.add(module + '.' + name)


def _extract_imports_regex(
        content: str,
        imports: Set[str],
        file_path: Optional[Path] = None,
        package_root: Optional[Path] = None) -> None:
    """Extract all import names from Python source using regex.

    Much faster than ast.parse + ast.walk for bulk import scanning
    (used by _collect_all_imports to scan 700+ files in the package).
    Handles: `import X`, `import X, Y`, `from X import Y, Z`,
    `from X import (\\n    Y, Z\\n)` (multi-line parenthesized imports),
    and relative imports (`from .foo import bar`, `from . import baz`).

    When file_path and package_root are provided, relative imports are
    resolved to their absolute module names.
    """
    # `import X` and `import X, Y`
    for m in _RE_IMPORT.finditer(content):
        for name in m.group(1).split(','):
            name = name.strip()
            if name:
                _add_module_and_parents(imports, name)

    # `from X import (Y, Z)` — multi-line; process first to avoid overlap
    for m in _RE_FROM_PAREN.finditer(content):
        module = _resolve_import_module(m.group(1).strip(), file_path, package_root)
        if module is None:
            continue
        _add_module_and_parents(imports, module)
        _add_named_imports(imports, module, m.group(2), strip_backslash=True)

    # `from X import Y, Z` — single-line (skip if already covered by paren form)
    for m in _RE_FROM.finditer(content):
        module = _resolve_import_module(m.group(1).strip(), file_path, package_root)
        if module is None:
            continue
        _add_module_and_parents(imports, module)
        # Record 'X.Y' for each name so `from pkg import mod` is not a false orphan
        _add_named_imports(imports, module, m.group(2).strip())

    # String literals with dotted module paths — catches dynamic dispatch patterns:
    # importlib.import_module('pkg.sub.mod'), tuple tables ('pkg.sub.cmd', ...), etc.
    for m in _RE_MODULE_STRING.finditer(content):
        _add_module_and_parents(imports, m.group(1))

    _add_name_loaded_modules(content, imports)


def _add_name_loaded_modules(content: str, imports: Set[str]) -> None:
    """Record `<prefix>.<name>` for every name table beside a by-name loader (BACK-2221)."""
    if 'import_module(' not in content:
        return
    prefixes = [m.group(1) for m in _RE_NAME_LOADER.finditer(content)]
    if not prefixes:
        return
    for table in _RE_NAME_TABLE.finditer(content):
        body = _RE_COMMENT.sub('', table.group(1))
        if not _RE_NAME_TABLE_BODY.fullmatch(body):
            continue
        for name in _RE_QUOTED_NAME.findall(body):
            for prefix in prefixes:
                _add_module_and_parents(imports, f'{prefix}.{name}')


class M102(BaseRule):
    """Detect Python files not imported anywhere in the package."""

    code = "M102"
    scope = RuleScope.PROJECT_INDEX
    message = "File appears to be orphaned (not imported anywhere)"
    category = RulePrefix.M
    severity = Severity.MEDIUM
    file_patterns = ['.py']
    version = "1.0.0"

    # Files that are typically entry points, not imported
    ENTRY_POINT_PATTERNS = {
        '__init__', '__main__', 'setup', 'conftest', 'manage',
        'wsgi', 'asgi', 'app', 'main', 'cli', 'run', 'server',
    }

    # Directory patterns that contain entry points
    ENTRY_POINT_DIRS = {'bin', 'scripts', 'tools', 'migrations'}

    # Rule plugin naming convention: one uppercase letter + digits (e.g. B001, M102, E501).
    # These files are always dynamically discovered and loaded at runtime — never statically
    # imported — so static import analysis cannot detect their usage.
    _RULE_CODE_RE = re.compile(r'^[A-Z][0-9]+$')

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """
        Check if this file is imported anywhere in the package.

        Args:
            file_path: Path to Python file
            structure: Parsed structure (not used)
            content: File content

        Returns:
            List of detections (0 or 1)
        """
        detections: List[Detection] = []
        path = Path(file_path)

        # Skip known entry points and special files
        if self._is_entry_point(path):
            return detections

        # Skip test files
        if self._is_test_file(path):
            layout = self.test_layout or select_test_layout(path)
            scope = layout.as_dict(path.parent.resolve())
            return self.not_applicable(
                f"test/support exemption: {scope['basis']}; policy anchor {scope['anchor']}", str(path))

        # The project whose files are the possible importers (BACK-1372)
        package_root = _project_root(path)
        if not package_root:
            return detections

        # Get the module name for this file
        module_name = self._get_module_name(path, package_root)
        if not module_name:
            return detections

        # Scan all Python files in the package for imports
        all_imports = self._collect_all_imports(package_root)

        # Check if this module is imported anywhere
        if not self._is_imported(module_name, all_imports, path, package_root):
            # Double-check: is this file empty or just has comments?
            if self._has_meaningful_code(content, file_path):
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=1,
                    message=f"Module '{module_name}' is not imported anywhere in the package",
                    suggestion=(
                        "This file may be dead code. If intentional (entry point, plugin), "
                        "add to __all__ in __init__.py or rename to indicate purpose. "
                        "Otherwise, consider removing this orphaned module."
                    ),
                    context=noted_name(f"Module: {module_name}")  # a file's name, not its text: quoted when printed
                ))

        return detections

    def _is_entry_point(self, path: Path) -> bool:
        """Check if file is a typical entry point."""
        stem = path.stem.lower()

        # Check filename patterns
        if stem in self.ENTRY_POINT_PATTERNS:
            return True

        # Rule plugin files (e.g. B001.py, M102.py, E501.py) are always dynamically loaded
        if self._RULE_CODE_RE.match(path.stem):
            return True

        # `012_add_column.py` cannot be imported by name: something loads it by path (BACK-3108)
        if not path.stem.isidentifier():
            return True

        # Alembic runs every file of the versions/ beside its env.py
        if path.parent.name == 'versions' and (path.parent.parent / 'env.py').is_file():
            return True

        # Check if in entry point directory
        for parent in path.parents:
            if parent.name.lower() in self.ENTRY_POINT_DIRS:
                return True

        return False

    def _is_test_file(self, path: Path) -> bool:
        """Exempt selected support files, without filtering possible importer evidence."""
        target = path.resolve()
        layout = self.test_layout
        if layout is None or not layout.covers(target):  # a link out of the scanned project: its own project's layout
            layout = select_test_layout(target)
        return layout.is_test(target)

    def _get_module_name(self, path: Path, package_root: Path) -> Optional[str]:
        """Get the importable module name for a file."""
        try:
            relative = path.relative_to(package_root)
            parts = list(relative.parts)

            # Remove .py extension
            if parts[-1].endswith('.py'):
                parts[-1] = parts[-1][:-3]

            # Skip __init__ in module name
            if parts[-1] == '__init__':
                parts = parts[:-1]

            return '.'.join(parts) if parts else None
        except ValueError:
            return None

    def _collect_all_imports(self, package_root: Path) -> Set[str]:
        """Collect all imports from all Python files in the package.

        Results are cached by package_root so the O(n) AST scan runs once per
        package per process instead of once per file checked (was O(n²)).
        """
        cached = _import_cache.get(package_root)
        if cached is not None and getattr(cached, 'gitignore', True) == gitignore_enabled():
            return cached

        # BACK-1578: the evidence walk -- noise dirs (.venv, node_modules), what git ignores
        # and REVEAL_IGNORE are not the project's importers; --exclude narrows the report,
        # not the evidence (check --exclude tests must not make test-only imports orphans,
        # BACK-1259). os.walk skips a directory that vanishes mid-walk (BACK-1259's
        # concurrent temp-dir cleanup) instead of raising.
        enumeration_errors: List[OSError] = []
        candidates = [f for f in _walk_code_files(package_root, purpose=EVIDENCE,
                                               on_error=enumeration_errors.append)
                      if f.suffix == '.py']
        imports = _ImportSet(traversal_failures=tuple(
            failure_of(error)
            for error in enumeration_errors))

        read_failures: List[PathFailure] = []
        for py_file in candidates:
            try:
                content = py_file.read_text(encoding='utf-8', errors='ignore')
            except OSError as error:
                read_failures.append(PathFailure(to_posix(py_file), failure_of(error).cause))
                continue
            _extract_imports_regex(content, imports, py_file, package_root)

        imports.file_read_failures = tuple(read_failures)
        _import_cache[package_root] = imports
        return imports

    def _is_imported(self, module_name: str, all_imports: Set[str],
                     path: Path, package_root: Path) -> bool:
        """Check if module is imported anywhere."""
        # Direct import check
        if module_name in all_imports:
            return True

        # If a submodule of this file is imported (e.g. 'reveal.types.python' is
        # imported while we're checking 'reveal.types'), treat the parent as used.
        # The inverse — parent imported therefore child is used — is NOT valid:
        # `import testpkg` does not make `testpkg.orphan` available.
        for imp in all_imports:
            if imp.startswith(module_name + '.'):
                return True

        # Check if referenced in __init__.py -- a real reference (a relative
        # import of the submodule, or a quoted __all__ entry), not a bare
        # substring match (BACK-1101: 'check'/'errors'-style short stems
        # incidentally matched inside unrelated docstrings/comments/
        # identifiers, causing false 'is used' verdicts and under-firing).
        init_file = path.parent / '__init__.py'
        if init_file.exists():
            try:
                init_content = init_file.read_text(encoding='utf-8')
                stem = re.escape(path.stem)
                reference_patterns = (
                    rf'from\s+\.{stem}\b',                      # from .stem import ...
                    rf'from\s+\.\s+import\b[^#\n]*\b{stem}\b',  # from . import stem
                    rf'''['"]{stem}['"]''',                      # 'stem' in __all__
                )
                if any(re.search(p, init_content) for p in reference_patterns):
                    return True
            except (OSError, UnicodeDecodeError):
                pass

        # BACK-1259: importers write the sys.path-relative name, which differs
        # from the root-relative one on a src/ layout. The scan above already
        # covers the whole project (tests/, sibling packages), so look the
        # other spelling up in it. Strictly detection-reducing.
        qualified = _import_name(path)
        if qualified and qualified != module_name:
            if qualified in all_imports:
                return True
            if any(imp.startswith(qualified + '.') for imp in all_imports):
                return True

        return False

    def _has_meaningful_code(self, content: str, file_path: str = '<unknown>') -> bool:
        """Check if file has more than just comments and docstrings."""
        try:
            tree = parse_python(content, file_path)
            # Check for any non-trivial content
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef, ast.Import, ast.ImportFrom,
                                     ast.Assign, ast.AugAssign)):
                    return True
            return False
        except SyntaxError:
            # If it can't parse, probably has code
            return len(content.strip()) > 100


def _evict_root(root: Path) -> None:
    _import_cache.pop(root, None)


def _evict_incomplete_imports() -> None:
    """Reuse discovery/read-incomplete evidence within this request, then retry next time.

    A set built with the gitignore switch off is request-local too: the tree stamp that
    validates a kept entry is taken with the default switch, so it cannot see an edit to an
    ignored file (BACK-2118).
    """
    for root, imports in tuple(_import_cache.items()):
        if (getattr(imports, 'traversal_failures', ()) or getattr(imports, 'file_read_failures', ())
                or not getattr(imports, 'gitignore', True)):
            _evict_root(root)


register_request_cache(__name__ + '.traversal', _evict_incomplete_imports)
register_validated_cache(__name__, _import_cache, _evict_root)
