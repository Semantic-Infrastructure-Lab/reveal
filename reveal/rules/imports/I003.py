"""
I003: Architectural layer violations.

Detects when code in one architectural layer imports from a forbidden layer,
violating the architecture constraints the project's configuration defines
(.reveal.yaml, [tool.reveal] in pyproject.toml, or the file REVEAL_CONFIG names).

Example .reveal.yaml configuration:
    architecture:
      layers:
        - name: "presentation"
          paths: ["src/routes/**", "src/api/**"]
          allow_imports: ["src/services", "src/models"]
          deny_imports: ["src/database"]

        - name: "services"
          paths: ["src/services/**"]
          allow_imports: ["src/repositories", "src/models"]
          deny_imports: ["src/routes", "src/api"]

        - name: "domain"
          paths: ["src/domain/**"]
          allow_imports: []        # nothing outside the layer itself

A layer may always import its own files. `allow_imports`, when present (even empty), limits the
layer to those files plus the listed prefixes; omit it for no allow list. `deny_imports` wins.
"""

import logging
from pathlib import Path
from typing import Dict, List, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ...analyzers.imports.layers import layer_root, load_layer_config
from ...analyzers.imports.python import extract_python_imports
from ...analyzers.imports.resolver import resolve_python_import
from ...utils.invocation_log import json_answer_running
from ...utils.causes import failure_cause

logger = logging.getLogger(__name__)


def _beside_answer() -> int:
    """The level of a line that repeats this rule's unavailable outcome: each such line is followed by
    ``self.unavailable(...)``, which a JSON answer carries, so beside one it is debug (BACK-2659)."""
    return logging.DEBUG if json_answer_running() else logging.WARNING


class I003(BaseRule):
    """Detect architectural layer violations.

    This rule enforces architectural layer constraints defined in .reveal.yaml.
    It checks that files in a given layer only import from allowed layers.

    Example:
        # In .reveal.yaml
        architecture:
          layers:
            - name: "services"
              paths: ["src/services/**"]
              allow_imports: ["src/repositories"]
              deny_imports: ["src/api"]

        # This would be flagged:
        # src/services/user_service.py
        from src.api import routes  # ❌ services can't import from api
    """

    code = "I003"
    scope = RuleScope.CROSS_FILE
    category = RulePrefix.I
    severity = Severity.HIGH
    message = "Architectural layer violation"
    # extract_python_imports() only understands Python's tree-sitter import node
    # kinds (BACK-432) — on any other language it silently finds zero imports
    # (safe, but the inherited default file_patterns=['*'] falsely advertised
    # universal support and made the rule run its full config-load + parse path
    # on every non-Python file for no reason).
    file_patterns = ['.py']

    def check(
        self,
        file_path: str,
        structure: Optional[Dict[str, Any]],
        content: str,
    ) -> List[Detection]:
        """Check for layer violations in import statements.

        Args:
            file_path: Path to file being checked
            structure: Unused (required by BaseRule interface)
            content: File content

        Returns:
            List of detections for layer violations
        """
        detections: List[Detection] = []
        path = Path(file_path)

        # The layers `imports --violations` enforces, from every config source; an unusable one fails the request
        layer_config = load_layer_config(path.parent)
        if layer_config is None:
            return detections
        project_root = layer_root(path.parent)

        # Extract imports from the file
        try:
            imports = extract_python_imports(path)
        except Exception as e:  # boundary-ok: broad-except -- the extractor walks tree-sitter nodes of arbitrary user source (native binding, no enumerable error set); one file must not end the run, and it is recorded as this rule's unavailable outcome with the file as subject
            logger.log(_beside_answer(), "I003: failed to extract imports from %s: %s", file_path, e)
            return self.unavailable(f"import extraction failed: {failure_cause(e)}", file_path)

        # Check each import against layer rules
        for import_stmt in imports:
            detection = self._check_import_violation(
                import_stmt, file_path, path, layer_config, project_root
            )
            if detection:
                detections.append(detection)

        return detections

    def _check_import_violation(self, import_stmt, file_path, path, layer_config, project_root):
        """Check a single import statement for layer violations. Returns Detection or None."""
        try:
            search_paths = [project_root] if project_root else []
            resolved = resolve_python_import(import_stmt, path.parent, search_paths=search_paths)
            if not resolved:
                return None
            violation = layer_config.check_import(path, resolved, project_root)
            if not violation:
                return None
            layer_name, reason = violation
            return self.create_detection(
                file_path=file_path,
                line=import_stmt.line_number,
                message=reason,
                suggestion=self._create_suggestion(layer_name, layer_config),
                context=f"Import: {import_stmt.module_name}",
            )
        except Exception as e:  # boundary-ok: broad-except -- the resolver runs over arbitrary import strings and layer matching runs user-authored globs (no enumerable error set); one import must not end the file, and it is recorded as this rule's unavailable outcome with file:line as subject
            logger.warning(f"I003: error checking import {import_stmt.module_name} in {file_path}: {e}")
            self.unavailable(
                f"import {import_stmt.module_name} could not be checked: {failure_cause(e)}",
                f"{file_path}:{import_stmt.line_number}")
            return None

    def _create_suggestion(self, layer_name: str, config) -> str:
        """Create helpful suggestion for fixing layer violation.

        Args:
            layer_name: Name of the layer that was violated
            config: LayerConfig instance

        Returns:
            Suggestion string
        """
        # Find the layer definition
        layer = next((lyr for lyr in config.layers if lyr.name == layer_name), None)

        if not layer:
            return "Review architectural layer constraints in .reveal.yaml"

        suggestions = []

        if layer.allow_imports is not None:
            if layer.allow_imports:
                allowed = ", ".join(layer.allow_imports)
                suggestions.append(f"The {layer_name} layer can only import from itself and: {allowed}")
            else:
                suggestions.append(f"The {layer_name} layer cannot import from outside itself")

        if layer.deny_imports:
            denied = ", ".join(layer.deny_imports)
            suggestions.append(f"The {layer_name} layer cannot import from: {denied}")

        if not suggestions:
            return "Review architectural layer constraints in .reveal.yaml"

        suggestions.append("Consider refactoring to move shared code or adjust layer definitions")

        return " | ".join(suggestions)
