"""N011: SSL listener missing http2.

'listen 443 ssl' without 'http2' on the same line disables HTTP/2 for the
site. Certbot's --nginx plugin consistently strips 'http2' when it rewrites
listen directives, making this a repeat pattern across Let's Encrypt sites.

HTTP/2 brings header compression, multiplexing, and server push — meaningful
latency wins for modern browsers. The fix is one word per listen directive.

Note: nginx 1.25.1+ uses a separate 'http2 on;' directive instead of
'listen 443 ssl http2'. This rule only fires on the inline form where http2
is absent from the listen line; standalone 'http2 on;' suppresses the finding.

Suppress per-server with: # reveal:allow-no-http2
"""

import re
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import NGINX_FILE_PATTERNS, nginx_listens, nginx_server_blocks, nginx_server_name


class N011(BaseRule):
    """Detect SSL listener lines missing http2."""

    code = "N011"
    scope = RuleScope.FILE
    message = "SSL listener missing http2"
    category = RulePrefix.N
    severity = Severity.LOW
    file_patterns = NGINX_FILE_PATTERNS

    # Modern form: 'http2 on;' as a standalone directive
    HTTP2_ON = re.compile(r'http2\s+on\s*;', re.IGNORECASE)
    SUPPRESS_PATTERN = re.compile(r'#\s*reveal:allow-no-http2')

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        detections: List[Detection] = []

        for server in nginx_server_blocks(content):
            block = server.body

            if self.SUPPRESS_PATTERN.search(block):
                continue

            # 'http2 on;' directive covers all listen lines in the block
            if self.HTTP2_ON.search(block):
                continue

            for listen in nginx_listens(server):
                if 'ssl' not in listen.options or 'http2' in listen.options:
                    continue
                listen_line = listen.line
                listen_text = f'listen {listen.args};'
                fixed = listen_text.rstrip(';').rstrip() + ' http2;'
                server_name = nginx_server_name(server)
                name_str = f"'{server_name}' " if server_name else ""

                detections.append(self.create_detection(
                    file_path=file_path,
                    line=listen_line,
                    message=f"{name_str}(line {listen_line}): SSL listener missing http2",
                    suggestion=(
                        f"{listen_text}  →  {fixed}\n"
                        "(Certbot strips http2 when it rewrites listen directives — re-add after certbot runs)"
                    ),
                    context=listen_text,
                ))

        return detections
