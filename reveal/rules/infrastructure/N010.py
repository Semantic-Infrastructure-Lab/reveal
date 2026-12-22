"""N010: Deprecated X-XSS-Protection header present.

X-XSS-Protection was removed from the W3C spec and is ignored by Chrome since
2019 and Firefox since 2023. Its presence signals an outdated config and can
actually introduce vulnerabilities in older IE/Edge versions.

The modern replacement is Content-Security-Policy.

When the header comes from a shared snippet, the snippet file path is surfaced
so the fix is obvious — editing one snippet fixes all affected sites.

Suppress with: # reveal:allow-xss-protection
"""

import os
import re
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import NGINX_FILE_PATTERNS, nginx_resolve_include, nginx_server_blocks, nginx_server_name, nginx_strip_comments


class N010(BaseRule):
    """Detect deprecated X-XSS-Protection header in nginx configs."""

    code = "N010"
    scope = RuleScope.CROSS_FILE
    message = "Deprecated X-XSS-Protection header present"
    category = RulePrefix.N
    severity = Severity.LOW
    file_patterns = NGINX_FILE_PATTERNS

    XSS_PROTECTION_PATTERN = re.compile(
        r'add_header\s+X-XSS-Protection\b', re.IGNORECASE
    )
    INCLUDE_PATTERN = re.compile(r'include\s+([^;]+);', re.IGNORECASE)
    SUPPRESS_PATTERN = re.compile(r'#\s*reveal:allow-xss-protection')

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        detections: List[Detection] = []
        reported_snippets: set = set()
        live = nginx_strip_comments(content)  # a commented-out header sends nothing (BACK-3090)

        # Check the file itself
        if self.XSS_PROTECTION_PATTERN.search(live):
            if not self.SUPPRESS_PATTERN.search(content):
                line = self._find_pattern_line(live, self.XSS_PROTECTION_PATTERN)
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=line,
                    message="Deprecated X-XSS-Protection header — remove and add Content-Security-Policy instead",
                    suggestion="Remove X-XSS-Protection; add 'add_header Content-Security-Policy \"default-src \\'self\\'\";'",
                    context="add_header X-XSS-Protection ...",
                ))
                return detections  # reported inline, skip snippet scan

        # Check included snippets for any server block
        for server in nginx_server_blocks(content):
            block = server.body
            if self.SUPPRESS_PATTERN.search(block):
                continue
            for inc_match in self.INCLUDE_PATTERN.finditer(block):
                include_path = inc_match.group(1).strip()
                resolved = nginx_resolve_include(include_path, file_path)
                if resolved is None or resolved in reported_snippets:
                    continue
                try:
                    with open(resolved, encoding='utf-8', errors='replace') as fh:
                        snippet = nginx_strip_comments(fh.read())
                    if self.XSS_PROTECTION_PATTERN.search(snippet):
                        reported_snippets.add(resolved)
                        snip_line = self._find_pattern_line(snippet, self.XSS_PROTECTION_PATTERN)
                        server_name = nginx_server_name(server)
                        name_str = f"'{server_name}' via" if server_name else "via"
                        detections.append(self.create_detection(
                            file_path=resolved,
                            line=snip_line,
                            message=(
                                f"{name_str} {os.path.basename(resolved)}: "
                                "Deprecated X-XSS-Protection header — remove and add Content-Security-Policy instead"
                            ),
                            suggestion="Remove X-XSS-Protection line from snippet",
                            context=f"include {include_path}",
                        ))
                except (OSError, ValueError):
                    pass

        return detections

    def _find_pattern_line(self, content: str, pattern: re.Pattern) -> int:
        m = pattern.search(content)
        if m:
            return content[:m.start()].count('\n') + 1
        return 1
