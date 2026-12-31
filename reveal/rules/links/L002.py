"""L002: Broken external links detector.

Detects external links in Markdown files that return HTTP errors (404, 403, etc.).
This rule requires network access and may be slower than L001.
"""

import http.client
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import urlparse
import urllib.request
from urllib.error import URLError, HTTPError
import socket

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ...utils.threadsafe import main_thread_gc
from ...utils.causes import failure_cause
from ...utils.links import link_kind

logger = logging.getLogger(__name__)


class L002(BaseRule):
    """Detect broken external links in Markdown files."""

    code = "L002"
    scope = RuleScope.CROSS_FILE
    message = "Broken external link"
    category = RulePrefix.L
    severity = Severity.LOW  # Lower severity - external links can be transient
    file_patterns = ['.md', '.markdown']
    version = "1.0.0"
    enabled = False  # Network rule: opt-in via .reveal.yaml rules.select: [L002]

    # HTTP request timeout (seconds)
    TIMEOUT = 5

    # User agent to avoid bot blocking
    USER_AGENT = 'Mozilla/5.0 (compatible; Reveal/0.23; +https://github.com/Semantic-Infrastructure-Lab/reveal)'

    def check(self,
             file_path: str,
             structure: Optional[Dict[str, Any]],
             content: str) -> List[Detection]:
        """
        Check for broken external links in Markdown files.

        Args:
            file_path: Path to markdown file
            structure: Parsed structure from markdown analyzer
            content: File content (used as fallback)

        Returns:
            List of detections for broken external links
        """
        detections: List[Detection] = []

        # Get links from structure (analyzer already parsed them)
        if structure and 'links' in structure:
            links = structure['links']
        else:
            # Fallback: extract links if not in structure
            from ...registry import get_analyzer
            analyzer_class = get_analyzer(file_path)
            if analyzer_class:
                analyzer = analyzer_class(file_path)
                links = analyzer._extract_links()
            else:
                return detections

        # Collect external HTTP(S) links to check
        external_links = [
            (link.get('text', ''), link.get('url', ''), link.get('line', 1))
            for link in links
            if link_kind(link.get('url', '')) == 'external' and not link['url'].startswith('//')  # no scheme to ask with
        ]

        if not external_links:
            return detections

        # Check all external links concurrently. main_thread_gc keeps cyclic
        # collection on the main thread so a worker thread can't finalize a
        # lingering tree-sitter Node off-thread (see utils.threadsafe).
        with main_thread_gc(), \
                ThreadPoolExecutor(max_workers=min(10, len(external_links))) as executor:
            future_to_link = {
                executor.submit(self._is_broken_link, url): (text, url, line_num)
                for text, url, line_num in external_links
            }
            for future in as_completed(future_to_link):
                text, url, line_num = future_to_link[future]
                try:
                    is_broken, reason, status = future.result()
                except Exception as exc:  # boundary-ok: broad-except -- the network errors a link check can expect are already handled in _is_broken_link, so what reaches here is a bug in the validator; one link must not end the file's other links, and it is recorded as this rule's unavailable outcome (not reported as a broken link it never confirmed)
                    logger.warning("Link validation worker failed for %s: %s", url, exc)
                    self.unavailable(
                        f"link {url} (line {line_num}) could not be validated: "
                        f"{failure_cause(exc)}", file_path)
                    continue

                if is_broken:
                    message = f"{self.message}: {url}"
                    suggestion = self._suggest_fix(url, reason, status)

                    detections.append(self.create_detection(
                        file_path=file_path,
                        line=line_num,
                        message=message,
                        column=1,
                        suggestion=suggestion,
                        context=f"[{text}]({url})",
                    ))

        return detections

    def _try_head_request(self, url: str, request) -> Tuple[bool, str, Optional[int]]:
        """Execute HEAD request and return (is_broken, reason, status_code)."""
        try:
            with urllib.request.urlopen(request, timeout=self.TIMEOUT) as response:
                status = response.getcode()
                if status and 200 <= status < 400:
                    return (False, "", status)
                return (True, "http_error", status)
        except HTTPError as e:
            if e.code == 405:  # Method Not Allowed - fall back to GET
                return self._try_get_request(url)
            return (True, "http_error", e.code)

    def _is_broken_link(self, url: str) -> Tuple[bool, str, Optional[int]]:
        """Check if an external link is broken using HTTP HEAD request.

        Args:
            url: External URL to validate

        Returns:
            Tuple of (is_broken, reason, status_code)
        """
        try:
            # Parse URL to validate format
            parsed = urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                return (True, "invalid_url", None)

            request = urllib.request.Request(url, method='HEAD')
            request.add_header('User-Agent', self.USER_AGENT)
            return self._try_head_request(url, request)

        except socket.timeout:
            return (True, "timeout", None)
        except URLError as e:
            if isinstance(e.reason, socket.timeout):
                return (True, "timeout", None)
            return (True, "connection_error", None)
        except (OSError, ValueError, http.client.HTTPException) as e:
            logger.debug(f"Error checking {url}: {e}")
            return (True, "validation_error", None)

    def _try_get_request(self, url: str) -> Tuple[bool, str, Optional[int]]:
        """Fallback to GET request with range header for servers that don't support HEAD.

        Args:
            url: External URL to validate

        Returns:
            Tuple of (is_broken, reason, status_code)
        """
        try:
            request = urllib.request.Request(url)
            request.add_header('User-Agent', self.USER_AGENT)
            request.add_header('Range', 'bytes=0-0')  # Request just 1 byte

            with urllib.request.urlopen(request, timeout=self.TIMEOUT) as response:
                status = response.getcode()
                if status and 200 <= status < 400:
                    return (False, "", status)
                return (True, "http_error", status)

        except HTTPError as e:
            return (True, "http_error", e.code)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            # URLError, socket/ssl errors (OSError); a malformed URL (ValueError);
            # a malformed HTTP reply (BadStatusLine, IncompleteRead, ...: HTTPException).
            logger.warning("GET link validation failed for %s: %s", url, exc)
            return (True, "validation_error", None)

    def _get_http_error_suggestion(self, status: int) -> str:
        """Get suggestion for HTTP error status code.

        Args:
            status: HTTP status code

        Returns:
            Suggestion string
        """
        status_messages = {
            404: "Page not found (404) - URL may have moved or been deleted",
            403: "Access forbidden (403) - may require authentication",
            401: "Authentication required (401)",
            410: "Page permanently gone (410)",
            500: "Server error (500) - temporary issue or broken server",
            503: "Service unavailable (503) - may be temporary"
        }
        return status_messages.get(status, f"HTTP error {status}")

    def _get_url_variant_suggestions(self, broken_url: str) -> List[str]:
        """Get suggestions for URL variants (https, www).

        Args:
            broken_url: Broken URL

        Returns:
            List of suggestion strings
        """
        suggestions = []
        parsed = urlparse(broken_url)
        broken_url = f'{parsed.scheme}{broken_url[len(parsed.scheme):]}'  # in lower case, as the parser has it

        # Check for http vs https
        if parsed.scheme == 'http':
            https_url = broken_url.replace('http://', 'https://', 1)
            suggestions.append(f"Try HTTPS: {https_url}")

        # Check for missing www
        if parsed.netloc and not parsed.netloc.startswith('www.'):
            www_url = broken_url.replace(f'{parsed.scheme}://', f'{parsed.scheme}://www.', 1)
            suggestions.append(f"Try with www: {www_url}")

        return suggestions

    def _suggest_fix(self, broken_url: str, reason: str, status: Optional[int]) -> str:
        """Generate helpful suggestion for fixing broken link.

        Args:
            broken_url: The broken URL
            reason: Reason why link is broken
            status: HTTP status code (if available)

        Returns:
            Suggestion string
        """
        suggestions = []

        if reason == "http_error" and status:
            suggestions.append(self._get_http_error_suggestion(status))
        elif reason == "timeout":
            suggestions.append(f"Request timed out after {self.TIMEOUT}s - server may be slow or down")
        elif reason == "connection_error":
            suggestions.append("Connection failed - check domain name and network")
        elif reason == "invalid_url":
            suggestions.append("URL format is invalid")
        elif reason == "validation_error":
            suggestions.append("Could not validate URL")

        # Add URL variant suggestions
        suggestions.extend(self._get_url_variant_suggestions(broken_url))

        if suggestions:
            return " | ".join(suggestions)
        return "External link appears broken"
