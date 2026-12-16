"""V007: Version consistency across project files.

Validates that the version number is consistent across all key files.
Critical for releases - prevents version mismatches that confuse users.

Example violation:
    - pyproject.toml: 0.22.0
    - CHANGELOG.md: [0.21.0] (outdated)
    - Result: Version mismatch detected

Checks:
    - pyproject.toml (source of truth)
    - CHANGELOG.md (must have section for current version)
    - reveal/docs/AGENT_HELP.md (version reference)
    - ROADMAP.md (current version reference)
    - README.md (version badge, if present)
"""

import re
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from .utils import RELEASE_VERSION, find_reveal_root, is_dev_checkout


class V007(BaseRule):
    """Validate version consistency across project files."""

    code = "V007"
    scope = RuleScope.CROSS_FILE
    message = "Version mismatch across project files"
    category = RulePrefix.V
    severity = Severity.HIGH  # Blocker for releases
    file_patterns = []  # No file-extension form; reveal:// self-check only
    uri_patterns = ['^reveal://.*']
    internal = True  # reveal-internal self-check, never applies to external user code

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check for version consistency."""
        if not file_path.startswith('reveal://'):
            return []

        detections: List[Detection] = []

        # Find reveal root
        reveal_root = find_reveal_root()
        if not reveal_root:
            return self.unavailable("reveal source root unavailable")

        # Version checks only make sense for dev checkouts
        # (installed packages don't have pyproject.toml, CHANGELOG.md, etc.)
        if not is_dev_checkout(reveal_root):
            return self.not_applicable("requires a development checkout")

        project_root = reveal_root.parent

        # Get canonical version (source of truth)
        canonical_version = self._get_canonical_version(project_root, detections)
        if not canonical_version:
            return detections

        # Check all project files against canonical version
        self._check_project_files(
            project_root, reveal_root, canonical_version, detections
        )

        return detections

    def _get_canonical_version(
        self, project_root: Path, detections: List[Detection]
    ) -> Optional[str]:
        """Extract canonical version from pyproject.toml."""
        pyproject_file = project_root / 'pyproject.toml'
        if not pyproject_file.exists():
            detections.append(self.create_detection(
                file_path="pyproject.toml",
                line=1,
                message="pyproject.toml not found (source of truth for version)",
                suggestion="Create pyproject.toml with version field"
            ))
            return None

        canonical_version = self._extract_version_from_pyproject(pyproject_file)
        if not canonical_version:
            detections.append(self.create_detection(
                file_path="pyproject.toml",
                line=1,
                message="Could not extract version from pyproject.toml",
                suggestion="Add version = \"X.Y.Z\" to [project] section"
            ))
            return None

        return canonical_version

    def _check_project_files(
        self,
        project_root: Path,
        reveal_root: Path,
        canonical: str,
        detections: List[Detection]
    ) -> None:
        """Check all project files for version consistency."""
        self._check_changelog_version(project_root, canonical, detections)
        self._check_readme_version(project_root, canonical, detections)
        self._check_agent_help_versions(reveal_root, canonical, detections)

    def _check_changelog_version(
        self, project_root: Path, canonical: str, detections: List[Detection]
    ) -> None:
        """Check CHANGELOG.md has section for current version."""
        changelog_file = project_root / 'CHANGELOG.md'
        if not changelog_file.exists():
            return

        changelog_version = self._check_changelog(changelog_file, canonical)
        if not changelog_version:
            detections.append(self.create_detection(
                file_path="CHANGELOG.md",
                line=1,
                message=f"CHANGELOG.md missing section for v{canonical}",
                suggestion=f"Add section: ## [{canonical}] - YYYY-MM-DD",
                context=f"Expected version: {canonical}"
            ))

    def _check_readme_version(
        self, project_root: Path, canonical: str, detections: List[Detection]
    ) -> None:
        """Check README.md version badge (if present)."""
        readme_file = project_root / 'README.md'
        if not readme_file.exists():
            return

        readme_version = self._extract_readme_version(readme_file)
        if readme_version and readme_version != canonical:
            detections.append(self.create_detection(
                file_path="README.md",
                line=1,
                message=f"README.md version badge mismatch: "
                       f"{readme_version} != {canonical}",
                suggestion=f"Update version badge to {canonical}",
                context=f"Found: {readme_version}, Expected: {canonical}"
            ))

    def _check_agent_help_versions(
        self, reveal_root: Path, canonical: str, detections: List[Detection]
    ) -> None:
        """Check AGENT_HELP.md version reference.

        Note: AGENT_HELP_FULL.md was consolidated into AGENT_HELP.md at
        commit 9292da3 and no longer exists.
        """
        self._validate_agent_help_file(
            reveal_root, 'AGENT_HELP.md', canonical, detections
        )

    def _validate_agent_help_file(
        self,
        reveal_root: Path,
        filename: str,
        canonical: str,
        detections: List[Detection]
    ) -> None:
        """Validate a single AGENT_HELP*.md file version."""
        # AGENT_HELP files are in reveal/docs/
        file_path = reveal_root / 'docs' / filename
        if not file_path.exists():
            return

        found_version = self._extract_version_from_markdown(file_path)
        if found_version and found_version != canonical:
            detections.append(self.create_detection(
                file_path=f"reveal/docs/{filename}",
                line=1,
                message=f"{filename} version mismatch: "
                       f"{found_version} != {canonical}",
                suggestion=f"Update version reference to {canonical}",
                context=f"Found: {found_version}, Expected: {canonical}"
            ))

    def _extract_version_from_pyproject(self, pyproject_file: Path) -> Optional[str]:
        """Extract version from pyproject.toml."""
        try:
            content = pyproject_file.read_text(encoding='utf-8')
            # Match: version = "X.Y.Z" or a pre-release, version = "X.Y.ZrcN"
            pattern = rf'^version\s*=\s*["\']({RELEASE_VERSION})["\']'
            match = re.search(pattern, content, re.MULTILINE)
            if match:
                return match.group(1)
        except OSError:
            pass
        return None

    def _check_changelog(self, changelog_file: Path, version: str) -> bool:
        """Check if CHANGELOG.md has a section for the given version."""
        try:
            content = changelog_file.read_text(encoding='utf-8')
            # Match: ## [X.Y.Z] - YYYY-MM-DD or ## [X.Y.Z] (unreleased)
            pattern = rf'##\s*\[{re.escape(version)}\]'
            return bool(re.search(pattern, content, re.IGNORECASE))
        except OSError:
            pass
        return False

    def _extract_version_from_markdown(self, md_file: Path) -> Optional[str]:
        """Extract version from markdown file (AGENT_HELP*.md).

        Only matches **Version:** pattern (bold) to avoid matching
        version numbers in code examples.
        """
        try:
            content = md_file.read_text(encoding='utf-8')
            # Match only: **Version:** X.Y.Z (bold format, not plain text)
            match = re.search(rf'\*\*Version:\*\*\s*({RELEASE_VERSION})\b', content)
            if match:
                return match.group(1)
        except OSError:
            pass
        return None

    def _extract_readme_version(self, readme_file: Path) -> Optional[str]:
        """Extract version from README.md badges (optional check).

        Only returns a version if a badge pattern is found.
        Common patterns:
        - ![Version](https://img.shields.io/badge/version-vX.Y.Z-blue)
        - [![Version](https://img.shields.io/pypi/v/reveal-cli.svg)]
        """
        try:
            content = readme_file.read_text(encoding='utf-8')
            # Match shield.io badge with version
            match = re.search(rf'badge/version-v?({RELEASE_VERSION})', content)
            if match:
                return match.group(1)
            # Match PyPI version badge
            match = re.search(rf'pypi/v/reveal-cli.*?({RELEASE_VERSION})', content)
            if match:
                return match.group(1)
        except OSError:
            pass
        return None
