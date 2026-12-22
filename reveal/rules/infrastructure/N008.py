"""N008: HTTPS server block missing Strict-Transport-Security header.

A server block with a TLS listener (`ssl`, or port 443) and no Strict-Transport-Security (HSTS)
header means browsers never learn to pin this site to HTTPS. An intercepted
first HTTP request can strip TLS for the entire session (SSL stripping).

Detection checks (in priority order):
1. The global nginx.conf http{} block and its one-level-deep includes.
2. The server block itself and any resolved includes one level deep.

If HSTS is set globally (http{} level), all vhosts are covered — no per-site
detections are emitted.

Suppress per-server with: # reveal:allow-no-hsts
Fix: add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
"""

import re
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import (
    NGINX_FILE_PATTERNS,
    NGINX_INCLUDE_PATTERN,
    nginx_conf_http_level_has,
    nginx_resolve_include,
    nginx_server_blocks,
    nginx_server_name,
    nginx_strip_comments,
    nginx_tls_listen,
)


class N008(BaseRule):
    """Detect HTTPS server blocks without a Strict-Transport-Security header."""

    code = "N008"
    scope = RuleScope.CROSS_FILE
    message = "HTTPS site missing Strict-Transport-Security header"
    category = RulePrefix.N
    severity = Severity.HIGH
    file_patterns = NGINX_FILE_PATTERNS

    HSTS_PATTERN = re.compile(
        r'add_header\s+Strict-Transport-Security\b', re.IGNORECASE
    )
    SUPPRESS_PATTERN = re.compile(r'#\s*reveal:allow-no-hsts')

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        detections: List[Detection] = []
        content = nginx_strip_comments(content)

        # If HSTS is set globally in nginx.conf http{}, all vhosts are covered.
        if self._has_global_hsts(file_path):
            return detections

        for server in nginx_server_blocks(content):
            block = server.body
            listen = nginx_tls_listen(server)
            if listen is None:
                continue

            if self.SUPPRESS_PATTERN.search(block):
                continue

            if self._has_hsts(block, file_path):
                continue

            listen_line = listen.line
            server_name = nginx_server_name(server)
            name_str = f"'{server_name}'" if server_name else 'server block'

            detections.append(self.create_detection(
                file_path=file_path,
                line=listen_line,
                message=f"{name_str} (line {listen_line}): HTTPS site missing Strict-Transport-Security header",
                suggestion=(
                    'add_header Strict-Transport-Security '
                    '"max-age=31536000; includeSubDomains" always;'
                ),
                context=f"listen {listen.args}  (no Strict-Transport-Security)",
            ))

        return detections

    def _has_global_hsts(self, file_path: str) -> bool:
        """Return True if HSTS is set in the global nginx.conf http{} block.

        Checks the http{} block and one level of includes from it.  When nginx.conf
        cannot be found or read, returns False (no suppression).
        """
        return nginx_conf_http_level_has(file_path, self.HSTS_PATTERN)

    def _has_hsts(self, block: str, file_path: str) -> bool:
        """Return True if HSTS header is set in block or any included snippet."""
        if self.HSTS_PATTERN.search(block):
            return True
        for inc_match in NGINX_INCLUDE_PATTERN.finditer(block):
            resolved = nginx_resolve_include(inc_match.group(1).strip(), file_path)
            if resolved is None:
                return True  # can't verify — suppress rather than false-positive
            try:
                with open(resolved, encoding='utf-8', errors='replace') as fh:
                    if self.HSTS_PATTERN.search(nginx_strip_comments(fh.read())):
                        return True
            except (OSError, ValueError):
                return True  # unreadable — suppress
        return False
