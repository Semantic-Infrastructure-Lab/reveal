"""Python import extraction using tree-sitter.

Previous implementation: Tree-sitter + 2 regex patterns for parsing
Current implementation: Pure tree-sitter AST extraction

Benefits:
- Eliminates regex patterns (from-import parsing, __all__ string extraction)
- Uses tree-sitter node types (relative_import, import_prefix, string nodes)
- More robust handling of edge cases

Extracts import statements and symbol usage from Python source files.
Uses tree-sitter for consistent parsing across all language analyzers.
"""

import ast
import logging
import re
from functools import lru_cache
from ...utils.request_cache import register_request_cache
from pathlib import Path
from typing import Callable, FrozenSet, Iterable, List, Set, Optional, Tuple
from ...core import node_children as _children, node_prev_sibling as _prev_sibling
from ...core.node_taxonomy import edge_scope

logger = logging.getLogger(__name__)

from .packages import PackageModel, PackageUnit
from .spelling import declaration_text
from .types import ImportStatement
from .base import ImportsDiskCache, LanguageExtractor, register_extractor
from .resolver import resolve_python_import, resolve_python_from_import_submodules
from ...rules.imports import STDLIB_MODULES
from ...utils.path_utils import resolve_project_root
from reveal.utils.lines import split_lines

import tomllib

_IMPORTS_CACHE = ImportsDiskCache("python_imports")


@register_extractor
class PythonExtractor(LanguageExtractor):
    """Python import extractor using tree-sitter parsing.

    Supports:
    - import os, sys
    - from x import y, z
    - from . import relative
    - from x import *
    - import numpy as np
    """

    extensions = {'.py', '.pyi'}
    language_name = 'Python'
    excludes_type_checking = True
    package_marker = '__init__.py'
    # A regular package's __init__.py is what declares it importable (BACK-2559): the package model
    # takes each file's contiguous __init__.py chain, whose top is a top-level package (see package_units).
    package_manifests = ('__init__.py',)

    def package_units(self, manifests: List[Path], files: List[Path],
                      on_error: Callable[[OSError], None], *, root: Optional[Path] = None) -> List[PackageUnit]:
        """One unit per top-level package among the scanned files: the top of each file's contiguous
        ``__init__.py`` chain, importable as its directory name from that directory's parent, the root
        Python itself puts on sys.path for an installed or run package. A monorepo's packages
        (dagster's ``python_modules/<pkg>/<pkg>``) and a ``src/`` layout sit under such roots, not the
        scan root, and their absolute imports resolved nowhere. A package imported from above ``root``
        (a scan rooted at the package directory itself, ``scope=path``) is not the scan's: resolution
        stays at the root that was asked for. A namespace package (no __init__.py) declares nothing here."""
        bound = root.resolve() if root is not None else None
        return [unit for unit in _python_package_units({m.parent for m in manifests}, files)
                if bound is None or unit.target_roots[0] == bound or bound in unit.target_roots[0].parents]

    def extract_imports(self, file_path: Path) -> List[ImportStatement]:
        """Extract all import statements from Python file using tree-sitter.

        Results are cached in-process by (file_path, mtime_ns) so I002's graph
        builder and I001's per-file check share results without re-parsing
        within one CLI invocation, and cross-invocation on disk (BACK-625) so
        a 2nd+ `reveal` command on an unchanged file skips the parse entirely
        -- this independently re-parses every file (does not share
        TreeSitterAnalyzer's own structure cache, BACK-535).

        Args:
            file_path: Path to Python source file

        Returns:
            List of ImportStatement objects
        """
        return _IMPORTS_CACHE.get_or_compute(
            file_path, lambda: self._extract_imports_uncached(file_path),
            owner=self,
        )

    def _extract_imports_uncached(self, file_path: Path) -> List[ImportStatement]:
        """Build imports once; the shared cache owns persistence and diagnostics."""
        analyzer = self._get_tree_analyzer(file_path)
        if not analyzer:
            return []

        # The lines the tree was built from (decoded with the base class's fallback encodings,
        # BOM and newlines normalized): a strict-UTF-8 re-read of a latin-1 file lost every
        # `# noqa` comment (BACK-1857).
        source_lines = list(analyzer.lines)

        imports = []
        for node in analyzer._find_nodes_by_type('import_statement'):
            imports.extend(self._parse_import_statement(node, file_path, analyzer, source_lines))
        for node in analyzer._find_nodes_by_type('import_from_statement'):
            imports.extend(self._parse_from_import(node, file_path, analyzer, source_lines))

        return imports

    def _is_inside_type_checking(self, node, analyzer=None) -> bool:
        """Check if import node is inside a TYPE_CHECKING conditional block.

        Walks up the AST to detect patterns like:
            if TYPE_CHECKING:
                from typing import SomeType

        Returns:
            True if import is inside TYPE_CHECKING block
        """
        current = node.parent
        while current:
            is_if = current.type == 'if_statement'
            if is_if and current.child_count > 1:
                condition_text = self._get_node_text_from_tree(current.child(1), analyzer)
                if 'TYPE_CHECKING' in condition_text:
                    return True
            current = current.parent
        return False

    def _get_node_text_from_tree(self, node, analyzer_or_tree) -> str:
        """Helper to get node text when we have a tree reference."""
        if hasattr(analyzer_or_tree, '_get_node_text'):
            return str(analyzer_or_tree._get_node_text(node))
        return ""

    def _parse_import_statement(self, node, file_path: Path, analyzer, source_lines: List[str]) -> List[ImportStatement]:
        """Parse 'import x, y as z' statements."""
        imports = []

        # Detect TYPE_CHECKING context and edge scope (BACK-2076)
        is_type_checking = self._is_inside_type_checking(node, analyzer)
        scope = edge_scope(node)

        # Get source line (0-indexed -> 1-indexed)
        start_row = node.start_point.row
        line_number = start_row + 1
        source_line = source_lines[start_row].rstrip() if start_row < len(source_lines) else ""

        # Get full import text for parsing
        import_text = declaration_text(node, analyzer._get_node_text)

        # Extract module names and aliases
        # Pattern: import os, sys as s, pathlib
        # Remove 'import ' prefix
        modules_text = import_text[7:].strip() if import_text.startswith('import ') else import_text

        # Split by comma, handle aliases
        for module_part in modules_text.split(','):
            module_part = module_part.strip()
            if not module_part:
                continue

            # Check for alias (import numpy as np)
            if ' as ' in module_part:
                module_name, alias = module_part.split(' as ', 1)
                module_name = module_name.strip()
                alias = alias.strip()
            else:
                module_name = module_part
                alias = None

            imports.append(ImportStatement(
                file_path=file_path,
                line_number=line_number,
                module_name=module_name,
                imported_names=[],
                is_relative=False,
                import_type='import',
                alias=alias,
                is_type_checking=is_type_checking,
                scope=scope,
                dynamic=False,
                source_line=source_line
            ))

        return imports

    def _extract_from_module_name(self, node, analyzer) -> tuple:
        """Extract module name and relative flag from 'from' import node.

        Returns:
            Tuple of (module_name, is_relative)
        """
        is_relative = False
        module_name = ''
        level = 0

        for child in _children(node):
            if child.type == 'relative_import':
                is_relative = True
                module_name, level = self._parse_relative_import(child, analyzer)
            elif (child.type == 'dotted_name' and _prev_sibling(child) and
                  analyzer._get_node_text(_prev_sibling(child)) == 'from'):
                module_name = declaration_text(child, analyzer._get_node_text)
                break

        return module_name, is_relative, level

    def _parse_relative_import(self, rel_node, analyzer) -> tuple:
        """Extract module name and dot-level from a relative_import node."""
        level = 0
        module_name = ''
        for subchild in _children(rel_node):
            if subchild.type == '.':
                level += 1
            elif subchild.type == 'import_prefix':
                # tree-sitter-python wraps dots in import_prefix node
                level += sum(1 for c in _children(subchild) if c.type == '.')
            elif subchild.type == 'dotted_name':
                module_name = analyzer._get_node_text(subchild)
        return module_name, level

    def _parse_imported_names(self, node, analyzer) -> tuple:
        """Parse imported names and determine import type.

        Returns:
            Tuple of (imported_names, import_type)
        """
        imported_names = []
        import_type = 'from_import'
        seen_import_keyword = False

        for child in _children(node):
            # Wait until we see the 'import' keyword
            if child.type == 'import':
                seen_import_keyword = True
                continue

            if not seen_import_keyword:
                continue

            # Skip commas and parentheses
            if child.type in [',', '(', ')']:
                continue

            # Wildcard import: from x import *
            if (child.type == 'wildcard_import' or
                    analyzer._get_node_text(child) == '*'):
                return ['*'], 'star_import'

            # Regular imports: from x import Name or from x import Name as Alias
            if child.type == 'dotted_name':
                imported_names.append(analyzer._get_node_text(child))
            elif child.type == 'aliased_import':
                imported_names.append(analyzer._get_node_text(child))

        return imported_names, import_type

    def _parse_from_import(self, node, file_path: Path, analyzer, source_lines: List[str]) -> List[ImportStatement]:
        """Parse 'from x import y' statements."""
        # Detect TYPE_CHECKING context and edge scope (BACK-2076)
        is_type_checking = self._is_inside_type_checking(node, analyzer)
        scope = edge_scope(node)

        # Get source line (0-indexed -> 1-indexed)
        start_row = node.start_point.row
        line_number = start_row + 1
        source_line = source_lines[start_row].rstrip() if start_row < len(source_lines) else ""

        # Extract module name and imported names
        module_name, is_relative, level = self._extract_from_module_name(node, analyzer)
        imported_names, import_type = self._parse_imported_names(node, analyzer)

        return [ImportStatement(
            file_path=file_path,
            line_number=line_number,
            module_name=module_name,
            imported_names=imported_names,
            is_relative=is_relative,
            import_type=import_type,
            alias=None,  # from imports don't have module-level aliases
            is_type_checking=is_type_checking,
            scope=scope,
            dynamic=False,
            source_line=source_line,
            level=level,
        )]

    def extract_symbols(self, file_path: Path) -> Set[str]:
        """Extract all symbol references (names used in code).

        Args:
            file_path: Path to Python source file

        Returns:
            Set of symbol names referenced in the file

        Used for detecting unused imports by comparing imported names
        with actually-used symbols.
        """
        analyzer = self._get_tree_analyzer(str(file_path))
        if not analyzer or not getattr(analyzer, 'tree', None):
            return set()

        symbols = self._walk_usage_symbols(analyzer)

        # A forward reference in a type annotation is a binding use even
        # though tree-sitter represents its name as string content. Keep this
        # scoped to type nodes: an ordinary string is not a symbol reference.
        for node in analyzer._find_nodes_by_type('string'):
            if not _is_forward_reference(node, analyzer) and not _is_cast_type(node, analyzer):
                continue
            try:
                value = ast.literal_eval(analyzer._get_node_text(node))
                annotation = ast.parse(value, mode='eval') if isinstance(value, str) else None
            except (SyntaxError, ValueError):
                continue
            if annotation is not None:
                symbols.update(child.id for child in ast.walk(annotation)
                               if isinstance(child, ast.Name))

        return symbols

    def _walk_usage_symbols(self, analyzer) -> Set[str]:
        """Single downward walk collecting identifier usages and attribute chain roots
        without climbing ``Node.parent`` (BACK-2916)."""
        skip_parents = frozenset({
            'function_definition', 'class_definition', 'parameters',
            'aliased_import', 'import_from_name',
        })
        first_child_skip = frozenset({'assignment', 'keyword_argument'})
        import_nodes = frozenset({'import_statement', 'import_from_statement'})
        symbols: Set[str] = set()
        stack = [(analyzer.tree.root_node, '', False)]
        while stack:
            node, parent_type, is_first = stack.pop()
            ntype = node.type
            if ntype in import_nodes:
                continue
            if ntype == 'dotted_name':
                symbols |= self._names_read_by_pattern(node, parent_type, analyzer)
                continue
            if ntype == 'identifier':
                if parent_type not in skip_parents and not (is_first and parent_type in first_child_skip):
                    symbols.add(analyzer._get_node_text(node))
                continue
            if ntype == 'attribute' and parent_type != 'attribute':
                root = self._get_root_identifier(node, analyzer)
                if root:
                    symbols.add(root)
            children = _children(node)
            if children:
                for idx in range(len(children) - 1, -1, -1):
                    stack.append((children[idx], ntype, idx == 0))
        return symbols

    @staticmethod
    def _names_read_by_pattern(dotted_name, parent_type: str, analyzer) -> Set[str]:
        """The name a ``dotted_name`` outside an import reads. Only a ``case`` pattern writes one: ``Color.RED`` and
        ``Point(...)`` read their first name, a bare name directly under the pattern binds it (BACK-3232)."""
        names = _children(dotted_name)
        reads = bool(names) and (len(names) > 1 or parent_type != 'case_pattern')
        return {analyzer._get_node_text(names[0])} if reads else set()

    def _get_root_identifier(self, attribute_node, analyzer) -> Optional[str]:
        """Extract root identifier from attribute chain.

        Examples:
            os.path.join -> 'os'
            sys.argv -> 'sys'
        """
        # Walk up the attribute chain to find the root
        current = attribute_node
        while current and current.type == 'attribute':
            # Attribute nodes have structure: object.attribute
            if _children(current):
                current = current.child(0)
            else:
                break

        # Current should now be an identifier
        if current and current.type == 'identifier':
            result = analyzer._get_node_text(current)
            return str(result) if result is not None else None

        return None

    def extract_exports(self, file_path: Path) -> Set[str]:
        """Extract names from __all__ declaration.

        Args:
            file_path: Path to Python source file

        Returns:
            Set of names declared in __all__ (empty if no __all__ found)

        Used to detect re-exports - imports that appear in __all__
        are intentionally exposed and should not be flagged as unused.
        """
        analyzer = self._get_tree_analyzer(str(file_path))
        if not analyzer:
            return set()

        exports: Set[str] = set()

        # Find __all__ = [...] and __all__ += [...] assignments
        for node in analyzer._find_nodes_by_type('assignment'):
            if analyzer._get_node_text(node).strip().startswith('__all__'):
                exports.update(self._extract_string_literals(node, analyzer))

        # Also find __all__.append('X') and __all__.extend([...]) call patterns
        for node in analyzer._find_nodes_by_type('call'):
            call_text = analyzer._get_node_text(node)
            if call_text.startswith('__all__.append(') or call_text.startswith('__all__.extend('):
                exports.update(self._extract_string_literals(node, analyzer))

        return exports

    def _extract_string_literals(self, node, analyzer) -> List[str]:
        """Recursively extract string content from AST nodes."""
        strings = []
        if node.type == 'string':
            text = analyzer._get_node_text(node).strip('"\'')
            strings.append(text)
        for child in _children(node):
            strings.extend(self._extract_string_literals(child, analyzer))
        return strings

    def configuration_files(self, base_path: Path, search_paths: List[Path]) -> Iterable[Path]:
        """What ``_python_project_inventory`` lists and reads: a module that appears in either folder is the project's."""
        root = resolve_project_root(base_path, python_init_chain=True)
        return () if root is None else (root, root / 'src', root / 'requirements.txt', root / 'pyproject.toml')

    def named_places(self, statements: List[ImportStatement], base_path: Path, search_paths: List[Path],
                     beyond: List[Path]) -> Iterable[Path]:
        """``from ..a import x`` names ``a`` in the folder above; an absolute name starts from a search path."""
        for stmt in statements:
            parts = stmt.module_name.split('.') if stmt.module_name else []
            if not stmt.is_relative:
                yield from (root.joinpath(*parts) for root in beyond)
            elif stmt.level > 1:
                yield base_path.joinpath(*['..'] * (stmt.level - 1), *parts)

    def resolve_import(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
    ) -> Optional[Path]:
        """Resolve Python import statement to file path.

        Args:
            stmt: Import statement to resolve
            base_path: Directory of the file containing the import
            search_paths: Additional directories to search for absolute imports
                (e.g., the project root so that ``from pkg.mod import X`` resolves
                even when the file is in a sub-package directory)

        Returns:
            Absolute path to the imported file, or None if not resolvable
        """
        return resolve_python_import(stmt, base_path, search_paths=search_paths or [])

    def resolve_import_targets(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
        packages: Optional[PackageModel] = None,
    ) -> List[Path]:
        """All files a Python import statement depends on (BACK-542).

        Extends the single primary resolution with the submodule files pulled
        in by ``from pkg import submodule`` — one of the most common Python
        import idioms, which the primary resolution (resolving only the
        ``pkg`` part → ``pkg/__init__.py``) silently misses.
        """
        paths = list(search_paths or [])
        if packages is not None and not stmt.is_relative:
            paths += [root for root in _package_roots(packages, stmt, base_path) if root not in paths]
        targets: List[Path] = []
        primary = resolve_python_import(stmt, base_path, search_paths=paths)
        if primary is not None:
            targets.append(primary)
        for sub in resolve_python_from_import_submodules(stmt, base_path, search_paths=paths):
            if sub not in targets:
                targets.append(sub)
        return targets

    def is_intra_project_import(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
        project_namespaces: Optional[Set[str]] = None,
        packages: Optional[PackageModel] = None,
    ) -> Optional[bool]:
        """A *relative* Python import (`from . import x`, `from ..pkg import y`)
        is unambiguously intra-project — if it didn't resolve, that's a real
        miss. An *absolute* import (`import os`, `from django.db import
        models`) could be stdlib, a third-party dependency, or an in-tree
        package.

        BACK-1189: upgrades the prior unconditional ``None`` for absolute
        imports into a real verdict wherever it can be told cheaply and
        safely, honest-decline (``None``) otherwise:

          1. A known stdlib top-level name (``STDLIB_MODULES``, the same list
             ``resolver.py`` already uses to stop a same-named local package
             from shadowing it) is always ``False`` — no manifest needed.
          2. Otherwise, resolve the project root (``pyproject.toml``/
             ``setup.py``/``setup.cfg``/a contiguous ``__init__.py`` chain)
             and build its package inventory: ``True`` if the top-level name
             is a real in-tree top-level package/module (root or ``src/``
             layout), ``False`` if it matches a dependency the project's own
             ``pyproject.toml``/``requirements.txt`` declares.
          3. Anything else (an unlisted or transitively-pulled dependency,
             a name whose PyPI distribution name doesn't match its import
             name — ``Pillow``/``PIL``, ``PyYAML``/``yaml``) stays ``None``:
             under-classifying is honest, a wrong verdict here is not.
        """
        if stmt.is_relative or stmt.level > 0:
            return True
        top_level = stmt.module_name.split('.')[0]
        if not top_level:
            return None
        if top_level in STDLIB_MODULES:
            return False
        if packages is not None and _package_roots(packages, stmt, base_path):
            return True  # a top-level package of the scan (BACK-2559)
        project_root = resolve_project_root(base_path, python_init_chain=True)
        if project_root is None:
            return None
        local_names, external_names = _python_project_inventory(project_root)
        if top_level in local_names:
            return True
        if _normalize_dist_name(top_level) in external_names:
            return False
        return None


# ---------------------------------------------------------------------------
# BACK-1189: manifest-informed project inventory for is_intra_project_import.
#
# Cached per project root (functools.lru_cache on the resolved path string):
# unlike Go's is_intra_project_import (a single small go.mod re-read per
# call, cheap enough uncached), Python's inventory walks the project's
# top-level directory/-ies and parses pyproject.toml/requirements.txt --
# measured hanging past 5 minutes uncached on a ~5,000-file real corpus
# (Home Assistant core) where most files share the same project root, so
# every one of many thousands of unresolved absolute imports was paying a
# full inventory rebuild. Safe within one process/invocation: reveal is a
# one-shot CLI process, so there's no long-lived-daemon staleness concern.
# ---------------------------------------------------------------------------

_DEP_NAME_RE = re.compile(r'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)')


# Node kinds a forward-reference string may sit under between itself and the
# enclosing annotation (`type`): `Optional["X"]`, `typing.List["X"]`, `Callable[["X"], "Y"]`.
_ANNOTATION_CONTAINERS = frozenset({'type_parameter', 'type_parameters', 'generic_type', 'subscript', 'list', 'tuple'})
_SUBSCRIPT_PUNCTUATION = frozenset({'[', ']', ','})


def _span(node) -> Tuple[int, int]:
    return (node.start_byte, node.end_byte)


def _subscript_arguments(container) -> list:
    """The type arguments of a ``type_parameter``, ``type_parameters``, or ``subscript`` node, in order."""
    children = [c for c in _children(container) if c.type not in _SUBSCRIPT_PUNCTUATION]
    return children[1:] if container.type == 'subscript' else children


def _subscript_name(container, analyzer) -> str:
    """Last dotted segment of the subscripted name: ``typing.Literal[...]`` -> ``Literal``."""
    named = container if container.type == 'subscript' else container.parent
    head = _children(named)[0]
    return str(analyzer._get_node_text(head)).rsplit('.', 1)[-1].strip()


def _is_forward_reference(string_node, analyzer) -> bool:
    """True when ``string_node`` is a type (a forward reference) inside an annotation.

    The string must be the annotation or a type argument in a type position.
    Strings inside ``Literal[...]`` are values, and in ``Annotated[T, m1, m2]``
    only ``T`` is a type (pyflakes and ruff agree; BACK-1837).
    """
    child = string_node
    parent = child.parent
    in_annotation = False
    while parent is not None and parent.type in _ANNOTATION_CONTAINERS | {'type'}:
        in_annotation = in_annotation or parent.type == 'type'
        if parent.type in ('type_parameters', 'subscript') or (
            parent.type == 'type_parameter' and parent.parent is not None and parent.parent.type == 'generic_type'
        ):
            name = _subscript_name(parent, analyzer)
            if name == 'Literal':
                return False
            if name == 'Annotated':
                arguments = _subscript_arguments(parent)
                if arguments and _span(child) != _span(arguments[0]):
                    return False
        child, parent = parent, parent.parent
    return in_annotation


def _is_cast_type(string_node, analyzer) -> bool:
    """``cast("X", value)`` and ``typing.cast("X", value)``: the first argument is a type (BACK-3108)."""
    arguments = string_node.parent
    if arguments is None or arguments.type != 'argument_list' or arguments.parent is None:
        return False
    positional = [c for c in _children(arguments) if c.is_named]
    callee = arguments.parent.child_by_field_name('function')
    return (callee is not None and _span(positional[0]) == _span(string_node)
            and str(analyzer._get_node_text(callee)).rsplit('.', 1)[-1] == 'cast')


def _normalize_dist_name(name: str) -> str:
    """PEP 503 normalization: case-fold, collapse runs of -._ to a single '-'."""
    return re.sub(r'[-_.]+', '-', name).lower()


def _parse_requirement_names(path: Path) -> Set[str]:
    """Package names declared in a requirements.txt-shaped file (one
    requirement per line, comments/options/version-specifiers stripped)."""
    names: Set[str] = set()
    try:
        content = path.read_text(encoding='utf-8', errors='ignore')
    except OSError:
        return names
    for line in split_lines(content):
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('-'):
            continue
        match = _DEP_NAME_RE.match(line)
        if match:
            names.add(match.group(1))
    return names


def _parse_pyproject_dependency_names(path: Path) -> Set[str]:
    """Package names declared as dependencies in pyproject.toml -- PEP 621
    ``[project.dependencies]``/``[project.optional-dependencies]``, and
    legacy Poetry's ``[tool.poetry.dependencies]`` table (keys, not values;
    ``python`` itself is a version constraint there, not a dependency)."""
    names: Set[str] = set()
    try:
        with open(path, 'rb') as f:
            data = tomllib.load(f)
    except (OSError, ValueError):
        return names
    project = data.get('project') or {}
    for dep in project.get('dependencies') or []:
        match = _DEP_NAME_RE.match(dep)
        if match:
            names.add(match.group(1))
    for group in (project.get('optional-dependencies') or {}).values():
        for dep in group or []:
            match = _DEP_NAME_RE.match(dep)
            if match:
                names.add(match.group(1))
    poetry_deps = ((data.get('tool') or {}).get('poetry') or {}).get('dependencies') or {}
    names.update(name for name in poetry_deps if name.lower() != 'python')
    return names


def _python_package_units(package_dirs: Set[Path], files: List[Path]) -> List[PackageUnit]:
    """The top-level package of each file's contiguous chain of directories holding __init__.py
    (``package_dirs``, resolved), once each."""
    tops: Set[Path] = set()
    for directory in {f.resolve().parent for f in files}:
        if directory not in package_dirs:
            continue
        while directory.parent in package_dirs and directory.parent != directory:
            directory = directory.parent
        tops.add(directory)
    return [PackageUnit(top / '__init__.py', top.name, top, (top.parent,)) for top in sorted(tops)]


def _package_roots(packages: PackageModel, stmt: ImportStatement, base_path: Path) -> List[Path]:
    """The import root of the scan's top-level package an absolute import names (its first segment):
    the importer's own package when it is that one, else the one package of that name in the scan.
    Several and the importer in none: no root (which copy the program imports is not in the source)."""
    top = stmt.module_name.split('.')[0]
    named = [u for u in packages.units if u.name == top and u.manifest.name == '__init__.py']
    if not named:
        return []
    directory = base_path.resolve()
    own = [u for u in named if u.library_root == directory or u.library_root in directory.parents]
    chosen = own or (named if len(named) == 1 else [])
    return [root for unit in chosen[:1] for root in unit.target_roots]


@lru_cache(maxsize=256)
def _python_project_inventory(project_root: Path) -> Tuple[FrozenSet[str], FrozenSet[str]]:
    """(local top-level import names, declared third-party dist names) for a
    Python project rooted at *project_root* -- the manifest/on-disk inventory
    that upgrades ``is_intra_project_import``'s honest ``None`` for absolute
    imports into a real verdict (BACK-1189). Cached per root -- see the
    module comment above this function."""
    local: Set[str] = set()
    for base in (project_root, project_root / 'src'):
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_dir() and (child / '__init__.py').exists():
                local.add(child.name)
            elif base is project_root and child.suffix == '.py' and child.stem not in (
                'setup', 'conftest'
            ):
                local.add(child.stem)

    external: Set[str] = set()
    external.update(_parse_requirement_names(project_root / 'requirements.txt'))
    external.update(_parse_pyproject_dependency_names(project_root / 'pyproject.toml'))

    return frozenset(local), frozenset(_normalize_dist_name(n) for n in external)


# Backward compatibility: Keep old function-based API
def extract_python_imports(file_path: Path) -> List[ImportStatement]:
    """Extract all import statements from Python file.

    DEPRECATED: Use PythonExtractor().extract_imports() instead.
    Kept for backward compatibility with existing code.
    """
    extractor = PythonExtractor()
    return extractor.extract_imports(file_path)


def extract_python_symbols(file_path: Path) -> Set[str]:
    """Extract all symbol references from Python file.

    DEPRECATED: Use PythonExtractor().extract_symbols() instead.
    Kept for backward compatibility with existing code.
    """
    extractor = PythonExtractor()
    return extractor.extract_symbols(file_path)


__all__ = [
    'PythonExtractor',
    'extract_python_imports',  # deprecated
    'extract_python_symbols',  # deprecated
]

register_request_cache(__name__, _python_project_inventory.cache_clear)
