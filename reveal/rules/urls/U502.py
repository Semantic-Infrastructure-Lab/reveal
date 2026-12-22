"""U502: URL consistency detector.

Detects URLs in code/docs that don't match the canonical URLs in pyproject.toml.
Catches issues like personal repo URLs that should be organization URLs.
"""

import re
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Set
import tomllib

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ..base_mixins import toml_table
from ...registry import extensions_for_languages
from ...utils.request_cache import register_request_cache
from reveal.utils.lines import split_lines
from ...utils.path_utils import failure_of

logger = logging.getLogger(__name__)

# Module-level caches: keyed by directory (for pyproject lookup) and by pyproject path
_pyproject_dir_cache: Dict[Path, Optional[Path]] = {}
_canonical_url_cache: Dict[Path, Set[str]] = {}


def _reset_request_caches() -> None:
    _pyproject_dir_cache.clear()
    _canonical_url_cache.clear()


# Reset at every host request: a pyproject.toml added or edited between requests changes
# both lookups (BACK-1572).
register_request_cache(__name__, _reset_request_caches)


class U502(BaseRule):
    """Detect URLs inconsistent with pyproject.toml canonical URLs."""

    code = "U502"
    scope = RuleScope.CROSS_FILE
    message = "URL doesn't match canonical project URL"
    category = RulePrefix.U
    severity = Severity.MEDIUM
    # Markdown and shell come from the registry, so .markdown/.bash are scanned too (BACK-1255).
    file_patterns = ['.py', '.rst', '.txt', '.yaml', '.yml', '.toml',
                     *sorted(extensions_for_languages('markdown', 'bash'))]
    version = "1.0.0"

    # Pattern to find GitHub URLs
    GITHUB_URL_PATTERN = re.compile(
        r'https?://(?:www\.)?github\.com/([a-zA-Z0-9_-]+)/([a-zA-Z0-9_.-]+)',
        re.IGNORECASE
    )

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """
        Check for URLs that don't match pyproject.toml canonical URLs.

        Args:
            file_path: Path to file
            structure: Parsed structure (not used)
            content: File content

        Returns:
            List of detections
        """
        detections: List[Detection] = []
        path = Path(file_path)

        # Skip pyproject.toml itself (it's the source of truth)
        if path.name == 'pyproject.toml':
            return detections

        # Find pyproject.toml
        pyproject_path = self._find_pyproject(path)
        if not pyproject_path:
            return detections

        # Get canonical URLs from pyproject.toml
        canonical_urls = self._get_canonical_urls(pyproject_path)
        if not canonical_urls:
            return detections

        # Extract owner/repo from canonical URLs
        canonical_repos = self._extract_repos(canonical_urls)
        if not canonical_repos:
            return detections

        # Check file content for inconsistent URLs
        lines = split_lines(content)
        for i, line in enumerate(lines, start=1):
            for match in self.GITHUB_URL_PATTERN.finditer(line):
                found_url = match.group(0)
                found_owner = match.group(1)
                found_repo = match.group(2)

                # Normalize repo name (remove .git suffix). Note: this must be a
                # literal suffix strip, not str.rstrip('.git') — rstrip() treats
                # its argument as a set of characters to strip, not a suffix, so
                # e.g. 'cli.git'.rstrip('.git') mangles to 'cl' and
                # 'tig.git'.rstrip('.git') mangles to '' (BACK-432 tranche 7).
                if found_repo.endswith('.git'):
                    found_repo = found_repo[:-len('.git')]

                # Only a URL naming this project's repository can be a stale spelling of it: a link
                # to someone else's project is not (BACK-3108).
                if found_repo.lower() not in {c.split('/', 1)[1].lower() for c in canonical_repos}:
                    continue

                # Check if this matches any canonical repo
                found_key = f"{found_owner}/{found_repo}".lower()
                is_consistent = any(
                    found_key == canonical.lower()
                    for canonical in canonical_repos
                )

                if not is_consistent:
                    # Find the canonical URL to suggest
                    canonical_suggestion = self._get_canonical_suggestion(
                        canonical_repos, found_repo
                    )

                    detections.append(self.create_detection(
                        file_path=file_path,
                        line=i,
                        column=match.start() + 1,
                        message=f"URL '{found_url}' doesn't match canonical project URL",
                        suggestion=(
                            f"Update to canonical URL: https://github.com/{canonical_suggestion}"
                            if canonical_suggestion else
                            "Check if this URL should match pyproject.toml URLs"
                        ),
                        context=line.strip()[:100]
                    ))

        return detections

    def _find_pyproject(self, path: Path) -> Optional[Path]:
        """Find pyproject.toml by walking up the directory tree.

        Results are cached by directory so 355 files sharing one pyproject.toml
        only walk the tree once.
        """
        directory = path.parent if path.is_file() else path
        if directory in _pyproject_dir_cache:
            return _pyproject_dir_cache[directory]

        current = directory
        result = None
        for _ in range(10):  # Max 10 levels up
            pyproject = current / 'pyproject.toml'
            if pyproject.exists():
                result = pyproject
                break
            if current.parent == current:
                break
            current = current.parent

        _pyproject_dir_cache[directory] = result
        return result

    def _get_canonical_urls(self, pyproject_path: Path) -> Set[str]:
        """Extract canonical URLs from pyproject.toml.

        Cached by pyproject path — one TOML parse per unique pyproject.toml.
        """
        if pyproject_path in _canonical_url_cache:
            return _canonical_url_cache[pyproject_path]

        urls: Set[str] = set()

        try:
            data = tomllib.loads(pyproject_path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            # unreadable file, bad encoding (UnicodeDecodeError), invalid TOML (TOMLDecodeError).
            # Not cached: the failure is recorded for every file checked while it lasts,
            # and a fixed pyproject.toml is picked up on the next one.
            logger.warning(f"Error reading {pyproject_path}: {e}")
            self.unavailable(
                f"pyproject.toml could not be read, URLs not compared: "
                f"{failure_of(e).cause}", str(pyproject_path))
            return urls

        # Check [project.urls] section and [tool.poetry.urls] (Poetry projects)
        for urls_table in (toml_table(data, 'project', 'urls'), toml_table(data, 'tool', 'poetry', 'urls')):
            for key, url in urls_table.items():
                if isinstance(url, str) and 'github.com' in url.lower():
                    urls.add(url)

        # Check homepage, repository fields
        for field in ['homepage', 'repository', 'documentation']:
            url = toml_table(data, 'project').get(field, '')
            if isinstance(url, str) and 'github.com' in url.lower():
                urls.add(url)

        _canonical_url_cache[pyproject_path] = urls
        return urls

    def _extract_repos(self, urls: Set[str]) -> Set[str]:
        """Extract owner/repo pairs from URLs."""
        repos = set()

        for url in urls:
            match = self.GITHUB_URL_PATTERN.search(url)
            if match:
                owner = match.group(1)
                repo = match.group(2)
                if repo.endswith('.git'):
                    repo = repo[:-len('.git')]
                repos.add(f"{owner}/{repo}")

        return repos

    def _get_canonical_suggestion(self, canonical_repos: Set[str],
                                   found_repo: str) -> Optional[str]:
        """Get the canonical owner/repo that matches the found repo name."""
        found_repo_lower = found_repo.lower()

        for canonical in canonical_repos:
            _, repo = canonical.split('/', 1)
            if repo.lower() == found_repo_lower:
                return canonical

        # Return first canonical if no match found
        return next(iter(canonical_repos), None)
