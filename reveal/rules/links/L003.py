"""L003: Framework routing mismatch detector.

Detects links that use framework-specific routing conventions (FastHTML, Jekyll, Hugo)
but don't resolve correctly to the expected files.
"""

import logging
import re
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path

from urllib.parse import unquote

from ...utils.path_utils import resolve_project_root
from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope

logger = logging.getLogger(__name__)


class L003(BaseRule):
    """Detect framework routing mismatches in Markdown files."""

    code = "L003"
    scope = RuleScope.CROSS_FILE
    message = "Framework routing mismatch"
    category = RulePrefix.L
    severity = Severity.MEDIUM
    file_patterns = ['.md', '.markdown']
    version = "1.0.0"

    def __init__(self):
        super().__init__()
        # Framework configuration (could be loaded from config file)
        self.framework = self._detect_framework()
        self.docs_root = None  # Will be set based on first file processed

    def check(self,
             file_path: str,
             structure: Optional[Dict[str, Any]],
             content: str) -> List[Detection]:
        """
        Check for framework routing mismatches in Markdown files.

        Args:
            file_path: Path to markdown file
            structure: Parsed structure from markdown analyzer
            content: File content (used as fallback)

        Returns:
            List of detections for routing mismatches
        """
        detections: List[Detection] = []

        # Set docs_root based on file path if not already set
        if self.docs_root is None:
            self.docs_root = self._find_docs_root(file_path)

        base_path = Path(file_path).parent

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

        # Check each framework routing link for issues
        for link in links:
            text = link.get('text', '')
            url = link.get('url', '')
            line_num = link.get('line', 1)

            # Only check absolute web paths (framework routing)
            if not url.startswith('/'):
                continue

            # Skip external protocol-relative URLs (//example.com)
            if url.startswith('//'):
                continue

            # Absolute local filesystem citations (e.g. /abs/path/file.py:81) are
            # code-navigation references, not web routes — skip framework validation.
            if self._is_local_file_citation(url):
                continue

            # Check if this framework route has a mismatch
            is_broken, reason, expected_path = self._is_broken_route(base_path, url)

            if is_broken:
                message = f"{self.message}: {url}"
                suggestion = self._suggest_fix(url, reason, expected_path)

                detections.append(self.create_detection(
                    file_path=file_path,
                    line=line_num,
                    message=message,
                    column=1,
                    suggestion=suggestion,
                    context=f"[{text}]({url})",
                ))

        return detections

    def _has_fasthtml_indicators(self, cwd: Path) -> bool:
        """Check if directory has FastHTML framework indicators.

        Args:
            cwd: Current working directory

        Returns:
            True if FastHTML indicators found
        """
        # Check for Python app files
        if not ((cwd / "main.py").exists() or (cwd / "app.py").exists()):
            return False

        # Check for FastHTML imports in Python files
        for py_file in cwd.glob("*.py"):
            try:
                content = py_file.read_text(encoding='utf-8')
                if 'fasthtml' in content.lower():
                    return True
            except (OSError, UnicodeError) as e:
                logger.debug("L003.py: skipped after %s: %s", type(e).__name__, e)
                continue

        return False

    def _has_django_indicators(self, cwd: Path) -> bool:
        """Check if directory has Django framework indicators.

        Args:
            cwd: Current working directory

        Returns:
            True if Django indicators found
        """
        # Django projects always have manage.py
        if not (cwd / "manage.py").exists():
            return False

        # Check for Django imports in manage.py or settings.py
        for candidate in [cwd / "manage.py", cwd / "settings.py"]:
            if not candidate.exists():
                continue
            try:
                if 'django' in candidate.read_text(encoding='utf-8').lower():
                    return True
            except OSError:  # unreadable file — assume not Django
                pass

        return False

    def _has_flask_indicators(self, cwd: Path) -> bool:
        """Check if directory has Flask framework indicators.

        Args:
            cwd: Current working directory

        Returns:
            True if Flask indicators found
        """
        # Check Python files for Flask imports
        for py_file in list(cwd.glob("*.py"))[:10]:  # cap at 10 to stay fast
            try:
                content = py_file.read_text(encoding='utf-8')
                if 'from flask import' in content or 'Flask(__name__)' in content:
                    return True
            except (OSError, UnicodeError) as e:
                logger.debug("L003.py: skipped after %s: %s", type(e).__name__, e)
                continue

        return False

    def _detect_framework(self) -> str:
        """Auto-detect framework type based on project structure.

        Returns:
            Framework name ('fasthtml', 'jekyll', 'hugo', 'django', 'flask', 'static')
        """
        cwd = Path.cwd()

        # Check for FastHTML
        if self._has_fasthtml_indicators(cwd):
            return 'fasthtml'

        # Check for Django (manage.py is authoritative)
        if self._has_django_indicators(cwd):
            return 'django'

        # Check for Flask
        if self._has_flask_indicators(cwd):
            return 'flask'

        # Check for Jekyll
        if (cwd / "_config.yml").exists() or (cwd / "Gemfile").exists():
            return 'jekyll'

        # Check for Hugo
        if (cwd / "config.toml").exists() or (cwd / "hugo.toml").exists():
            return 'hugo'

        # Default to static site (safest for unknown projects)
        return 'static'

    def _find_docs_root(self, file_path: str) -> Path:
        """Find documentation root directory.

        Args:
            file_path: Path to current file

        Returns:
            Path to docs root
        """
        path = Path(file_path).resolve()

        # Look for common docs directory names
        for parent in [path.parent] + list(path.parents):
            if parent.name in ('docs', 'documentation', 'content', '_docs'):
                return parent
            # Check if this directory contains a docs/ subdirectory
            if (parent / 'docs').exists():
                return parent / 'docs'

        # Fallback: use parent directory of the file
        return path.parent

    def _is_local_file_citation(self, url: str) -> bool:
        """Return True when *url* is a local filesystem citation, not a web route.

        Recognises /absolute/path/file.ext, /abs/path/file.ext:line, and
        /abs/path/file.ext:line:col — common in code-review documents that cite
        specific source locations.  The file must exist on disk.
        """
        path_part = url.split('#')[0]
        path_part = re.sub(r':\d+(:\d+)?$', '', path_part)
        return Path(path_part).is_file()

    def _is_broken_route(
        self, base_path: Path, url: str
    ) -> Tuple[bool, str, Optional[str]]:
        """Check if a framework route is broken.

        Args:
            base_path: Directory containing the markdown file
            url: Absolute URL path (e.g., /foundations/GLOSSARY)

        Returns:
            Tuple of (is_broken, reason, expected_path)
        """
        # Split path and anchor
        if '#' in url:
            path_part = url.split('#', 1)[0]
        else:
            path_part = url

        # Remove leading slash
        relative_path = path_part.lstrip('/')

        # GitHub reads `/UPGRADE.md` from the repository root (BACK-3108).
        repository = resolve_project_root(base_path)
        if relative_path and repository is not None and (repository / unquote(relative_path)).is_file():
            return (False, "", None)

        if self.framework == 'fasthtml':
            return self._check_fasthtml_route(relative_path)
        elif self.framework == 'jekyll':
            return self._check_jekyll_route(relative_path)
        elif self.framework == 'hugo':
            return self._check_hugo_route(relative_path)
        elif self.framework in ('django', 'flask'):
            # Dynamic routes cannot be validated without running the server;
            # skip absolute-path checking to avoid false positives.
            return (False, "", None)
        else:
            return self._check_static_route(relative_path)

    def _find_case_insensitive_match(
        self, target_dir: Path, target_name: str
    ) -> Optional[Path]:
        """Find case-insensitive file match in directory.

        Args:
            target_dir: Directory to search
            target_name: Target filename (without extension)

        Returns:
            Matching file path or None
        """
        if not target_dir.exists():
            return None

        for file in target_dir.iterdir():
            if file.suffix not in ('.md', '.markdown'):
                continue
            if file.stem.lower() == target_name.lower():
                return file

        return None

    def _check_fasthtml_route(
        self, path: str
    ) -> Tuple[bool, str, Optional[str]]:
        """Check FastHTML routing conventions.

        FastHTML conventions:
        - /path/FILE → serves from path/FILE.md (case-insensitive)
        - /path/file → serves from path/file.md
        - Missing .md extension is handled automatically

        Args:
            path: Relative path without leading slash

        Returns:
            Tuple of (is_broken, reason, expected_path)
        """
        if not self.docs_root:
            return (False, "", None)

        # Try exact match with .md
        exact = self.docs_root / f"{path}.md"
        if exact.exists():
            return (False, "", str(exact))

        # Try lowercase match (FastHTML is case-insensitive)
        lowercase = self.docs_root / f"{path.lower()}.md"
        if lowercase.exists():
            return (False, "", str(lowercase))

        # Try case-insensitive search in the target directory
        path_obj = Path(path)
        target_dir = self.docs_root / path_obj.parent
        target_name = path_obj.name

        match = self._find_case_insensitive_match(target_dir, target_name)
        if match:
            return (False, "", str(match))

        # Not found
        return (True, "file_not_found", str(exact))

    def _find_jekyll_post(self, path: str) -> Optional[Path]:
        """Find matching post in Jekyll _posts directory.

        Args:
            path: Path to match against post titles

        Returns:
            Matching post file or None
        """
        if not self.docs_root:
            return None

        posts_dir = self.docs_root / '_posts'
        if not posts_dir.exists():
            return None

        # Jekyll posts follow YYYY-MM-DD-title.md format
        for post in posts_dir.glob('*.md'):
            # Extract title from filename (remove date prefix)
            parts = post.stem.split('-', 3)
            if len(parts) >= 4:
                title = parts[3]
                if title.lower() in path.lower():
                    return Path(post)

        return None

    def _check_jekyll_route(
        self, path: str
    ) -> Tuple[bool, str, Optional[str]]:
        """Check Jekyll routing conventions.

        Jekyll conventions:
        - /path/file.html → serves from path/file.md
        - Permalinks in frontmatter override

        Args:
            path: Relative path without leading slash

        Returns:
            Tuple of (is_broken, reason, expected_path)
        """
        if not self.docs_root:
            return (False, "", None)

        # Remove .html extension if present
        if path.endswith('.html'):
            path = path[:-5]

        # Try with .md extension
        md_path = self.docs_root / f"{path}.md"
        if md_path.exists():
            return (False, "", str(md_path))

        # Try in _posts directory
        post = self._find_jekyll_post(path)
        if post:
            return (False, "", str(post))

        return (True, "file_not_found", str(md_path))

    def _check_hugo_route(self, path: str) -> Tuple[bool, str, Optional[str]]:
        """Check Hugo routing conventions.

        Hugo conventions:
        - /path/file/ → serves from content/path/file/index.md
        - /path/file → serves from content/path/file.md

        Args:
            path: Relative path without leading slash

        Returns:
            Tuple of (is_broken, reason, expected_path)
        """
        if not self.docs_root:
            return (False, "", None)

        # Hugo uses content/ directory
        content_dir = self.docs_root.parent / 'content'
        if not content_dir.exists():
            content_dir = self.docs_root

        # Try as file
        file_path = content_dir / f"{path}.md"
        if file_path.exists():
            return (False, "", str(file_path))

        # Try as directory with index
        index_path = content_dir / path / "index.md"
        if index_path.exists():
            return (False, "", str(index_path))

        # Try _index.md (section page)
        section_path = content_dir / path / "_index.md"
        if section_path.exists():
            return (False, "", str(section_path))

        expected = str(file_path)
        return (True, "file_not_found", expected)

    def _check_static_route(self, path: str) -> Tuple[bool, str, Optional[str]]:
        """Check static site routing (simple file mapping).

        Args:
            path: Relative path without leading slash

        Returns:
            Tuple of (is_broken, reason, expected_path)
        """
        if not self.docs_root:
            return (False, "", None)

        # Try with .md extension
        md_path = self.docs_root / f"{path}.md"
        if md_path.exists():
            return (False, "", str(md_path))

        # Try as index file
        index_path = self.docs_root / path / "index.md"
        if index_path.exists():
            return (False, "", str(index_path))

        expected = str(md_path)
        return (True, "file_not_found", expected)

    def _find_similar_files(self, expected_path: str) -> List[str]:
        """Find files with similar names to expected path.

        Args:
            expected_path: Expected file path

        Returns:
            List of similar filenames (up to 3)
        """
        if not expected_path or not self.docs_root:
            return []

        expected = Path(expected_path)
        target_dir = expected.parent

        if not target_dir.exists():
            return []

        # Find files with similar names
        similar = []
        target_stem = expected.stem.lower()

        for file in target_dir.glob('*.md'):
            if file.stem.lower().startswith(target_stem[:3]):
                similar.append(file.name)

        return similar[:3]  # Return max 3

    def _get_framework_suggestion(self) -> str:
        """Get framework-specific routing suggestion.

        Returns:
            Framework-specific suggestion string
        """
        if self.framework == 'fasthtml':
            return "FastHTML routes are case-insensitive - check file exists"
        elif self.framework == 'jekyll':
            return "Check _posts/ directory or frontmatter permalinks"
        elif self.framework == 'hugo':
            return "Check content/ directory or index.md files"
        elif self.framework == 'django':
            return "Django URL routes are dynamic - verify in urls.py"
        elif self.framework == 'flask':
            return "Flask URL routes are dynamic - verify route in app definitions"
        return ""

    def _suggest_fix(
        self, url: str, reason: str, expected_path: Optional[str]
    ) -> str:
        """Generate helpful suggestion for fixing routing mismatch.

        Args:
            url: The broken URL
            reason: Reason why route is broken
            expected_path: Expected file path

        Returns:
            Suggestion string
        """
        if reason != "file_not_found":
            return "Framework route does not resolve to expected file"

        suggestions = [f"Expected file not found: {expected_path}"]

        # Add similar files if found
        if expected_path:
            similar = self._find_similar_files(expected_path)
            if similar:
                suggestions.append(f"Similar files: {', '.join(similar)}")

        # Add framework-specific suggestion
        framework_suggestion = self._get_framework_suggestion()
        if framework_suggestion:
            suggestions.append(framework_suggestion)

        return " | ".join(suggestions)
