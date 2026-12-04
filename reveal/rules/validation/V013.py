"""V013: Adapter count accuracy in documentation.

Validates that documented adapter counts match the registered URI adapters.
Prevents documentation drift when adapters are added (see BACK-388).

Example violation:
    - A doc claims: "22 adapters"
    - Actually registered: 25 production adapters
    - Result: Documentation out of sync

Counting:
    - The adapters reveal advertises: list_public_schemes(), the same set
      `reveal help://adapters`, --discover and help:// list (no internal reveal://,
      no test/demo scaffold schemes; BACK-1610). Strict equality: both
      overclaims and stale underclaims are drift and are flagged.

Scope:
    - Checks every current-claim doc (README, ARCHITECTURE, QUICK_START,
      WHY_REVEAL), skipping version-history lines.
"""

from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from .utils import find_reveal_root, iter_current_claim_docs, scan_doc_for_counts


class V013(BaseRule):
    """Validate documented adapter counts match registered adapters."""

    code = "V013"
    scope = RuleScope.CROSS_FILE
    message = "Adapter count mismatch in documentation"
    category = RulePrefix.V
    severity = Severity.MEDIUM  # Important for releases
    file_patterns = []  # No file-extension form; reveal:// self-check only
    uri_patterns = ['^reveal://.*']
    internal = True  # reveal-internal self-check, never applies to external user code
    # "5 minutes to configure 22 adapters" can't misattribute the count.
    _ADAPTER_PATTERNS = [
        r'(\d+)\s+adapters?\b',                 # "22 adapters"
        r'(\d+)\s+URI\s+adapters?\b',           # "25 URI adapters"
        r'(\d+)\s+Built-in\s+Adapters?\b',      # "25 Built-in Adapters"
    ]

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check adapter count accuracy across documentation files."""
        if not file_path.startswith('reveal://'):
            return []

        detections: List[Detection] = []

        reveal_root = find_reveal_root()
        if not reveal_root:
            return self.unavailable("reveal source root unavailable")
        project_root = reveal_root.parent

        actual_count = self._count_production_adapters()

        for rel_path, doc_path in iter_current_claim_docs(project_root):
            seen: set = set()
            for line_num, claimed in scan_doc_for_counts(doc_path, self._ADAPTER_PATTERNS):
                # A line matching both "N adapters" and "N URI adapters" yields
                # the same (line, count) twice — dedupe.
                if (line_num, claimed) in seen:
                    continue
                seen.add((line_num, claimed))
                if claimed != actual_count:
                    detections.append(self.create_detection(
                        file_path=rel_path,
                        line=line_num,
                        message=f"Adapter count mismatch: claims {claimed}, actual {actual_count}",
                        suggestion=f"Update {rel_path} line {line_num} to '{actual_count} adapters' (see `reveal help://adapters`)",
                        context=f"Claimed: {claimed}, Actual: {actual_count} URI adapters listed by reveal help://adapters"
                    ))

        return detections

    def _count_production_adapters(self) -> int:
        """Count the live URI adapters (what `reveal help://adapters` lists before its "Retired adapters")."""
        from reveal.adapters.base import list_public_schemes
        from reveal.cli.handlers.introspection import retired_schemes
        retired = retired_schemes()
        return len([scheme for scheme in list_public_schemes() if scheme not in retired])
