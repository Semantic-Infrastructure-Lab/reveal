"""N001: Nginx duplicate backend detection.

Detects when multiple upstreams point to the same backend server:port.
This is a common misconfiguration that can cause traffic routing issues.

Example of violation:
    upstream app1 {
        server 127.0.0.1:8000;
    }
    upstream app2 {
        server 127.0.0.1:8000;  # Same as app1!
    }
"""

import re
from typing import List, Dict, Any, Optional
from collections import defaultdict

from ...utils.nginx_conf import conf_words, is_placeholder, iter_blocks
from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import NGINX_FILE_PATTERNS
from reveal.utils.lines import split_lines


class N001(BaseRule):
    """Detect duplicate backend servers across nginx upstreams."""

    code = "N001"
    scope = RuleScope.FILE
    message = "Multiple upstreams point to the same backend server"
    category = RulePrefix.N
    severity = Severity.HIGH
    file_patterns = NGINX_FILE_PATTERNS

    SERVER_PATTERN = re.compile(
        r'server\s+([^;]+);'
    )

    _INTENT_WORDS = re.compile(r'intentional|by design|same host', re.IGNORECASE)

    def _has_intent_comment(self, content: str, upstream_start_line: int) -> bool:
        """Return True if the 3 lines before upstream_start_line contain an intent comment."""
        lines = split_lines(content)
        check_from = max(0, upstream_start_line - 4)
        check_to = upstream_start_line - 1
        for line in lines[check_from:check_to]:
            stripped = line.lstrip()
            if stripped.startswith('#') and self._INTENT_WORDS.search(stripped):
                return True
        return False

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check for duplicate backend servers across upstreams."""
        detections: List[Detection] = []

        # Parse all upstreams and their servers
        backend_to_upstreams: Dict[str, List[tuple]] = defaultdict(list)

        for block in iter_blocks(content, 'upstream'):
            upstream_name, upstream_body, upstream_start = block.header, block.body, block.line

            # Skip upstreams explicitly marked as intentionally sharing a backend
            if 'reveal:allow-shared-backend' in upstream_body:
                continue

            # Find all server directives in this upstream
            for server_match in self.SERVER_PATTERN.finditer(upstream_body):
                server_spec = server_match.group(1).strip()
                # Normalize: remove weight, backup, etc. - just get host:port
                backend = self._normalize_server(server_spec)
                if backend:
                    server_line = block.body_line + upstream_body[:server_match.start()].count('\n')
                    backend_to_upstreams[backend].append((upstream_name, server_line, upstream_start))

        # Find duplicates
        for backend, upstreams in backend_to_upstreams.items():
            if len(upstreams) > 1:
                first_upstream = upstreams[0][0]
                for upstream_name, line, upstream_start in upstreams[1:]:
                    suggestion = (
                        "Verify this is intentional. If so, add"
                        " '# reveal:allow-shared-backend' inside the upstream block to suppress."
                    )
                    if self._has_intent_comment(content, upstream_start):
                        suggestion += (
                            " (A nearby comment signals intent — if confirmed,"
                            " add the suppression marker to formally acknowledge it.)"
                        )
                    detections.append(self.create_detection(
                        file_path=file_path,
                        line=line,
                        message=f"Upstream '{upstream_name}' shares backend {backend} with '{first_upstream}'",
                        suggestion=suggestion,
                        context=f"Both '{first_upstream}' and '{upstream_name}' → {backend}"
                    ))

        return detections

    def _normalize_server(self, server_spec: str) -> Optional[str]:
        """Extract host:port from server directive, ignoring options; None for a template's placeholder."""
        # Remove common options: weight=N, backup, down, max_fails=N, etc.
        parts = conf_words(server_spec)
        if not parts or is_placeholder(parts[0]):
            return None

        host_port = parts[0]

        # Handle unix sockets
        if host_port.startswith('unix:'):
            return host_port

        # Ensure we have a port (default to 80 if not specified)
        if ':' not in host_port:
            host_port = f"{host_port}:80"

        return host_port
