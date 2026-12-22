"""N003: Nginx proxy location missing recommended headers.

Detects proxy_pass locations that lack important proxy headers
for proper client IP forwarding and protocol handling.

Example of violation:
    location /api {
        proxy_pass http://backend;
        # Missing: proxy_set_header X-Real-IP, X-Forwarded-For, etc.
    }
"""

import re
from typing import List, Dict, Any, FrozenSet, Iterator, Optional, Set, Tuple

from ...utils.nginx_conf import directives, iter_blocks
from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import NGINX_FILE_PATTERNS, nginx_resolve_include, nginx_strip_comments


class N003(BaseRule):
    """Detect proxy locations missing recommended headers."""

    code = "N003"
    scope = RuleScope.CROSS_FILE
    message = "Proxy location missing recommended headers"
    category = RulePrefix.N
    severity = Severity.MEDIUM
    file_patterns = NGINX_FILE_PATTERNS

    # Important headers for proxying
    RECOMMENDED_HEADERS = {
        'X-Real-IP': 'Forwards client IP to backend',
        'X-Forwarded-For': 'Forwards proxy chain to backend',
        'X-Forwarded-Proto': 'Forwards original protocol (http/https)',
        'Host': 'Preserves original Host header',
    }

    # Minimum headers that should be present
    MINIMUM_HEADERS = {'X-Real-IP', 'X-Forwarded-For'}

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check for proxy locations missing recommended headers."""
        detections: List[Detection] = []
        content = nginx_strip_comments(content)

        for location_path, proxy_line, present_headers in self._proxied_locations(content, file_path):
            missing_minimum = self.MINIMUM_HEADERS - present_headers

            if missing_minimum:
                missing_list = ', '.join(sorted(missing_minimum))
                detections.append(self.create_detection(
                    file_path=file_path,
                    line=proxy_line,
                    message=f"Proxy location '{location_path}' missing headers: {missing_list}",
                    suggestion=self._build_suggestion(missing_minimum),
                    context=f"location {location_path} {{ proxy_pass ...; }}"
                ))

        return detections

    def _proxied_locations(self, text: str, file_path: str, before: int = 0,
                           inherited: FrozenSet[str] = frozenset()) -> Iterator[Tuple[str, int, Set[str]]]:
        """(path, line of its proxy_pass, headers in force) for each location that proxies, at any nesting.
        A location answers for its own directives, not a nested location's, and
        inherits the headers around it only when it sets none itself, as nginx does."""
        for block in iter_blocks(text, 'location'):
            own, end = '', 0
            for inner in iter_blocks(block.body, 'location'):
                own += block.body[end:inner.body_start] + '\n' * inner.body.count('\n')
                end = inner.body_start + len(inner.body)
            own += block.body[end:]
            headers = frozenset(self._find_proxy_headers(own, file_path)) or inherited
            first_line = before + block.body_line
            proxy = next((d for d in directives(own) if d.name == 'proxy_pass'), None)
            if proxy is not None:
                yield block.header, first_line + proxy.line, set(headers)
            yield from self._proxied_locations(block.body, file_path, first_line - 1, headers)

    # Pattern to find include directives
    INCLUDE_PATTERN = re.compile(r'include\s+([^;]+);', re.IGNORECASE)
    # Pattern to find proxy_set_header directives
    HEADER_PATTERN = re.compile(r'proxy_set_header\s+(\S+)', re.IGNORECASE)

    def _find_proxy_headers(self, location_body: str, file_path: str = "") -> Set[str]:
        """Find which proxy headers are set in the location block, including via includes."""
        present = set()

        for match in self.HEADER_PATTERN.finditer(location_body):
            present.add(match.group(1))

        # Resolve include directives and check included files for headers
        for inc_match in self.INCLUDE_PATTERN.finditer(location_body):
            include_path = inc_match.group(1).strip()
            resolved = nginx_resolve_include(include_path, file_path)
            if resolved is None:
                # Can't find the include file — assume it may satisfy the requirement
                present.update(self.MINIMUM_HEADERS)
                continue
            try:
                with open(resolved, encoding='utf-8', errors='replace') as fh:
                    inc_content = nginx_strip_comments(fh.read())
                for hm in self.HEADER_PATTERN.finditer(inc_content):
                    present.add(hm.group(1))
            except (OSError, ValueError):
                # Can't read the file — suppress rather than false-positive
                present.update(self.MINIMUM_HEADERS)

        return present

    def _build_suggestion(self, missing_headers: Set[str]) -> str:
        """Build suggestion text for missing headers."""
        suggestions = []
        if 'X-Real-IP' in missing_headers:
            suggestions.append("proxy_set_header X-Real-IP $remote_addr;")
        if 'X-Forwarded-For' in missing_headers:
            suggestions.append("proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;")
        if 'X-Forwarded-Proto' in missing_headers:
            suggestions.append("proxy_set_header X-Forwarded-Proto $scheme;")
        if 'Host' in missing_headers:
            suggestions.append("proxy_set_header Host $host;")

        return "Add: " + " ".join(suggestions)
