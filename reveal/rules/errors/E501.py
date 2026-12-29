"""E501: Line too long detector.

Detects lines that exceed the maximum line length (PEP 8 style).
Universal rule that works on any text file.
"""

import logging
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, RuleSetting, Severity, RuleScope
from reveal.utils.lines import split_lines

logger = logging.getLogger(__name__)


class E501(BaseRule):
    """Detect lines that exceed maximum length."""

    code = "E501"
    scope = RuleScope.FILE
    message = "Line too long"
    category = RulePrefix.E
    severity = Severity.LOW
    file_patterns = ['*']  # Universal: works on any file
    # Skip data/doc files by default — a long line in a YAML description or a
    # Markdown paragraph isn't a readability smell the way a long code line is.
    # Still fires on 'code' and 'config' (TOML/INI/HCL) files.
    # Override per-project: .reveal.yaml -> rules.E501.skip_categories: []
    skip_categories = {'data', 'doc'}
    version = "1.0.1"

    # Default maximum line length (100 is pragmatic for modern development)
    # PEP 8 = 79, Black = 88, but many codebases use 100-120
    # Can be overridden in .reveal.yaml:
    #   rules:
    #     E501:
    #       max_length: 120
    #       ignore_urls: true
    DEFAULT_MAX_LENGTH = 100
    settings = {'max_length': RuleSetting('integer', DEFAULT_MAX_LENGTH, minimum=0),
                'ignore_urls': RuleSetting('switch', True)}

    # Default patterns to ignore (URLs, etc.)
    DEFAULT_IGNORE_PATTERNS = [
        'http://',
        'https://',
        'ftp://',
        '# noqa',  # Flake8 ignore comment
        '# type:',  # Type comments
    ]

    def check(self,
             file_path: str,
             structure: Optional[Dict[str, Any]],
             content: str) -> List[Detection]:
        """
        Check for lines exceeding maximum length.

        Args:
            file_path: Path to file
            structure: Parsed structure (not used)
            content: File content

        Returns:
            List of detections
        """
        detections: List[Detection] = []
        lines = split_lines(content)

        # Get configuration
        max_length = self.get_threshold('max_length')
        ignore_urls = self.get_threshold('ignore_urls')
        ignore_patterns = self.DEFAULT_IGNORE_PATTERNS if ignore_urls else []

        for i, line in enumerate(lines, start=1):
            # Skip if line contains ignore patterns
            if any(pattern in line for pattern in ignore_patterns):
                continue

            # Check length (excluding trailing whitespace)
            line_length = len(line.rstrip())

            if line_length > max_length:
                excess = line_length - max_length

                detections.append(self.create_detection(
                    file_path=file_path,
                    line=i,
                    message=f"{self.message} ({line_length} > {max_length} characters, {excess} over)",
                    column=max_length + 1,
                    suggestion="Break line into multiple lines or refactor",
                    context=line[:80] + '...' if len(line) > 80 else line,
                ))

        return detections
