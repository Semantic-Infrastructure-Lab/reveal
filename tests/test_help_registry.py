"""Tests for help:// static guide registry integrity.

Prevents three failure modes:
  1. Dead links — STATIC_HELP entry points to a file that doesn't exist on disk.
  2. Orphaned docs — a user-facing markdown file exists but has no help:// route.
  3. Silent help-index regressions — a guide is categorized (help_category) but
     missing help_description, or declares an unknown help_category, or claims
     help_topic that no STATIC_HELP/auto-discovery entry resolves to.

When adding a new guide under reveal/docs/, either:
  a) Add it to HelpAdapter.STATIC_HELP in reveal/adapters/help.py, OR
  b) Add its relative path to _INTENTIONALLY_EXCLUDED below with a reason.
"""
import re
import unittest
from pathlib import Path
from unittest.mock import mock_open, patch

from reveal.adapters.help import HelpAdapter, VALID_HELP_CATEGORIES, _read_help_frontmatter, _EXAMPLE_RECIPES

import pytest

# BACK-1149: exercises reveal.main's CLI entry point via conftest._run_reveal_direct/subprocess
pytestmark = pytest.mark.cli

# Docs that live under reveal/docs/ but are intentionally not in help://.
# Key: path relative to reveal/docs/. Value: reason for exclusion.
_INTENTIONALLY_EXCLUDED = {
    'BENCHMARKS.md': 'performance data, not a user guide',
    'INDEX.md': 'table-of-contents meta-file, not standalone content',
    'README.md': 'mirrors top-level package README, not a guide',
    'development/WINDOWS_SIGNING.md': 'internal signing cert workflow, not a user guide',
    'adapters/TESTABILITY_ADAPTER_GUIDE.md': (
        "V024 pointer stub only — canonical content is guides/TESTABILITY_GUIDE.md, "
        "already reachable via COMMANDS['testability'].help_guide; not a second help:// route"
    ),
    'adapters/PACK_ADAPTER_GUIDE.md': (
        "V024 pointer stub only — canonical content is guides/SUBCOMMANDS_GUIDE.md's "
        "'reveal pack' section, already reachable via COMMANDS['pack'].help_guide; not a "
        "second help:// route"
    ),
}

_DOCS_ROOT = Path(__file__).parent.parent / 'reveal' / 'docs'


class TestHelpRegistry(unittest.TestCase):
    """Validate explicit help:// registration: STATIC_HELP plus COMMANDS' help_guide."""

    def _registered_files(self) -> set:
        return set(HelpAdapter.static_help_map().values())

    def test_no_dead_links(self):
        """Every path in STATIC_HELP (or a subcommand's help_guide) must exist on disk."""
        dead = []
        for topic, rel_path in HelpAdapter.static_help_map().items():
            full = _DOCS_ROOT / rel_path
            if not full.exists():
                dead.append(f'  help://{topic} → {rel_path} (missing)')
        self.assertFalse(
            dead,
            'STATIC_HELP contains entries pointing to missing files:\n'
            + '\n'.join(dead)
            + '\nEither create the file or remove the entry.'
        )

    def test_all_adapter_guides_reachable(self):
        """Every file under docs/adapters/ must be reachable via help://."""
        registered = self._registered_files()
        orphans = []
        for md in sorted((_DOCS_ROOT / 'adapters').glob('*.md')):
            rel = md.relative_to(_DOCS_ROOT).as_posix()
            if rel not in registered and rel not in _INTENTIONALLY_EXCLUDED:
                orphans.append(f'  {rel}')
        self.assertFalse(
            orphans,
            'Adapter guides with no help:// route:\n'
            + '\n'.join(orphans)
            + '\nAdd an entry to HelpAdapter.STATIC_HELP or _INTENTIONALLY_EXCLUDED.'
        )

    def test_all_user_guides_reachable(self):
        """Every file under docs/guides/ must be reachable via help://."""
        registered = self._registered_files()
        orphans = []
        for md in sorted((_DOCS_ROOT / 'guides').glob('*.md')):
            rel = md.relative_to(_DOCS_ROOT).as_posix()
            if rel not in registered and rel not in _INTENTIONALLY_EXCLUDED:
                orphans.append(f'  {rel}')
        self.assertFalse(
            orphans,
            'User guides with no help:// route:\n'
            + '\n'.join(orphans)
            + '\nAdd an entry to HelpAdapter.STATIC_HELP or _INTENTIONALLY_EXCLUDED.'
        )

    def test_all_development_docs_reachable(self):
        """Every file under docs/development/ must be reachable via help://."""
        registered = self._registered_files()
        orphans = []
        for md in sorted((_DOCS_ROOT / 'development').glob('*.md')):
            rel = md.relative_to(_DOCS_ROOT).as_posix()
            if rel not in registered and rel not in _INTENTIONALLY_EXCLUDED:
                orphans.append(f'  {rel}')
        self.assertFalse(
            orphans,
            'Development docs with no help:// route:\n'
            + '\n'.join(orphans)
            + '\nAdd an entry to HelpAdapter.STATIC_HELP or _INTENTIONALLY_EXCLUDED.'
        )

    def test_top_level_docs_accounted_for(self):
        """Every top-level doc under docs/ is either registered or explicitly excluded."""
        registered = self._registered_files()
        orphans = []
        for md in sorted(_DOCS_ROOT.glob('*.md')):
            rel = md.relative_to(_DOCS_ROOT).as_posix()
            if rel not in registered and rel not in _INTENTIONALLY_EXCLUDED:
                orphans.append(f'  {rel}')
        self.assertFalse(
            orphans,
            'Top-level docs with no help:// route and not in exclusion list:\n'
            + '\n'.join(orphans)
            + '\nAdd to HelpAdapter.STATIC_HELP or _INTENTIONALLY_EXCLUDED.'
        )

    def test_help_nav_resolves(self):
        """Spot-check: help://nav must resolve to NAV_GUIDE.md on disk."""
        rel = HelpAdapter.STATIC_HELP.get('nav')
        self.assertIsNotNone(rel, 'help://nav not registered')
        self.assertTrue((_DOCS_ROOT / rel).exists(), f'NAV_GUIDE.md missing at {rel}')

    def test_help_ast_resolves(self):
        """Spot-check: help://ast must resolve to AST_ADAPTER_GUIDE.md on disk."""
        rel = HelpAdapter.STATIC_HELP.get('ast')
        self.assertIsNotNone(rel, 'help://ast not registered')
        self.assertTrue((_DOCS_ROOT / rel).exists(), f'AST guide missing at {rel}')

    def test_progressive_disclosure_large_guide(self):
        """Large guides (>200 lines) are truncated with a breadcrumb and /full hint."""
        adapter = HelpAdapter()
        result = adapter.get_element('ast')
        self.assertIsNotNone(result)
        content = result['content']
        self.assertIn('── Full guide: reveal help://ast/full', content,
                      'Truncated view must include /full access hint')
        self.assertIn('lines total', content, 'Truncated view must include line count')
        self.assertIn('tokens shown here', content,
                      'Truncated view must state its own actual size, not just the full-guide estimate (BACK-689)')
        self.assertIn('Sections:', content, 'Truncated view must include section breadcrumb')
        # Should NOT contain the full guide (which ends with Version History / FAQ)
        self.assertNotIn('## Version History', content,
                         'Truncated view should not include late sections')

    def test_progressive_disclosure_full_bypass(self):
        """help://ast/full returns the complete guide, bypassing truncation."""
        adapter = HelpAdapter()
        result = adapter.get_element('ast/full')
        self.assertIsNotNone(result)
        content = result['content']
        self.assertIn('## Version History', content,
                      '/full must return the complete guide')
        self.assertNotIn('reveal help://ast/full', content,
                         '/full must not append breadcrumb footer')

    def test_progressive_disclosure_small_guide_passthrough(self):
        """Small guides (<=200 lines) are returned in full without truncation."""
        adapter = HelpAdapter()
        short_guide = '# Short guide\n\n## Usage\n\nThe complete last paragraph.\n'
        with patch('builtins.open', mock_open(read_data=short_guide)):
            result = adapter.get_element('nav')
        self.assertIsNotNone(result)
        content = result['content']
        self.assertEqual(content, short_guide)
        self.assertNotIn('Full guide:', content,
                         'Short guides must not have a truncation footer')

    def test_agent_topic_progressively_disclosed(self):
        """help://agent is the generated first screen (BACK-1055), bounded, pointing at the full guide."""
        adapter = HelpAdapter()
        result = adapter.get_element('agent')
        self.assertIsNotNone(result, 'help://agent must resolve')
        content = result['content']
        self.assertIn('reveal help agent/full', content,
                      'help://agent must point to the full guide')
        self.assertLessEqual(len(content.splitlines()), 150,
                             'help://agent is the 150-line screen (COMMAND_MODEL rule 6)')

    def test_agent_full_topic_returns_complete_guide(self):
        """help://agent/full bypasses truncation and returns the complete guide."""
        adapter = HelpAdapter()
        result = adapter.get_element('agent/full')
        self.assertIsNotNone(result, 'help://agent/full must resolve')
        content = result['content']
        self.assertNotIn('── Full guide:', content,
                         'help://agent/full must not itself be truncated')
        self.assertGreater(len(content.splitlines()), 200,
                           'help://agent/full must return full content')

    def test_anti_patterns_bounded_section(self):
        """help://anti-patterns returns a focused excerpt, not the full 4K-line guide."""
        adapter = HelpAdapter()
        result = adapter.get_element('anti-patterns')
        self.assertIsNotNone(result, 'help://anti-patterns must resolve')
        content = result['content']
        self.assertIn('Common Mistakes', content,
                      'anti-patterns must include the Common Mistakes section')
        self.assertLess(len(content.splitlines()), 200,
                        'anti-patterns must be bounded (< 200 lines), not the full guide')
        self.assertIn('help://agent', result.get('note', ''),
                      'anti-patterns result must point to the full guide')

    def test_quick_start_shows_multiple_sections(self):
        """quick-start truncation shows enough content to be useful (at least 2 sections)."""
        adapter = HelpAdapter()
        result = adapter.get_element('quick-start')
        self.assertIsNotNone(result)
        content = result['content']
        # Should show more than just "Installation"
        section_count = sum(1 for line in content.splitlines() if line.startswith('## '))
        self.assertGreater(section_count, 1,
                           'quick-start must show at least 2 sections to be useful')


class TestHelpFrontmatterMetadata(unittest.TestCase):
    """Validate the help_* frontmatter fields that drive the help:// index.

    These tests turn what used to be silent fallbacks ('Static guide' default
    description, missing categories) into structural errors. They are the
    enforcement layer that makes frontmatter the single source of truth.
    """

    def _all_guide_entries(self):
        """Build the merged registry the same way HelpAdapter does."""
        return HelpAdapter()._discover_and_merge_guides()

    def test_categorized_guides_have_descriptions(self):
        """Any guide that declares help_category must also declare help_description.

        Without this, the index falls back to 'Static guide' — exactly the
        silent failure the frontmatter migration was meant to eliminate.
        """
        entries = self._all_guide_entries()
        missing = []
        for entry in entries.values():
            if entry.category and not entry.description:
                missing.append(f'  help://{entry.topic} → {entry.file}')
        self.assertFalse(
            missing,
            'Guides with help_category but no help_description (silent fallback):\n'
            + '\n'.join(missing)
            + '\nAdd help_description to the frontmatter.'
        )

    def test_help_categories_are_valid(self):
        """Every help_category value must be in VALID_HELP_CATEGORIES."""
        entries = self._all_guide_entries()
        bad = []
        for entry in entries.values():
            if entry.category and entry.category not in VALID_HELP_CATEGORIES:
                bad.append(
                    f'  help://{entry.topic} → {entry.file} declares '
                    f'help_category={entry.category!r} (not in {sorted(VALID_HELP_CATEGORIES)})'
                )
        self.assertFalse(
            bad,
            'Guides with unknown help_category values:\n' + '\n'.join(bad)
        )

    def test_each_category_has_at_least_one_guide(self):
        """Every valid category should have at least one categorized guide.

        Catches the case where renaming a category leaves a section in
        VALID_HELP_CATEGORIES but no guide opts into it.
        """
        entries = self._all_guide_entries()
        seen = {e.category for e in entries.values() if e.category}
        missing = VALID_HELP_CATEGORIES - seen
        self.assertFalse(
            missing,
            f'Categories in VALID_HELP_CATEGORIES with no guides assigned: {sorted(missing)}'
        )

    def test_categorized_guides_have_token_estimate(self):
        """Categorized guides should declare help_token_estimate.

        Missing values fall back to '~2,000' which is misleading for large
        guides (e.g. AGENT_HELP.md is ~40,000).
        """
        entries = self._all_guide_entries()
        missing = []
        for entry in entries.values():
            if entry.category and not entry.token_estimate:
                missing.append(f'  help://{entry.topic} → {entry.file}')
        self.assertFalse(
            missing,
            'Categorized guides without help_token_estimate (defaults to ~2,000):\n'
            + '\n'.join(missing)
        )

    def test_help_topic_resolves(self):
        """If a file declares help_topic, that topic must exist in the registry.

        Catches typos (help_topic: aget) and stale declarations after STATIC_HELP renames.
        """
        entries = self._all_guide_entries()
        files_with_canonical = {}
        for md in _DOCS_ROOT.rglob('*.md'):
            fm = _read_help_frontmatter(md)
            canonical = fm.get('help_topic')
            if canonical:
                files_with_canonical[str(md.relative_to(_DOCS_ROOT))] = canonical

        unresolved = []
        topics = set(entries.keys())
        for file, canonical in files_with_canonical.items():
            if canonical not in topics:
                unresolved.append(f'  {file} declares help_topic={canonical!r} but no topic resolves to it')
        self.assertFalse(unresolved, 'Unresolved help_topic declarations:\n' + '\n'.join(unresolved))

    def test_exactly_one_canonical_topic_per_file(self):
        """BACK-931: every file reachable under multiple topic names must have
        exactly one is_alias=False entry -- the ~40 alias topics (ast-adapter,
        mcp-setup, ...) exist so audits/typo-suggestion can still resolve them,
        but enumerating 'real' topics must not double-count a file or lose it
        entirely."""
        entries = self._all_guide_entries()
        by_file = {}
        for entry in entries.values():
            by_file.setdefault(entry.file, []).append(entry)
        bad = []
        for file, group in by_file.items():
            canonical_count = sum(1 for e in group if not e.is_alias)
            if canonical_count != 1:
                topics = [e.topic for e in group]
                bad.append(f'  {file}: {canonical_count} canonical topics among {topics}')
        self.assertFalse(bad, 'Files without exactly one canonical topic:\n' + '\n'.join(bad))

    def test_known_alias_pairs_resolve_correctly(self):
        """BACK-931: spot-check the tricky cases where a naive 'shortest name
        wins' heuristic would get it backwards -- these must be resolved by
        the declared help_topic frontmatter (category-based), not length."""
        entries = self._all_guide_entries()
        self.assertFalse(entries['configuration'].is_alias, "'configuration' is the declared canonical (help_topic), despite 'config' being shorter")
        self.assertTrue(entries['config'].is_alias)
        self.assertFalse(entries['subcommands'].is_alias, "'subcommands' is the declared canonical, despite 'dev'/'pack' being shorter")
        self.assertTrue(entries['dev'].is_alias)
        self.assertFalse(entries['tricks'].is_alias)
        self.assertTrue(entries['recipes'].is_alias)
        # And a plain auto-discovered pair with no help_topic frontmatter at
        # all, where the shortest-name fallback is the only signal available.
        self.assertFalse(entries['ast'].is_alias)
        self.assertTrue(entries['ast-adapter'].is_alias)


class TestHelpErrorHandling(unittest.TestCase):
    """Unknown topic routing returns None cleanly, not a misleading error dict."""

    def test_unknown_topic_returns_none(self):
        """help://nonexistent → None (rendered as clean 'not found', not a traceback)."""
        adapter = HelpAdapter()
        result = adapter.get_element('nonexistent')
        self.assertIsNone(result, 'Unknown bare topic must return None')

    def test_unknown_topic_with_full_suffix_returns_none(self):
        """help://nonexistent/full must return None, not 'Unknown section full'."""
        adapter = HelpAdapter()
        result = adapter.get_element('nonexistent/full')
        self.assertIsNone(result,
            'Unknown topic/full must return None, not a misleading section-name error')

    def test_unknown_topic_with_section_returns_none(self):
        """help://nonexistent/workflows must return None cleanly."""
        adapter = HelpAdapter()
        result = adapter.get_element('nonexistent/workflows')
        self.assertIsNone(result)

    def test_known_guide_full_still_works(self):
        """help://ux/full must still return content after the routing fix."""
        adapter = HelpAdapter()
        result = adapter.get_element('ux/full')
        self.assertIsNotNone(result, 'help://ux/full must resolve')
        self.assertIn('content', result)
        self.assertIn('--name', result['content'])

    def test_known_adapter_section_still_works(self):
        """help://ast/workflows must still work (adapter in both help_topics and registry)."""
        adapter = HelpAdapter()
        result = adapter.get_element('ast/workflows')
        self.assertIsNotNone(result, 'help://ast/workflows must resolve')


class TestExampleRecipesNoTicketRefs(unittest.TestCase):
    """BACK-687: recipe help strings must not embed ticket numbers or
    feature-state claims ('not yet built', 'BACK-441') — they lie the moment
    that ticket ships, and nothing links them back to check. BACK-441 itself
    shipped (reveal architecture --against) while its recipe still said
    'not yet built', which is exactly this failure mode."""

    _TICKET_REF = re.compile(r'\bBACK-\d+\b')

    def test_no_ticket_references_in_recipe_text(self):
        offenders = []
        for task, task_data in _EXAMPLE_RECIPES.items():
            for recipe in task_data.get('recipes', []):
                for field in ('goal', 'description'):
                    value = recipe.get(field, '')
                    if self._TICKET_REF.search(value):
                        offenders.append(f"{task}/{recipe.get('goal')!r} [{field}]: {value!r}")
        self.assertFalse(offenders, 'Ticket references found in recipe text:\n' + '\n'.join(offenders))


class TestAllAdaptersInExampleRecipes(unittest.TestCase):
    """BACK-1000: every registered public adapter should appear in at least
    one help://examples/<task> recipe's query, the same coverage guarantee
    test_all_adapters_in_relationships already gives help://relationships.
    Without this, a shipped adapter can go permanently invisible to the
    task-based recipe index with nothing catching it (found: 11 of 33
    adapters had zero coverage, silently, until an audit turned it up)."""

    _SCHEME_RE = re.compile(r"\b([a-zA-Z][a-zA-Z0-9_-]*)://")
    # Several adapters (overview, architecture, pack, stats, ...) have a
    # blessed CLI-subcommand form (`reveal overview <repo>`) that's the same
    # adapter under the hood, not a workaround — recipes use whichever reads
    # more naturally, so both forms count as coverage.
    _SUBCOMMAND_RE = re.compile(r"\breveal\s+([a-z][a-z_-]*)\b")

    @staticmethod
    def _retired_schemes():
        from reveal.cli.invocation import RETIREMENTS
        return {key.split(':', 1)[1] for key in RETIREMENTS if key.startswith('scheme:')}

    def _referenced(self, all_registered):
        referenced = set()
        for task_data in _EXAMPLE_RECIPES.values():
            for recipe in task_data.get('recipes', []):
                query = recipe.get('query', '')
                referenced.update(self._SCHEME_RE.findall(query))
                referenced.update(
                    m for m in self._SUBCOMMAND_RE.findall(query)
                    if m in all_registered
                )
        return referenced

    def test_all_adapters_referenced_in_some_recipe_query(self):
        from reveal.adapters.base import _ADAPTER_REGISTRY
        from reveal.adapters.registry import _SCAFFOLD_SCHEMES
        # A retired scheme (trace://, BACK-2066) is taught by its replacement, not by a recipe.
        all_registered = set(_ADAPTER_REGISTRY.keys()) - _SCAFFOLD_SCHEMES - {'help'} - self._retired_schemes()

        missing = all_registered - self._referenced(all_registered)
        self.assertEqual(
            missing, set(),
            f"Registered adapters missing from every help://examples/* recipe query: {missing}"
        )

    def test_no_recipe_teaches_a_retired_scheme(self):
        from reveal.adapters.base import _ADAPTER_REGISTRY
        retired = self._retired_schemes()
        self.assertTrue(retired)
        self.assertEqual(retired & self._referenced(set(_ADAPTER_REGISTRY.keys())), set())


class TestHelpEnvelopeConsistency(unittest.TestCase):
    """BACK-696: every get_element() tier carries contract_version; error
    dicts carry a 'next' list of follow-up commands."""

    def test_every_tier_carries_contract_version(self):
        adapter = HelpAdapter()
        topics = ['ast', 'quick', 'relationships', 'anti-patterns', 'adapters',
                  'ast/workflows', 'schemas/ast', 'examples/security']
        for topic in topics:
            result = adapter.get_element(topic)
            self.assertIsNotNone(result, f'help://{topic} must resolve')
            self.assertIn('contract_version', result, f'help://{topic} missing contract_version')

    def test_unknown_adapter_section_error_has_next(self):
        adapter = HelpAdapter()
        result = adapter.get_element('nonexistent-adapter/workflows')
        self.assertIsNone(result)

    def test_invalid_section_error_has_next(self):
        adapter = HelpAdapter()
        result = adapter.get_element('ast/bogus-section')
        self.assertIsNotNone(result)
        self.assertIn('error', result)
        self.assertIn('next', result)
        self.assertEqual(result['next'], ['reveal help://ast'])

    def test_unknown_schema_adapter_error_has_next(self):
        adapter = HelpAdapter()
        result = adapter.get_element('schemas/nonexistent')
        self.assertIsNotNone(result)
        self.assertIn('error', result)
        self.assertEqual(result['next'], ['reveal help://schemas'])

    def test_unknown_example_task_error_has_next(self):
        adapter = HelpAdapter()
        result = adapter.get_element('examples/nonexistent-task')
        self.assertIsNotNone(result)
        self.assertIn('error', result)
        self.assertEqual(result['next'], ['reveal help://examples'])


class TestSchemaSummaryDoesNotCorruptFull(unittest.TestCase):
    """BACK-932: get_schema() returns most adapters' shared module-level
    _SCHEMA dict by reference. _summarize_schema used to mutate that shared
    object's top-level keys ('output_types', 'next', ...) in place, so
    requesting the summary once permanently stripped the JSON-Schema bodies
    from every later help://schemas/<adapter>/full call in the same process
    -- a real corruption bug for any long-lived process (reveal-mcp) calling
    both routes, not just the "redundant pointer" the ticket title describes.
    """

    def test_full_survives_a_prior_summary_call(self):
        from reveal.adapters.help import HelpAdapter
        adapter = HelpAdapter()
        full_before = adapter._get_adapter_schema('calls', section='full')
        self.assertTrue(
            any('schema' in e for e in full_before['output_types'] if isinstance(e, dict)),
            "precondition: calls://'s full schema must have JSON-Schema bodies to lose",
        )
        summary = adapter._get_adapter_schema('calls')
        full_after = adapter._get_adapter_schema('calls', section='full')
        self.assertIsNot(full_after, summary, 'full and summary must not be the same object')
        self.assertTrue(
            any('schema' in e for e in full_after['output_types'] if isinstance(e, dict)),
            "help://schemas/calls/full lost its JSON-Schema bodies after a summary call",
        )

    def test_repeated_summary_calls_do_not_accumulate_next_pointers(self):
        """Same root cause, different symptom: without the copy, mutating the
        shared dict's 'next' list via setdefault+append across repeated calls
        would grow unboundedly instead of staying stable."""
        from reveal.adapters.help import HelpAdapter
        adapter = HelpAdapter()
        first = adapter._get_adapter_schema('calls')
        second = adapter._get_adapter_schema('calls')
        self.assertEqual(first['next'], second['next'])


class TestSchemasAggregateView(unittest.TestCase):
    """BACK-840: help://schemas/all and .../index — the aggregate schema view
    routed onto the same builder --discover uses, so it can't drift from it."""

    def test_schemas_all_matches_discover_payload(self):
        from reveal.cli.handlers.introspection import build_discover_payload

        adapter = HelpAdapter()
        result = adapter.get_element('schemas/all')
        expected = build_discover_payload(show_all=False)
        self.assertEqual(result['adapters'], expected['adapters'])
        self.assertEqual(result['adapter_count'], expected['adapter_count'])

    def test_schemas_all_is_not_thin(self):
        adapter = HelpAdapter()
        result = adapter.get_element('schemas/all')
        self.assertFalse(result['thin'])
        # Full entries carry output_types/query_params, not just the index fields.
        ast_entry = result['adapters']['ast']
        self.assertIn('output_types', ast_entry)
        self.assertIn('query_params', ast_entry)

    def test_schemas_index_is_thin(self):
        adapter = HelpAdapter()
        result = adapter.get_element('schemas/index')
        self.assertTrue(result['thin'])
        ast_entry = result['adapters']['ast']
        self.assertEqual(
            set(ast_entry.keys()), {'scheme', 'uri_syntax', 'description'}
        )

    def test_every_indexed_adapter_has_a_schema(self):
        """BACK-1643: help://schemas/index listed 'help', but help://schemas/help
        failed with 'No schema available'. Every scheme the index or the bare
        menu lists must answer help://schemas/<scheme> without an error."""
        adapter = HelpAdapter()
        indexed = set(adapter.get_element('schemas/index')['adapters'])
        page = adapter.get_element('schemas')
        # The menu lists a retired scheme apart, with its replacement (BACK-2811): the two together are the index.
        menu = set(page['available_adapters']) | set(page['retired_adapters'])
        self.assertIn('help', indexed)
        self.assertEqual(indexed, menu)
        # A retired scheme is refused with its row's text at the cut (BACK-2771); the menu names it apart.
        current = indexed - set(page['retired_adapters'])
        self.assertIn('metrics', current)
        for scheme in sorted(current):
            with self.subTest(scheme=scheme):
                result = adapter.get_element(f'schemas/{scheme}')
                self.assertNotIn('error', result, result.get('message'))
                self.assertEqual(result['adapter'], scheme)

    @pytest.mark.until_cut
    def test_every_retired_adapter_still_has_a_schema(self):
        """Until the cut a retired scheme the menu lists apart still answers help://schemas/<scheme>."""
        adapter = HelpAdapter()
        retired = set(adapter.get_element('schemas')['retired_adapters'])
        self.assertIn('stats', retired)
        for scheme in sorted(retired):
            with self.subTest(scheme=scheme):
                result = adapter.get_element(f'schemas/{scheme}')
                self.assertNotIn('error', result, result.get('message'))
                self.assertEqual(result['adapter'], scheme)

    def test_schemas_bare_menu_points_at_index_and_all(self):
        adapter = HelpAdapter()
        result = adapter.get_element('schemas')
        self.assertIn('reveal help://schemas/index', result['next'])
        self.assertIn('reveal help://schemas/all', result['next'])


class TestFlagOnlySurfacesReachableByUri(unittest.TestCase):
    """BACK-846: MCP clients can only call reveal_query(uri), so any surface
    implemented solely as a global CLI flag is unreachable for them. --rules
    and --languages had no URI equivalent."""

    def test_help_rules_resolves_and_matches_registry(self):
        from reveal.rules import RuleRegistry

        adapter = HelpAdapter()
        result = adapter.get_element('rules')
        self.assertIsNotNone(result, 'help://rules must resolve')
        self.assertEqual(result['type'], 'help_rules')
        expected = RuleRegistry.list_rules(include_internal=False)
        self.assertEqual(result['rule_count'], len(expected))
        # Every rule lands in exactly one category bucket.
        flattened = [r for rules in result['categories'].values() for r in rules]
        self.assertEqual(len(flattened), len(expected))

    def test_help_rules_carries_machine_readable_fields(self):
        """The point of the URI tier is machine consumption — JSON must keep
        file_patterns/verified_languages, which the text view summarizes away."""
        adapter = HelpAdapter()
        result = adapter.get_element('rules')
        sample = next(iter(result['categories'].values()))[0]
        for field in ('code', 'severity', 'enabled', 'file_patterns', 'verified_languages'):
            self.assertIn(field, sample)

    def test_help_languages_resolves_and_counts_match_builder(self):
        from reveal.cli.languages import build_languages_payload

        adapter = HelpAdapter()
        result = adapter.get_element('languages')
        self.assertIsNotNone(result, 'help://languages must resolve')
        self.assertEqual(result['type'], 'help_languages')
        expected = build_languages_payload()
        self.assertEqual(result['language_count'], expected['total'])
        self.assertEqual(
            result['language_count'],
            len(result['explicit']) + len(result['fallback']),
        )

    def test_no_uri_discovery_page_is_a_dead_end(self):
        """BACK-841: the URI tier measured as four pointer-free dead ends
        (help://adapters, examples, anti-patterns, schemas). Every discovery
        page must offer at least one onward pointer, and never only a self-loop."""
        adapter = HelpAdapter()
        pages = ['adapters', 'examples', 'anti-patterns', 'schemas',
                 'rules', 'languages', 'schemas/index', 'schemas/all']
        for page in pages:
            result = adapter.get_element(page)
            self.assertIsNotNone(result, f'help://{page} must resolve')
            pointers = result.get('next') or []
            self.assertTrue(pointers, f'help://{page} is a dead end (no next pointers)')
            self.assertNotEqual(
                pointers, [f'reveal help://{page}'],
                f'help://{page} only points at itself',
            )

    def test_rules_and_languages_are_discovery_topics(self):
        """A route nobody can find repeats the defect this thread is about —
        both must be suggestible when mistyped."""
        adapter = HelpAdapter()
        self.assertIn('rules', adapter.suggest_topics('rulez'))
        self.assertIn('languages', adapter.suggest_topics('langauges'))

    def test_list_topics_has_no_duplicates(self):
        """BACK-847 item (3): adapter scheme names (e.g. 'ast') and STATIC_HELP
        friendly aliases pointing at the same guide file legitimately share a
        string — but _list_topics() must dedupe the combined list rather than
        surface each shared name twice. Regression: was 119 entries / 95 unique
        (24 dupes: every adapter with a STATIC_HELP alias, plus 'help')."""
        adapter = HelpAdapter()
        topics = adapter._list_topics()
        self.assertEqual(len(topics), len(set(topics)))
        self.assertIn('ast', topics)
        self.assertIn('help', topics)


class TestHelpContentCurrency(unittest.TestCase):
    """Spot-check that help:// content reflects current flag names."""

    def _get_content(self, topic: str) -> str:
        adapter = HelpAdapter()
        result = adapter.get_element(topic)
        self.assertIsNotNone(result, f'help://{topic} must resolve')
        return result.get('content', '')

    def test_ux_guide_uses_name_flag_as_primary(self):
        """help://ux/full must show --name as the primary structural filter flag."""
        content = self._get_content('ux/full')
        self.assertIn('--name', content,
                      'UX guide must document the --name flag')

    def test_ux_guide_documents_grep_flag(self):
        """help://ux/full must document --grep for text search."""
        content = self._get_content('ux/full')
        self.assertIn('--grep', content,
                      'UX guide must document the --grep flag')

    def test_agent_guide_uses_name_flag(self):
        """help://agent must mention --name (the canonical structural filter flag)."""
        content = self._get_content('agent/full')
        self.assertIn('--name', content,
                      'Agent guide must document --name flag')

    def test_agent_guide_documents_grep_flag(self):
        """help://agent must mention --grep for text search."""
        content = self._get_content('agent/full')
        self.assertIn('--grep', content,
                      'Agent guide must document --grep flag')

    def test_ux_guide_search_only_as_alias(self):
        """help://ux/full must not use --search as a standalone example (only as deprecated alias mention)."""
        content = self._get_content('ux/full')
        lines_with_search = [
            line for line in content.splitlines()
            if '--search' in line
            and 'alias' not in line.lower()
            and 'deprecated' not in line.lower()
            and 'was the old' not in line.lower()
            and 'renamed' not in line.lower()
            and 'becomes' not in line.lower()  # migration comments explaining the rename
        ]
        self.assertFalse(
            lines_with_search,
            f'--search appears as non-alias in ux/full:\n' + '\n'.join(f'  {l}' for l in lines_with_search)
        )


class TestCliHelpOutput(unittest.TestCase):
    """Validate --help flag output reflects current flag names and aliases."""

    def _get_help_output(self) -> str:
        import subprocess, sys
        result = subprocess.run(
            [sys.executable, '-m', 'reveal.main', '--help'],
            capture_output=True, text=True, encoding='utf-8',
            cwd=str(_DOCS_ROOT.parent.parent)
        )
        return result.stdout + result.stderr

    def test_name_flag_shown_as_primary_in_help(self):
        """--help must show --name as the primary flag, with --search as alias."""
        output = self._get_help_output()
        # argparse's rendering of grouped aliases changed in Python 3.13: pre-3.13
        # repeats the metavar after each alias ("--name PATTERN, --search PATTERN"),
        # 3.13+ shows it once at the end ("--name, --search PATTERN"). Accept either
        # so this test isn't tied to one interpreter's formatting.
        self.assertRegex(output, r'--name(?: PATTERN)?, --search PATTERN',
                      '--help must show --name as primary with --search as alias')

    def test_grep_flag_in_help(self):
        """--help must document --grep."""
        output = self._get_help_output()
        self.assertIn('--grep PATTERN', output,
                      '--help must document --grep flag')

    def test_search_deprecated_note_in_help(self):
        """--help must mention that --search is a deprecated alias."""
        output = self._get_help_output()
        self.assertIn('deprecated alias', output,
                      '--help must note that --search is deprecated')


class TestStripFrontmatter(unittest.TestCase):
    """YAML front matter must never leak into rendered help guides."""

    def test_strips_leading_frontmatter(self):
        from reveal.adapters.help import _strip_frontmatter
        content = "---\ntitle: X\nhelp_topic: y\n---\n# Heading\n\nBody"
        result = _strip_frontmatter(content)
        self.assertTrue(result.startswith('# Heading'))
        self.assertNotIn('help_topic', result)

    def test_no_frontmatter_unchanged(self):
        from reveal.adapters.help import _strip_frontmatter
        content = "# Heading\n\nNo front matter here."
        self.assertEqual(_strip_frontmatter(content), content)

    def test_unterminated_frontmatter_unchanged(self):
        from reveal.adapters.help import _strip_frontmatter
        content = "---\ntitle: X\nno closing fence\n# Heading"
        self.assertEqual(_strip_frontmatter(content), content)

    def test_horizontal_rule_not_treated_as_frontmatter(self):
        """A doc starting with body text then a --- rule is left intact."""
        from reveal.adapters.help import _strip_frontmatter
        content = "# Title\n\nIntro\n\n---\n\nMore"
        self.assertEqual(_strip_frontmatter(content), content)

    def test_rendered_guide_has_no_frontmatter_keys(self):
        """End-to-end: a real guide rendered through help:// shows no help_* keys."""
        adapter = HelpAdapter('duplicates')
        result = adapter._load_static_help('duplicates', full=True)
        self.assertIsNotNone(result)
        content = result.get('content', '')
        for key in ('help_topic:', 'help_category:', 'help_token_estimate:', 'help_description:'):
            self.assertNotIn(key, content, f"{key} leaked into rendered guide")

    def test_schema_topic_cross_signposts_schemas(self):
        """BACK-847: help://schema (singular, front-matter guide) must carry a
        'note'+'next' pointer at help://schemas/all (plural, adapter schemas)
        so an agent that meant the other page is redirected, not misinformed."""
        adapter = HelpAdapter('schema')
        result = adapter._load_static_help('schema')
        self.assertIsNotNone(result)
        self.assertIn('schemas/all', result.get('note', ''))
        self.assertEqual(result.get('next'), ['reveal help://schemas/all'])


if __name__ == '__main__':
    unittest.main()
