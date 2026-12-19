"""I001: Unused imports detector.

Detects imports that are never used in the code.
"""

import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ...analyzers.imports.base import get_extractor, get_all_extensions
from ...analyzers.imports.unused import bound_name, is_named_import, unused_entries
from ...utils.causes import failure_cause

logger = logging.getLogger(__name__)


# Initialize file patterns from all registered extractors at module load time
def _initialize_file_patterns():
    """Get all supported file extensions from registered extractors."""
    return sorted(get_all_extensions())


class I001(BaseRule):
    """Detect imports whose name is never used, in every language with an import extractor (see "Verified on").
    One finding per unused name, as Ruff F401 reports it.

    An import counts as used when its name is referenced, listed in __all__ (Python), or re-exported with a
    redundant alias (import yaml as yaml, the PEP 484 form). A module that imports an optional dependency only to
    hand it to other modules (try: import yaml / except ImportError: yaml = None) is flagged unless it uses one of
    those two spellings.
    """

    code = "I001"
    scope = RuleScope.FILE
    message = "Unused import detected"
    category = RulePrefix.I
    severity = Severity.MEDIUM
    file_patterns = _initialize_file_patterns()  # Populated at module load time
    version = "2.0.0"

    def _detections_for(self, stmt, symbols_used: set, exports: set, file_path: str) -> List[Detection]:
        """One detection per unused name (matches Ruff F401); the decision itself
        lives in analyzers/imports/unused.py, shared with imports://?unused."""
        detections: List[Detection] = []
        # Non-Python imports are quoted from source, not re-rendered in Python
        # syntax (`from k8s.io/api/core/v1 import core`, BACK-1397).
        is_python = file_path.endswith(('.py', '.pyi'))
        source_context = '' if is_python else stmt.source_line.strip()
        for entry in unused_entries(stmt, symbols_used, frozenset(exports)):
            # The message names the binding (ruff F401 style: `typing.List`), so two
            # unused names on one line are two distinguishable findings (BACK-2221).
            if is_named_import(stmt):
                dotted = stmt.module_name if stmt.module_name.endswith('.') else f"{stmt.module_name}."
                subject = f"{dotted}{entry}" if is_python else entry
                context = source_context or f"from {stmt.module_name} import {entry}"
                suggestion = f"Remove unused import: `{bound_name(entry)}`"
            else:
                subject = f"{stmt.module_name} as {stmt.alias}" if stmt.alias else stmt.module_name
                context = f"import {stmt.module_name}"
                if stmt.alias:
                    context += f" as {stmt.alias}"
                suggestion = f"Remove unused import: {source_context or context}"
                context = source_context or context
            detections.append(self.create_detection(
                file_path=file_path,
                line=stmt.line_number,
                message=f"{self.message}: {subject}",
                column=1,
                suggestion=suggestion,
                context=context,
            ))
        return detections

    def check(self,
             file_path: str,
             structure: Optional[Dict[str, Any]],
             content: str) -> List[Detection]:
        """
        Check for unused imports in supported languages.

        Args:
            file_path: Path to source file (Python, JavaScript, Go, Rust)
            structure: Parsed structure (not used)
            content: File content

        Returns:
            List of detections for unused imports
        """
        detections: List[Detection] = []
        path = Path(file_path)

        # __init__.py imports are public API / side-effect registrations — skip
        if path.name == '__init__.py':
            return detections

        # Get language-specific extractor
        extractor = get_extractor(path)
        if not extractor:
            logger.debug(f"No extractor found for {file_path}")
            return detections

        try:
            # Extract imports and symbols used (common to all languages)
            imports = extractor.extract_imports(path)
            symbols_used = extractor.extract_symbols(path)

            # Extract exports (__all__ for Python, not applicable to other languages yet)
            exports = set()
            if hasattr(extractor, 'extract_exports'):
                exports = extractor.extract_exports(path)
        except Exception as e:  # boundary-ok: broad-except -- the extractors walk tree-sitter nodes of arbitrary user source in several languages (native binding, no enumerable error set); one file must not end the run, and it is recorded as this rule's unavailable outcome with the file as subject
            logger.warning(f"I001: failed to analyze {file_path}: {e}")
            return self.unavailable(f"import extraction failed: {failure_cause(e)}", file_path)

        # BACK-982: a parse failure makes extract_symbols() return an empty
        # set indistinguishable from "genuinely uses nothing" -- comparing
        # imports against that would flag every import in the file as unused
        # (a false positive, not a missing result). Skip rather than report.
        # BACK-1598: debug, not warning -- `check` already marks the file
        # ("did not parse cleanly") and overview/architecture/deps state the
        # partial-parse set once; a warning here was one stderr line per file.
        if extractor.parse_failed:
            logger.debug(
                "I001: %s failed to parse -- skipping unused-import check "
                "(result would be unreliable, not confirmed clean)",
                file_path,
            )
            return detections

        for stmt in imports:
            detections.extend(self._detections_for(stmt, symbols_used, exports, file_path))

        return detections
