"""B005: Dead import detector.

Detects import statements that reference modules that don't exist or can't be
resolved. This catches orphaned imports left behind after refactoring.

BACK-465: detection is deliberately limited to what is provable from the
filesystem alone — relative imports, and absolute imports of the analyzed
project's *own* packages (resolved against the project root). An absolute
import of a third-party module is NEVER flagged just because it isn't
importable in reveal's own environment: `find_spec` against the analyzer's
venv is not evidence the module doesn't exist for the analyzed project (it
would flag every uninstalled dependency of every external repo). Such imports
are treated as 'unknown' and left alone.

BACK-1011: the JS/TS port reuses the same provable-absence boundary via
JavaScriptExtractor.is_intra_project_import()/resolve_import() (already
built for depends://'s import graph) — a specifier is only flagged when the
extractor itself says it SHOULD resolve locally (relative path, a matching
tsconfig `paths` alias, or a workspace-package name) and then can't find the
target. A bare npm specifier ('react', '@angular/core') with no matching
alias is 'unknown', exactly like an uninstalled third-party Python package —
never flagged. Not ported to Java/C#/Go/etc: those need build-file-aware
package/namespace resolution reveal doesn't have (see BACK-1011 note #1) —
a separate, larger scope than this relative/alias-only slice.
"""

import ast
import os
from dataclasses import replace
from pathlib import Path
from typing import List, Dict, Any, Optional
from importlib.util import find_spec

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ..base_mixins import ASTParsingMixin
from ..imports import STDLIB_MODULES
from ...analyzers.imports.javascript import JavaScriptExtractor
from ...analyzers.imports.javascript_require import foreign_require_lines
from ...analyzers.imports.javascript_workspaces import exported_by_workspace
from ...analyzers.imports.types import ImportStatement
from ...utils.gitignore import would_be_ignored
from ...utils.path_utils import python_package_top
from ...utils.pyparse import statement_index


# ERROR_INVALID_NAME: Windows cannot hold the name (`a.css?url`), so no file has it.
_WINDOWS_INVALID_NAME = 123


class B005(BaseRule, ASTParsingMixin):
    """Detect imports referencing non-existent modules."""

    code = "B005"
    scope = RuleScope.CROSS_FILE
    message = "Import references non-existent or unresolvable module"
    category = RulePrefix.B
    severity = Severity.HIGH
    # JS/TS files are checked through JavaScriptExtractor's resolver, so they are
    # exactly the extensions it claims (registry-derived, BACK-1255).
    _JS_LIKE_EXTENSIONS = frozenset(JavaScriptExtractor.extensions)
    file_patterns = ['.py', *sorted(_JS_LIKE_EXTENSIONS)]
    version = "1.1.0"

    def _check_import_statement(self,
                                node: ast.Import,
                                file_path: str,
                                file_dir: Path,
                                project_root: Path) -> List[Detection]:
        """Check 'import X' statement for dead imports.

        Args:
            node: AST Import node
            file_path: Path to the file being checked
            file_dir: Directory containing the file
            project_root: Resolved project root for same-project resolution

        Returns:
            List of detections for dead imports
        """
        detections: List[Detection] = []
        for alias in node.names:
            module_name = alias.name.split('.')[0]
            if self._absolute_import_status(alias.name, file_dir, project_root) == 'dead':
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=node.lineno,
                    column=node.col_offset + 1,
                    message=f"Import '{alias.name}' references a missing project module",
                    suggestion=f"Remove the orphaned import or fix the path '{module_name}'",
                    context=f"import {alias.name}"
                ))
        return detections

    def _check_from_import_statement(self,
                                     node: ast.ImportFrom,
                                     file_path: str,
                                     file_dir: Path,
                                     project_root: Path) -> List[Detection]:
        """Check 'from X import Y' statement for dead imports.

        Args:
            node: AST ImportFrom node
            file_path: Path to the file being checked
            file_dir: Directory containing the file
            project_root: Resolved project root for same-project resolution

        Returns:
            List of detections for dead imports
        """
        detections: List[Detection] = []

        if not node.module:
            return detections

        # Handle relative imports
        if node.level > 0:
            if not self._relative_import_exists(node, file_path):
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=node.lineno,
                    column=node.col_offset + 1,
                    message=f"Relative import '{'.' * node.level}{node.module or ''}' cannot be resolved",
                    suggestion="Check that the referenced module exists in the package",
                    context=f"from {'.' * node.level}{node.module or ''} import ..."
                ))
        else:
            # Absolute import
            module_name = node.module.split('.')[0]
            if self._absolute_import_status(node.module, file_dir, project_root) == 'dead':
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=node.lineno,
                    column=node.col_offset + 1,
                    message=f"Import from '{node.module}' references a missing project module",
                    suggestion=f"Remove the orphaned import or fix the path '{module_name}'",
                    context=f"from {node.module} import ..."
                ))

        return detections

    def _find_optional_import_lines(self, tree: ast.AST) -> set:
        """Return line numbers of imports inside try/except ImportError blocks.

        The try/except ImportError pattern is canonical Python for optional
        dependencies. Imports in these blocks should not be flagged as broken.
        """
        optional_lines: set = set()

        def _handler_catches_import_error(handler: ast.ExceptHandler) -> bool:
            if handler.type is None:
                return True  # bare except — assume it covers ImportError
            if isinstance(handler.type, ast.Name):
                return handler.type.id in ('ImportError', 'ModuleNotFoundError')
            if isinstance(handler.type, ast.Tuple):
                return any(
                    isinstance(el, ast.Name) and el.id in ('ImportError', 'ModuleNotFoundError')
                    for el in handler.type.elts
                )
            return False

        statements, parents = statement_index(tree)
        covers: Dict[int, bool] = {}  # id(Try) -> catches ImportError

        def _try_covers(try_node: ast.Try) -> bool:
            if id(try_node) not in covers:
                covers[id(try_node)] = any(_handler_catches_import_error(h)
                                           for h in try_node.handlers)
            return covers[id(try_node)]

        # An import is optional when, anywhere above it, it sits in the *body* of a
        # try whose handlers catch ImportError (its handlers and `else` do not count).
        for node in statements:
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            child: ast.AST = node
            parent: Optional[ast.AST] = parents.get(node)
            while parent is not None:
                if (isinstance(parent, ast.Try) and any(child is s for s in parent.body)
                        and _try_covers(parent)):
                    optional_lines.add(node.lineno)
                    break
                child, parent = parent, parents.get(parent)

        return optional_lines

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """
        Check for imports that reference non-existent modules.

        Args:
            file_path: Path to Python file
            structure: Parsed structure (not used)
            content: File content

        Returns:
            List of detections for dead imports
        """
        if Path(file_path).suffix.lower() in self._JS_LIKE_EXTENSIONS:
            return self._check_js_like(file_path)

        tree, detections = self._parse_python_or_skip(content, file_path)
        if tree is None:
            return detections

        optional_lines = self._find_optional_import_lines(tree)
        file_dir = Path(file_path).parent
        project_root = self._find_project_root(file_dir)
        for node in statement_index(tree)[0]:
            if getattr(node, 'lineno', None) in optional_lines:
                continue
            if isinstance(node, ast.Import):
                detections.extend(self._check_import_statement(
                    node, file_path, file_dir, project_root))
            elif isinstance(node, ast.ImportFrom):
                detections.extend(self._check_from_import_statement(
                    node, file_path, file_dir, project_root))

        return detections

    def _find_project_root(self, file_dir: Path) -> Path:
        """Return the directory absolute imports resolve against: the parent of
        the topmost package directory, or the file's own directory when it isn't
        inside a package. This is what lets an absolute import of the project's
        own package (`from homeassistant.core import ...` inside
        homeassistant/components/mqtt/) resolve against the tree on disk
        instead of being flagged (BACK-465). Not the project root (BACK-612
        keeps that question separate); the climb is the shared one (BACK-1372).
        """
        top = python_package_top(file_dir)
        return top.parent if top is not None else file_dir

    def _same_project_module(self, dotted: str, project_root: Path) -> Optional[bool]:
        """Resolve an absolute dotted module path against the project root.

        Returns:
            True  — the module resolves on disk under the project root.
            False — the top-level package is part of this project but the full
                    dotted path does not exist (a genuine dead import).
            None  — the top-level package is not part of this project
                    (third-party / unknown; absence cannot be proven).
        """
        parts = dotted.split('.')
        top = parts[0]
        top_is_local = (
            (project_root / top / "__init__.py").exists()
            or (project_root / f"{top}.py").exists()
        )
        if not top_is_local:
            return None

        target = project_root
        for i, part in enumerate(parts):
            pkg_dir = target / part
            if pkg_dir.is_dir() and (pkg_dir / "__init__.py").exists():
                target = pkg_dir  # descend into sub-package
            elif pkg_dir.is_dir():
                target = pkg_dir  # namespace package (no __init__.py) — accept
            elif i == len(parts) - 1 and (target / f"{part}.py").exists():
                return True  # final component is a module file
            else:
                self._prove_absent(target / f"{part}.py")
                # component missing → same-project dead import, unless a build writes it
                return None if would_be_ignored(target / f"{part}.py") else False
        return True

    def _absolute_import_status(self, dotted: str, file_dir: Path, project_root: Path) -> str:
        """Classify an absolute import as 'exists', 'dead', or 'unknown'.

        'dead' is returned only when absence is provable from the filesystem
        (a same-project module path that doesn't exist). Third-party modules
        not installed in reveal's environment are 'unknown', never 'dead'.
        """
        top = dotted.split('.')[0]
        if top in STDLIB_MODULES:
            return 'exists'

        resolved = self._same_project_module(dotted, project_root)
        if resolved is True:
            return 'exists'
        if resolved is False:
            return 'dead'

        # Not part of this project. A positive find_spec proves existence; a
        # miss proves nothing (dependency may simply be uninstalled here).
        try:
            if find_spec(top) is not None:
                return 'exists'
        except (ModuleNotFoundError, ValueError, ImportError):
            pass
        return 'unknown'

    @staticmethod
    def _prove_absent(path: Path) -> None:
        """Raise when *path* could not be looked at, so it is not reported as missing: from 3.14
        ``exists``/``is_file`` answer False for an unreadable target, where earlier versions raise."""
        try:
            os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError as error:
            if getattr(error, 'winerror', None) != _WINDOWS_INVALID_NAME:
                raise

    def _relative_import_exists(self, node: ast.ImportFrom, file_path: str) -> bool:
        """Check if a relative import can be resolved."""
        file_dir = Path(file_path).parent

        # Go up 'level' directories
        target_dir = file_dir
        for _ in range(node.level - 1):
            target_dir = target_dir.parent

        if node.module:
            # from .foo import bar -> check for foo.py or foo/
            parts = node.module.split('.')
            for part in parts:
                if (target_dir / f"{part}.py").exists():
                    return True
                if (target_dir / part).is_dir():
                    target_dir = target_dir / part
                else:
                    self._prove_absent(target_dir / f"{part}.py")
                    return would_be_ignored(target_dir / f"{part}.py")
            return True
        else:
            # from . import foo -> check __init__.py exists
            if (target_dir / "__init__.py").exists():
                return True
            self._prove_absent(target_dir / "__init__.py")
            return False

    # ── JavaScript / TypeScript (BACK-1011) ──────────────────────────────────

    @staticmethod
    def _resolved_elsewhere(stmt: ImportStatement, extractor: JavaScriptExtractor, base_path: Path) -> bool:
        """Whether a build step, not the source tree, supplies the module (BACK-3108)."""
        if '/+types/' in stmt.module_name:  # React Router writes these
            return True
        if not stmt.module_name.startswith('.') and exported_by_workspace(stmt.module_name, base_path):
            return True
        if any(would_be_ignored(f'{target}{suffix}') for target in extractor.local_targets(stmt.module_name, base_path)
               for suffix in ('', '.ts', '.js', '.d.ts')):
            return True
        named, query, _ = stmt.module_name.partition('?')  # a bundler's `./a.css?url` reads ./a.css
        return bool(query) and ((base_path / named).is_file()
                                or extractor.resolve_import(replace(stmt, module_name=named), base_path) is not None)

    def _check_js_like(self, file_path: str) -> List[Detection]:
        """Check JS/TS source for a specifier that the extractor itself says
        SHOULD resolve locally (relative path, or a matching tsconfig/
        workspace alias) but can't find on disk. A bare npm specifier with no
        matching alias is 'unknown' (is_intra_project_import returns False)
        and is never flagged, mirroring the Python side's third-party-import
        handling.

        Reads the file from disk via JavaScriptExtractor (its extract_imports
        always parses file_path directly, ignoring any in-memory content) --
        the same source every other consumer of the JS import graph (I002,
        depends://, imports://) uses.
        """
        path = Path(file_path)
        extractor = JavaScriptExtractor()
        imports = extractor.extract_imports(path)
        if extractor.parse_failed:
            return []

        base_path = path.parent
        detections: List[Detection] = []
        missing = [stmt for stmt in imports if extractor.is_intra_project_import(stmt, base_path)
                   and extractor.resolve_import(stmt, base_path) is None
                   and not self._resolved_elsewhere(stmt, extractor, base_path)]
        foreign = foreign_require_lines(extractor, path) if missing else set()
        for stmt in missing:
            if stmt.line_number in foreign:
                continue
            if stmt.module_name.startswith('.'):
                self._prove_absent(base_path / stmt.module_name)

            detections.append(self.create_detection(
                file_path=file_path,
                line=stmt.line_number,
                message=f"Import '{stmt.module_name}' references a missing module",
                suggestion=f"Remove the orphaned import or fix the path '{stmt.module_name}'",
                context=stmt.source_line.strip() or f"import ... from '{stmt.module_name}'",
            ))

        return detections
