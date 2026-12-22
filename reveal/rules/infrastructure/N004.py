"""N004: Nginx ACME challenge path inconsistency detection.

Detects when multiple server blocks have different root paths for ACME challenge
locations. This can cause Let's Encrypt certificate renewal failures when some
domains point to different webroot directories.

Example of violation:
    server {
        server_name domain-a.com;
        location /.well-known/acme-challenge/ {
            root /home/user1/public_html;  # Path A
        }
    }
    server {
        server_name domain-b.com;
        location /.well-known/acme-challenge/ {
            root /home/user2/public_html;  # Path B - inconsistent!
        }
    }

Real-world context:
    This rule was developed to catch SSL renewal failures where nginx configs
    point ACME challenges to different directories than where validation files
    are written (e.g., by cPanel AutoSSL). When all domains should use the same
    webroot but some have diverged, this rule flags the inconsistency.
"""

from typing import List, Dict, Any, Optional
from collections import defaultdict

from ...utils.nginx_conf import directives, iter_blocks
from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from . import NGINX_FILE_PATTERNS, nginx_server_blocks, nginx_server_name


class N004(BaseRule):
    """Detect inconsistent ACME challenge root paths across server blocks."""

    code = "N004"
    scope = RuleScope.FILE
    message = "Inconsistent ACME challenge root paths detected"
    category = RulePrefix.N
    severity = Severity.HIGH
    file_patterns = NGINX_FILE_PATTERNS

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check for inconsistent ACME challenge paths."""
        detections: List[Detection] = []

        # Collect all ACME challenge configs: path -> [(server_name, line)]
        acme_paths: Dict[str, List[tuple]] = defaultdict(list)

        for block in nginx_server_blocks(content):
            server_name = nginx_server_name(block) or "unnamed"
            for location in iter_blocks(block.body, 'location'):
                if not self._is_acme(location.header):
                    continue
                root = next((d for d in directives(location.body) if d.name == 'root'), None)
                if root is not None:
                    acme_paths[root.args.strip('"\'')].append((server_name, block.body_line + location.line - 1))
                break

        # Report inconsistent paths (more than one unique root path)
        if len(acme_paths) > 1:
            # Find the most common path (likely the "correct" one)
            path_counts = [(path, len(servers)) for path, servers in acme_paths.items()]
            path_counts.sort(key=lambda x: x[1], reverse=True)
            common_path, common_count = path_counts[0]

            # Report each divergent path
            for root_path, servers in acme_paths.items():
                if root_path != common_path:
                    # Get first server as example
                    example_server, line = servers[0]
                    server_count = len(servers)

                    detections.append(self.create_detection(
                        file_path=file_path,
                        line=line,
                        message=f"ACME challenge root '{root_path}' differs from common path '{common_path}' ({server_count} server(s) affected)",
                        suggestion=f"Verify this path is intentional. Most servers ({common_count}) use '{common_path}'",
                        context=f"Affected: {', '.join(s[0] for s in servers[:3])}" + (f" (+{server_count - 3} more)" if server_count > 3 else "")
                    ))

        return detections

    @staticmethod
    def _is_acme(header: str) -> bool:
        """True for a location header naming the challenge path, whatever its modifier (`=`, `^~`, `~`)."""
        words = header.split()
        return bool(words) and words[-1].strip('"\'').strip('^/').lower() == '.well-known/acme-challenge'
