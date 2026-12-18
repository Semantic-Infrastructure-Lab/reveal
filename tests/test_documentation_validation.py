"""Tests for documentation quality and validation.

These tests ensure Reveal's documentation maintains high quality by:
1. Validating all internal links work
2. Checking for required documentation structure
3. Ensuring cross-reference density
"""

import re

import pytest
from pathlib import Path
from reveal.rules.links.L001 import L001
from reveal.registry import get_analyzer

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


class TestDocumentationLinks:
    """Test that documentation links are valid."""

    @pytest.fixture
    def docs_dir(self):
        """Get the docs directory path."""
        repo_root = Path(__file__).parent.parent
        return repo_root / "reveal" / "docs"

    def test_all_docs_have_valid_internal_links(self, docs_dir):
        """Test that all documentation files have valid internal links."""
        if not docs_dir.exists():
            pytest.skip(f"Docs directory not found: {docs_dir}")

        rule = L001()
        broken_links = []

        # Check all markdown files
        for doc_file in docs_dir.glob("*.md"):
            # Get file content and structure
            try:
                content = doc_file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                # Skip files with encoding issues
                continue

            # Get structure from analyzer
            analyzer_class = get_analyzer(str(doc_file))
            if analyzer_class:
                analyzer = analyzer_class(str(doc_file))
                structure = analyzer.get_structure()
            else:
                structure = None

            # Run L001 rule
            detections = rule.check(str(doc_file), structure, content)

            for detection in detections:
                broken_links.append({
                    'file': doc_file.name,
                    'line': detection.line,
                    'message': detection.message,
                    'context': detection.context or detection.suggestion or ''
                })

        # Report all broken links
        if broken_links:
            error_msg = "\n\nBroken links found in documentation:\n"
            for link in broken_links:
                error_msg += f"\n  {link['file']}:{link['line']}"
                error_msg += f"\n    → {link['message']}"
                if link['context']:
                    error_msg += f"\n    Link: {link['context']}\n"

            error_msg += f"\nTotal broken links: {len(broken_links)}"
            error_msg += "\n\nTo fix: Update links or remove broken references."

            pytest.fail(error_msg)

    def test_no_broken_links_in_agent_help(self, docs_dir):
        """Specifically test AGENT_HELP.md has no broken links."""
        agent_help = docs_dir / "AGENT_HELP.md"

        if not agent_help.exists():
            pytest.skip(f"AGENT_HELP.md not found: {agent_help}")

        rule = L001()
        try:
            content = agent_help.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            pytest.skip("AGENT_HELP.md has encoding issues")

        analyzer_class = get_analyzer(str(agent_help))
        if analyzer_class:
            analyzer = analyzer_class(str(agent_help))
            structure = analyzer.get_structure()
        else:
            structure = None

        detections = rule.check(str(agent_help), structure, content)

        if detections:
            errors = "\n".join([
                f"  Line {d.line}: {d.message} - {d.context or d.suggestion or ''}"
                for d in detections
            ])
            pytest.fail(
                f"AGENT_HELP.md has broken links:\n{errors}\n\n"
                "This is the primary documentation for AI agents and must be perfect."
            )


class TestDocumentationStructure:
    """Test that documentation has proper structure."""

    @pytest.fixture
    def docs_dir(self):
        """Get the docs directory path."""
        repo_root = Path(__file__).parent.parent
        return repo_root / "reveal" / "docs"

    def test_docs_readme_exists(self, docs_dir):
        """Test that docs/README.md exists as an index."""
        readme = docs_dir / "README.md"

        assert readme.exists(), (
            "Documentation index missing: reveal/docs/README.md\n\n"
            "Create a README.md that provides:\n"
            "  - Navigation by role (AI agents, users, developers)\n"
            "  - Description of each guide\n"
            "  - Recommended reading order\n"
            "  - Quick reference links\n\n"
            "See: DOCS_QUALITY_REPORT.md for recommendations"
        )

    def test_docs_have_minimal_cross_references(self, docs_dir):
        """Test that docs have reasonable cross-reference density."""
        if not docs_dir.exists():
            pytest.skip(f"Docs directory not found: {docs_dir}")

        import re

        total_docs = 0
        total_cross_refs = 0
        docs_with_no_refs = []

        for doc_file in docs_dir.glob("*.md"):
            if doc_file.name == "README.md":
                continue  # Index is expected to have many refs

            total_docs += 1
            content = doc_file.read_text(encoding='utf-8')

            # Find internal .md links
            internal_links = re.findall(r'\[([^\]]+)\]\(([^)]+\.md)\)', content)
            cross_refs = len(internal_links)
            total_cross_refs += cross_refs

            if cross_refs == 0:
                docs_with_no_refs.append(doc_file.name)

        if total_docs == 0:
            pytest.skip("No documentation files found")

        avg_cross_refs = total_cross_refs / total_docs

        # Warn if average is too low (target: 2+ refs per doc)
        if avg_cross_refs < 1.0:
            warning = (
                f"\nDocumentation cross-reference density is very low:\n"
                f"  Average: {avg_cross_refs:.2f} refs per doc (target: 2+)\n"
                f"  Total refs: {total_cross_refs} across {total_docs} docs\n"
                f"  Docs with no refs: {len(docs_with_no_refs)}\n\n"
                f"Consider adding 'See Also' sections to:\n"
            )
            for doc in docs_with_no_refs[:5]:  # Show first 5
                warning += f"    - {doc}\n"

            pytest.fail(warning)


class TestDocumentationConsistency:
    """Test that documentation follows consistent patterns."""

    @pytest.fixture
    def docs_dir(self):
        """Get the docs directory path."""
        repo_root = Path(__file__).parent.parent
        return repo_root / "reveal" / "docs"

    # Files that intentionally break the *_GUIDE.md/*_HELP.md/*_PATTERNS.md
    # naming convention (top-level entry points, not category guides).
    NAMING_CONVENTION_EXCEPTIONS = {"QUICK_START.md", "WHY_REVEAL.md"}

    def test_guide_files_have_guide_suffix(self, docs_dir):
        """Test that guide files follow naming convention."""
        if not docs_dir.exists():
            pytest.skip(f"Docs directory not found: {docs_dir}")

        inconsistent_names = []

        for doc_file in docs_dir.glob("*.md"):
            name = doc_file.name

            # Skip special files
            if name in ["README.md", "CHANGELOG.md"] or name in self.NAMING_CONVENTION_EXCEPTIONS:
                continue

            # Check if it looks like a guide but doesn't have GUIDE or HELP suffix
            if "_" in name:  # Has category separator
                if not (name.endswith("_GUIDE.md") or
                        name.endswith("_HELP.md") or
                        name.endswith("_PATTERNS.md")):
                    inconsistent_names.append(name)

        if inconsistent_names:
            pytest.fail(
                f"Files with inconsistent naming (expected *_GUIDE.md, *_HELP.md, "
                f"or *_PATTERNS.md):\n  {', '.join(inconsistent_names)}\n\n"
                f"Rename to follow the convention, or add to NAMING_CONVENTION_EXCEPTIONS "
                f"if it's deliberately a top-level entry point."
            )

    def test_adapter_consistency_flag_taxonomy_matches_parser(self, docs_dir):
        """ADAPTER_CONSISTENCY.md's flag taxonomy must match cli/parser.py's
        actual argument groups — the doc drifted from the code once (BACK-1200:
        claimed --max-items/--max-snippet-chars were universal when the check
        subcommand rejects them, and omitted --exclude entirely). Regenerating
        the group membership from create_argument_parser() at test time, rather
        than hardcoding a snapshot here, means this guard can't itself go stale.
        """
        from reveal.cli.parser import create_argument_parser

        doc_path = docs_dir / "development" / "ADAPTER_CONSISTENCY.md"
        if not doc_path.exists():
            pytest.skip("ADAPTER_CONSISTENCY.md not found")
        doc_text = doc_path.read_text(encoding="utf-8")

        parser = create_argument_parser(version="0.0.0-test", full_help=True)
        flag_to_group: dict[str, str] = {}
        for group in parser._action_groups:
            for action in group._group_actions:
                for option in action.option_strings:
                    flag_to_group[option] = group.title or ""

        universal_adapter_title = ("Adapter options  [shared by name; each adapter reads the ones it "
                                   "supports, and names one it ignores]")
        quality_checks_title = "Quality checks  [--check universal; rules/config are file-specific]"
        global_titles = {
            "Output  [global — formats vary by target]",
            "Discovery  [global — introspection, agent helpers]",
            "Navigation  [global — browse, filter, sort]",
            "Display  [global — tree depth, filtering, layout]",
        }

        # --max-items/--max-snippet-chars belong to the URI-adapter-only group,
        # not the file-target --check group — the doc must not re-claim them as
        # universal-across-everything (the exact BACK-1200 regression).
        for flag in ("--max-items", "--max-snippet-chars"):
            assert flag_to_group.get(flag) == universal_adapter_title, (
                f"{flag} moved out of '{universal_adapter_title}' in cli/parser.py "
                f"(now in {flag_to_group.get(flag)!r}) — update ADAPTER_CONSISTENCY.md's "
                f"Flag Taxonomy to match."
            )
            assert flag not in doc_text.split("Quality checks")[0] or quality_checks_title not in doc_text, (
                f"ADAPTER_CONSISTENCY.md must not present {flag} as part of the "
                f"universal --check surface — it errors on `reveal check <path> {flag} ...`"
            )

        # --exclude is a real global flag (Display group) — BACK-1200 found it
        # missing from the taxonomy entirely.
        assert flag_to_group.get("--exclude") in global_titles
        assert "--exclude" in doc_text.split("## Tier 3")[0], (
            "ADAPTER_CONSISTENCY.md's Flag Taxonomy (Tier 2) must document "
            "--exclude — it's a global flag, not adapter-specific."
        )

        # The doc must not re-legitimize silent-ignore as a design goal (the
        # BACK-1200 root-cause finding) — it may only describe it as a current,
        # tracked gap.
        assert "anti-pattern" in doc_text or "not a design goal" in doc_text, (
            "ADAPTER_CONSISTENCY.md's Flag Taxonomy note must frame "
            "silently-ignored adapter-specific flags as a bug to fix, not "
            "normal documented behavior (BACK-1200)."
        )

    def test_result_cap_flags_are_listed_in_default_help(self):
        """--limit sat in the Quality checks group, which `reveal --help` collapses
        to a digest, so the cap flag the URI adapters share never appeared in
        --help (BACK-1613). The cap and slice flags must print in full there."""
        from reveal.cli.parser import create_argument_parser

        help_text = create_argument_parser(version="0.0.0-test").format_help()
        for flag in ("--limit N", "--all", "--head N", "--tail N", "--range START-END"):
            assert re.search(rf"^  {re.escape(flag)}\b", help_text, re.MULTILINE), (
                f"{flag} has no row of its own in `reveal --help`"
            )


class TestDocumentationCompleteness:
    """Test that documentation covers all major features."""

    @pytest.fixture
    def docs_dir(self):
        """Get the docs directory path."""
        repo_root = Path(__file__).parent.parent
        return repo_root / "reveal" / "docs"

    def test_agent_help_is_current_version(self, docs_dir):
        """Test that AGENT_HELP.md reflects current version."""
        agent_help = docs_dir / "AGENT_HELP.md"

        if not agent_help.exists():
            pytest.skip("AGENT_HELP.md not found")

        # Get current version from pyproject.toml
        repo_root = Path(__file__).parent.parent
        pyproject = repo_root / "pyproject.toml"

        if not pyproject.exists():
            pytest.skip("pyproject.toml not found")

        pyproject_content = pyproject.read_text(encoding='utf-8')
        import re
        version_match = re.search(r'version\s*=\s*"([^"]+)"', pyproject_content)

        if not version_match:
            pytest.skip("Could not find version in pyproject.toml")

        current_version = version_match.group(1)
        agent_help_content = agent_help.read_text(encoding='utf-8')

        # Check if version is mentioned in agent help
        if current_version not in agent_help_content:
            pytest.fail(
                f"AGENT_HELP.md does not reference current version {current_version}\n\n"
                f"Update the version number in AGENT_HELP.md to match pyproject.toml"
            )

    def test_major_adapters_have_documentation(self, docs_dir):
        """Test that major adapters have guide files."""
        if not docs_dir.exists():
            pytest.skip(f"Docs directory not found: {docs_dir}")

        # Major adapters that should have guides (paths relative to docs_dir)
        expected_guides = {
            'markdown': ['adapters/MARKDOWN_GUIDE.md'],
            'html': ['adapters/HTML_GUIDE.md'],
            'reveal': ['adapters/REVEAL_ADAPTER_GUIDE.md'],
        }

        missing_guides = []

        for adapter, guide_files in expected_guides.items():
            for guide_file in guide_files:
                if not (docs_dir / guide_file).exists():
                    missing_guides.append(f"{adapter} → {guide_file}")

        if missing_guides:
            pytest.fail(
                f"Missing documentation for major adapters:\n" +
                "\n".join(f"  - {mg}" for mg in missing_guides)
            )


class TestExampleShellSafety:
    """Help examples must survive being pasted into a shell.

    An unquoted `reveal ast://src?complexity>10` redirects output into a file
    named `10` and drops the filter; `reveal git://f?type=blame&element=x`
    backgrounds the command at `&` and runs `element=x` separately. A 0.129.0
    help audit found ~600 such lines across the guides, including the
    help://quick router's own example.
    """

    _TOKEN = re.compile(r"(?<![\w'\"])reveal\s+([a-z][a-z0-9+]*://[^\s`'\"]*)")
    _UNSAFE = re.compile(r"[?&<>|*\[]")

    def test_markdown_examples_quote_uris_with_shell_metacharacters(self):
        repo_root = Path(__file__).parent.parent
        docs = sorted((repo_root / "reveal" / "docs").rglob("*.md")) + [repo_root / "README.md"]
        offenders = []
        for doc in docs:
            for lineno, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
                if "❌" in line:  # deliberate "this breaks in a shell" counter-examples
                    continue
                for m in self._TOKEN.finditer(line):
                    uri = m.group(1).rstrip(").,;:")
                    if self._UNSAFE.search(uri):
                        offenders.append(f"{doc.relative_to(repo_root)}:{lineno}: reveal {uri}")
        assert not offenders, (
            "Quote URIs containing ? & < > | * [ in help examples "
            "(reveal 'scheme://...'; use double quotes if it holds a $VAR):\n  "
            + "\n  ".join(offenders[:40])
        )

    def test_shell_command_quotes_bare_uris(self):
        from reveal.utils.formatting import shell_command
        assert shell_command("ast://src?complexity>10") == "reveal 'ast://src?complexity>10'"
        assert shell_command("ast://./src") == "reveal ast://./src"
        assert shell_command("reveal src/ --grep 'x'") == "reveal src/ --grep 'x'"
        assert shell_command("calls://src?uncalled --format json") == "reveal 'calls://src?uncalled' --format json"


class TestHelpSizeClaims:
    """BACK-1509: the "~N tokens" cost of each help tier is hand-copied into a
    dozen docs and help strings. It drifted to four different figures for
    --agent-help (2,200 / 2,250 / 2,276 / 2,500) and 300-1,800 for help://quick.
    Every stated figure must stay within 30% of the live size (bytes / 4)."""

    TIERS = {
        '--agent-help': ['--agent-help'],
        'help://quick': ['help://quick'],
        'help://agent/full': ['help://agent/full'],
    }
    _KEY = re.compile(r'(--agent-help|help://quick|help://agent/full)')
    _CLAIM = re.compile(r'~([\d,]+) ?tok')

    @staticmethod
    def _measure(args):
        import subprocess
        import sys
        out = subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True,
                             encoding='utf-8', check=True).stdout
        return len(out.encode('utf-8')) / 4

    def test_stated_help_sizes_match_live_output(self):
        repo_root = Path(__file__).parent.parent
        sources = sorted((repo_root / 'reveal').rglob('*.md')) + sorted((repo_root / 'reveal').rglob('*.py'))
        sources.append(repo_root / 'README.md')
        measured = {tier: self._measure(args) for tier, args in self.TIERS.items()}
        wrong = []
        for src in sources:
            for lineno, line in enumerate(src.read_text(encoding='utf-8').splitlines(), 1):
                keys = [(m.start(), m.group(1)) for m in self._KEY.finditer(line)]
                if not keys:
                    continue
                for claim in self._CLAIM.finditer(line):
                    # attribute each figure to the nearest tier named before it
                    before = [k for pos, k in keys if pos < claim.start()]
                    if not before or claim.start() - line.rfind(before[-1], 0, claim.start()) > 110:
                        continue
                    stated = int(claim.group(1).replace(',', ''))
                    actual = measured[before[-1]]
                    if not 0.7 * actual <= stated <= 1.3 * actual:
                        wrong.append(f"{src.relative_to(repo_root)}:{lineno}: {before[-1]} says ~{stated:,}, "
                                     f"measured ~{int(actual):,}")
        assert not wrong, "Stale help size claims:\n  " + "\n  ".join(wrong)

    # BACK-3030: BACK-838 cut --help to ~3,300 tokens and it grew back to ~4,350 unseen. The ceiling leaves a little
    # room; past it, collapse a group or move a flag's detail to help://flags rather than raising the number.
    DEFAULT_HELP_CEILING_BYTES = 14_000

    @staticmethod
    def _default_help():
        import os
        import subprocess
        import sys
        env = {**os.environ, 'COLUMNS': '80'}  # argparse wraps to the terminal width
        return subprocess.run([sys.executable, '-m', 'reveal', '--help'], capture_output=True, encoding='utf-8',
                              check=True, env=env).stdout

    def test_default_help_stays_under_its_ceiling(self):
        size = len(self._default_help().encode('utf-8'))
        assert size <= self.DEFAULT_HELP_CEILING_BYTES, \
            f'reveal --help is {size:,} bytes (~{size // 4:,} tokens), over {self.DEFAULT_HELP_CEILING_BYTES:,}'

    def test_default_help_points_agents_before_the_options(self):
        lines = self._default_help().splitlines()
        agents = next(n for n, line in enumerate(lines) if line.startswith('Agents: reveal --agent-help'))
        assert agents < lines.index('options:')
