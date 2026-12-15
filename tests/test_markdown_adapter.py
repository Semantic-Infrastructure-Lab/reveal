"""Tests for markdown query adapter (markdown://)."""

import pytest
from pathlib import Path
from reveal.adapters.markdown import MarkdownQueryAdapter
from reveal.utils.results import truncations_of

# BACK-1149: component-layer test -- single adapter in isolation (network/db calls mocked), no subprocess/CLI/MCP
pytestmark = pytest.mark.component


@pytest.fixture
def sample_docs(tmp_path):
    """Create sample markdown files with frontmatter for testing."""
    # File with frontmatter
    (tmp_path / "guide.md").write_text("""---
title: Developer Guide
type: guide
status: active
priority: 10
tags:
  - python
  - development
topics:
  - reveal
  - testing
---

# Developer Guide

This is a guide.
""")

    # File with different frontmatter
    (tmp_path / "tutorial.md").write_text("""---
title: Quick Tutorial
type: tutorial
status: draft
priority: 5
tags:
  - beginner
topics:
  - reveal
---

# Tutorial

This is a tutorial.
""")

    # File with numeric fields
    (tmp_path / "api.md").write_text("""---
title: API Reference
type: reference
status: active
priority: 20
version: 2.5
tags:
  - api
  - advanced
---

# API Reference

This is API documentation.
""")

    # File without frontmatter
    (tmp_path / "readme.md").write_text("""# README

Just a plain markdown file.
""")

    # File with minimal frontmatter
    (tmp_path / "notes.md").write_text("""---
title: Random Notes
---

# Notes

Some notes.
""")

    return tmp_path


class TestMarkdownAdapter:
    """Test basic markdown adapter functionality."""

    def test_init(self):
        """Test adapter initialization."""
        adapter = MarkdownQueryAdapter('.', query='topics=reveal')
        assert adapter.base_path.is_absolute()
        assert adapter.query == 'where=topics=reveal'

    def test_find_markdown_files(self, sample_docs):
        """Test finding all markdown files."""
        adapter = MarkdownQueryAdapter(str(sample_docs))
        files = adapter._find_markdown_files()
        assert len(files) == 5
        assert all(f.suffix in ('.md', '.markdown') for f in files)

    def test_extract_frontmatter(self, sample_docs):
        """Test extracting YAML frontmatter."""
        adapter = MarkdownQueryAdapter(str(sample_docs))
        fm = adapter._extract_frontmatter(sample_docs / "guide.md")
        assert fm is not None
        assert fm['title'] == 'Developer Guide'
        assert fm['type'] == 'guide'
        assert 'python' in fm['tags']

    def test_no_frontmatter(self, sample_docs):
        """Test files without frontmatter."""
        adapter = MarkdownQueryAdapter(str(sample_docs))
        fm = adapter._extract_frontmatter(sample_docs / "readme.md")
        assert fm is None


class TestLegacyFiltering:
    """Test backward compatibility with legacy filter syntax."""

    def test_exact_match(self, sample_docs):
        """Test field=value syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=active')
        result = adapter.get_structure()
        assert result['matched_files'] == 2
        assert all('status' in r for r in result['results'] if 'status' in r)

    def test_list_field_match(self, sample_docs):
        """Test matching against list fields."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='tags=python')
        result = adapter.get_structure()
        assert result['matched_files'] >= 1
        assert any('guide' in r.get('title', '').lower() for r in result['results'])

    def test_wildcard_match(self, sample_docs):
        """Test field=*pattern* wildcard syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='type=*guide*')
        result = adapter.get_structure()
        assert result['matched_files'] >= 1

    def test_missing_field(self, sample_docs):
        """Test !field syntax for missing fields."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='!status')
        result = adapter.get_structure()
        # Should match files without status field
        assert result['matched_files'] >= 2  # readme.md and notes.md

    def test_multiple_filters(self, sample_docs):
        """Test field1=val1&field2=val2 syntax (AND logic)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=active&type=guide')
        result = adapter.get_structure()
        assert result['matched_files'] == 1
        assert result['results'][0]['type'] == 'guide'


class TestUnifiedQuerySyntax:
    """Test new unified query syntax (operators and result control)."""

    def test_greater_than_operator(self, sample_docs):
        """Test priority>10 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority>10')
        result = adapter.get_structure()
        assert result['matched_files'] == 1
        assert any('API' in r.get('title', '') for r in result['results'])

    def test_less_than_operator(self, sample_docs):
        """Test priority<10 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority<10')
        result = adapter.get_structure()
        assert result['matched_files'] >= 1
        assert all(r.get('priority', 0) < 10 for r in result['results'] if 'priority' in r)

    def test_greater_equals_operator(self, sample_docs):
        """Test priority>=10 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority>=10')
        result = adapter.get_structure()
        assert result['matched_files'] >= 2
        assert all(r.get('priority', 0) >= 10 for r in result['results'] if 'priority' in r)

    def test_less_equals_operator(self, sample_docs):
        """Test priority<=10 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority<=10')
        result = adapter.get_structure()
        assert result['matched_files'] >= 2

    def test_equals_operator(self, sample_docs):
        """Test priority=10 syntax (exact match)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority=10')
        result = adapter.get_structure()
        # Note: priority field is not included in results by default
        # Just check that we match the right file count
        assert result['matched_files'] == 1

    def test_not_equals_operator(self, sample_docs):
        """Test status!=draft syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status!=draft')
        result = adapter.get_structure()
        # Should match files with status != 'draft' (but not files without status)
        assert result['matched_files'] >= 2

    def test_regex_operator(self, sample_docs):
        """Test title~=^API syntax (regex match)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='title~=^API')
        result = adapter.get_structure()
        assert result['matched_files'] == 1
        assert result['results'][0]['title'] == 'API Reference'

    def test_regex_operator_case_insensitive(self, sample_docs):
        """Test title~=(?i)guide syntax (case-insensitive regex)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='title~=(?i)guide')
        result = adapter.get_structure()
        assert result['matched_files'] >= 1

    def test_range_operator_numeric(self, sample_docs):
        """Test priority=5..15 syntax (numeric range)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority=5..15')
        result = adapter.get_structure()
        assert result['matched_files'] == 2
        assert all(5 <= r.get('priority', 0) <= 15 for r in result['results'] if 'priority' in r)

    def test_range_operator_string(self, sample_docs):
        """Test type=guide..tutorial syntax (string range)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='type=guide..tutorial')
        result = adapter.get_structure()
        # Lexicographic range
        assert result['matched_files'] >= 2

    def test_result_control_sort_ascending(self, sample_docs):
        """Test sort=priority syntax (ascending)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='sort=priority')
        result = adapter.get_structure()
        # Results should be sorted by priority ascending
        results_with_priority = [r for r in result['results'] if 'priority' in r]
        for i in range(len(results_with_priority) - 1):
            assert results_with_priority[i]['priority'] <= results_with_priority[i + 1]['priority']

    def test_result_control_sort_descending(self, sample_docs):
        """Test sort=-priority syntax (descending)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='sort=-priority')
        result = adapter.get_structure()
        # Results should be sorted by priority descending
        results_with_priority = [r for r in result['results'] if 'priority' in r]
        for i in range(len(results_with_priority) - 1):
            assert results_with_priority[i]['priority'] >= results_with_priority[i + 1]['priority']

    def test_result_control_limit(self, sample_docs):
        """Test limit=2 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='limit=2')
        result = adapter.get_structure()
        # Should only show 2 files
        assert len(result['results']) == 2
        assert result['displayed_results'] == 2
        assert result['matched_files'] == 5

    def test_result_control_offset(self, sample_docs):
        """Test offset=2 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='offset=2')
        result = adapter.get_structure()
        # Should skip first 2 files, show remaining 3
        assert len(result['results']) == 3

    def test_result_control_combined(self, sample_docs):
        """Test sort=-priority&limit=2&offset=1 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='sort=-priority&limit=2&offset=1')
        result = adapter.get_structure()
        # Should skip highest priority (offset=1), show next 2 (limit=2)
        assert len(result['results']) == 2
        # Should be in descending order
        results_with_priority = [r for r in result['results'] if 'priority' in r]
        if len(results_with_priority) >= 2:
            for i in range(len(results_with_priority) - 1):
                assert results_with_priority[i]['priority'] >= results_with_priority[i + 1]['priority']

    def test_filter_and_result_control_combined(self, sample_docs):
        """Test priority>5&sort=-priority&limit=2 syntax."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='priority>5&sort=-priority&limit=2')
        result = adapter.get_structure()
        # Should filter (priority>5), sort descending, limit to 2
        assert len(result['results']) == 2
        # All should have priority > 5
        assert all(r.get('priority', 0) > 5 for r in result['results'] if 'priority' in r)
        # Should be in descending order
        results_with_priority = [r for r in result['results'] if 'priority' in r]
        for i in range(len(results_with_priority) - 1):
            assert results_with_priority[i]['priority'] >= results_with_priority[i + 1]['priority']

    def test_truncation_warning(self, sample_docs):
        """Test that truncation warning is added when results are limited."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='limit=2')
        result = adapter.get_structure()
        [cut] = truncations_of(result)
        assert (cut['field'], cut['shown'], cut['total']) == ('results', 2, 5)
        assert result['displayed_results'] == 2
        assert result['matched_files'] == 5


class TestOutputContract:
    """Test output contract compliance."""

    def test_structure_output(self, sample_docs):
        """Test get_structure() output format."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=active')
        result = adapter.get_structure()

        # Check required fields
        assert 'contract_version' in result
        assert result['type'] == 'markdown_query'
        assert 'source' in result
        assert 'base_path' in result
        assert 'total_files' in result
        assert 'matched_files' in result
        assert 'results' in result
        assert isinstance(result['results'], list)

    def test_result_fields(self, sample_docs):
        """Test fields in result items."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=active')
        result = adapter.get_structure()

        for item in result['results']:
            assert 'path' in item
            assert 'relative_path' in item
            assert 'has_frontmatter' in item

    def test_element_output(self, sample_docs):
        """Test get_element() output format."""
        adapter = MarkdownQueryAdapter(str(sample_docs))
        result = adapter.get_element('guide.md')

        assert result is not None
        assert 'path' in result
        assert 'has_frontmatter' in result
        assert 'frontmatter' in result
        assert result['has_frontmatter'] is True
        assert result['frontmatter']['title'] == 'Developer Guide'


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_query(self, sample_docs):
        """Test with no query (should return all files)."""
        adapter = MarkdownQueryAdapter(str(sample_docs))
        result = adapter.get_structure()
        assert result['matched_files'] == result['total_files']

    def test_nonexistent_field(self, sample_docs):
        """Test filtering on non-existent field."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='nonexistent>10')
        result = adapter.get_structure()
        # Should return no matches (field doesn't exist)
        assert result['matched_files'] == 0

    def test_invalid_regex(self, sample_docs):
        """An invalid regex is rejected, not answered as an empty result (BACK-2264)."""
        with pytest.raises(ValueError, match='Invalid regular expression'):
            MarkdownQueryAdapter(str(sample_docs), query='title~=[invalid')

    def test_list_field_comparison(self, sample_docs):
        """Test numeric comparison on list fields."""
        # tags is a list, should check each element
        adapter = MarkdownQueryAdapter(str(sample_docs), query='tags~=python')
        result = adapter.get_structure()
        assert result['matched_files'] >= 1

    def test_missing_field_with_comparison(self, sample_docs):
        """Test comparison on missing field."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='missing_field>10')
        result = adapter.get_structure()
        # Should return no matches (field doesn't exist)
        assert result['matched_files'] == 0

    def test_sort_missing_field(self, sample_docs):
        """Test sorting by field that some files don't have."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='sort=priority')
        result = adapter.get_structure()
        # Should not crash, files without field go to end
        assert len(result['results']) == 5

    def test_offset_greater_than_total(self, sample_docs):
        """Test offset larger than total results."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='offset=100')
        result = adapter.get_structure()
        # Should return empty results
        assert len(result['results']) == 0

    def test_zero_limit(self, sample_docs):
        """Test limit=0 (edge case)."""
        adapter = MarkdownQueryAdapter(str(sample_docs), query='limit=0')
        result = adapter.get_structure()
        # limit=0 is no cap: every result, as when omitted (Caps row, BACK-2654; it was an empty page)
        everything = MarkdownQueryAdapter(str(sample_docs), query='').get_structure()
        assert len(result['results']) == len(everything['results']) > 0


class TestUnknownFilterFieldDisclosure:
    """BACK-1111: a typo'd filter field and a genuine zero-match both render
    as 'matched_files: 0' with no other signal -- disclosure must
    distinguish them by checking whether the field ever appears in the
    scanned corpus's front matter at all. Since BACK-2654 note #14 it is the shared meta.warnings entry of the
    open-field nouns (it was a hint)."""

    def test_unknown_field_legacy_syntax_warns(self, sample_docs):
        adapter = MarkdownQueryAdapter(str(sample_docs), query='bogusparam=5')
        result = adapter.get_structure()
        assert result['matched_files'] == 0
        hint_types = [w['type'] for w in result.get('meta', {}).get('warnings', [])]
        assert 'unknown_filter_field' in hint_types
        message = next(w['message'] for w in result['meta']['warnings']
                        if w['type'] == 'unknown_filter_field')
        assert 'bogusparam' in message

    def test_unknown_field_new_syntax_warns(self, sample_docs):
        # '>' routes through the new-syntax query_filters path, not legacy
        adapter = MarkdownQueryAdapter(str(sample_docs), query='nonexistent>10')
        result = adapter.get_structure()
        assert result['matched_files'] == 0
        hint_types = [w['type'] for w in result.get('meta', {}).get('warnings', [])]
        assert 'unknown_filter_field' in hint_types

    def test_genuine_zero_on_real_field_no_warning(self, sample_docs):
        # 'status' is a real front-matter field on several files -- a value
        # that matches none of them is a genuine answer, not a typo.
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=archived')
        result = adapter.get_structure()
        assert result['matched_files'] == 0
        hint_types = [w['type'] for w in result.get('meta', {}).get('warnings', [])]
        assert 'unknown_filter_field' not in hint_types

    def test_missing_field_operator_no_false_positive(self, sample_docs):
        # '!field' (missing-field filter) matching 0 files means the field
        # was present everywhere -- unrelated to the unknown-field case.
        adapter = MarkdownQueryAdapter(str(sample_docs), query='!title')
        result = adapter.get_structure()
        hint_types = [w['type'] for w in result.get('meta', {}).get('warnings', [])]
        assert 'unknown_filter_field' not in hint_types

    def test_nonzero_results_no_warning(self, sample_docs):
        adapter = MarkdownQueryAdapter(str(sample_docs), query='status=active')
        result = adapter.get_structure()
        assert result['matched_files'] > 0
        hint_types = [h['type'] for h in result.get('hints', [])]
        assert 'unknown_filter_field' not in hint_types


class TestBodyContainsFilter:
    """Tests for ?body-contains= body text search."""

    @pytest.fixture
    def body_docs(self, tmp_path):
        """Create docs with distinct body content for body-contains testing."""
        (tmp_path / "nginx.md").write_text("""---
title: Nginx Config
type: guide
---

# Nginx Configuration

This document covers nginx server blocks and SSL termination.
""")
        (tmp_path / "postgres.md").write_text("""---
title: Postgres Setup
type: guide
---

# Postgres Configuration

This document covers postgres connection pooling and replication.
""")
        (tmp_path / "both.md").write_text("""---
title: Full Stack
type: reference
---

# Full Stack Guide

This doc mentions nginx reverse proxy and postgres as the backend.
""")
        (tmp_path / "no_fm.md").write_text("""# Plain File

No frontmatter here but mentions nginx configuration.
""")
        return tmp_path

    def test_body_contains_single_term(self, body_docs):
        """Single body-contains term filters to matching files."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx')
        result = adapter.get_structure()
        titles = {r['title'] for r in result['results'] if r.get('title')}
        assert 'Nginx Config' in titles
        assert 'Full Stack' in titles
        # postgres-only doc should not appear
        assert 'Postgres Setup' not in titles

    def test_body_contains_multiple_terms_and(self, body_docs):
        """Multiple body-contains terms are AND'd — must all appear."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx&body-contains=postgres')
        result = adapter.get_structure()
        titles = {r['title'] for r in result['results'] if r.get('title')}
        # Only 'both.md' mentions both
        assert titles == {'Full Stack'}

    def test_body_contains_case_insensitive(self, body_docs):
        """body-contains search is case-insensitive."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=NGINX')
        result = adapter.get_structure()
        titles = {r['title'] for r in result['results'] if r.get('title')}
        assert 'Nginx Config' in titles
        assert 'Full Stack' in titles

    def test_body_contains_no_match(self, body_docs):
        """body-contains with no matching files returns empty results."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=kubernetes')
        result = adapter.get_structure()
        assert len(result['results']) == 0

    def test_body_contains_with_frontmatter_filter(self, body_docs):
        """body-contains can be combined with frontmatter filters."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='type=reference&body-contains=nginx')
        result = adapter.get_structure()
        titles = {r['title'] for r in result['results'] if r.get('title')}
        # Full Stack is type=reference and mentions nginx
        assert titles == {'Full Stack'}

    def test_body_contains_no_frontmatter_file(self, body_docs):
        """body-contains matches files even without frontmatter."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx')
        result = adapter.get_structure()
        paths = [r['path'] for r in result['results']]
        assert any('no_fm' in p for p in paths)

    def test_body_contains_parsed_from_query(self, body_docs):
        """body-contains terms are stored in adapter.body_contains."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx&body-contains=ssl')
        assert adapter.body_contains == ['nginx', 'ssl']

    def test_body_contains_does_not_leak_into_frontmatter_filters(self, body_docs):
        """body-contains= is stripped before frontmatter filter parsing."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx&type=guide')
        # Should have no frontmatter filter for 'body-contains' field
        filter_fields = {f.field for f in adapter.query_filters}
        assert 'body-contains' not in filter_fields

    def test_body_contains_with_result_control(self, body_docs):
        """body-contains works alongside sort/limit result control."""
        adapter = MarkdownQueryAdapter(str(body_docs), query='body-contains=nginx&limit=1')
        result = adapter.get_structure()
        assert len(result['results']) == 1


class TestBodyContainsRanking:
    """BACK-869: ranked multi-doc body-contains search + --explain."""

    @pytest.fixture
    def ranked_docs(self, tmp_path):
        """Docs with deliberately different match strength for the same term."""
        (tmp_path / "light.md").write_text("""---
title: Light Mention
---

# Overview

This document briefly touches on authentication once.
""")
        (tmp_path / "heavy.md").write_text("""---
title: Heavy Mention
---

# Authentication

Authentication authentication authentication is the focus here, with authentication examples.
""")
        (tmp_path / "none.md").write_text("""---
title: No Match
---

# Unrelated

Nothing about the topic here.
""")
        return tmp_path

    def test_results_ranked_best_first_by_default(self, ranked_docs):
        """No explicit sort= -> results are ordered by relevance_score descending."""
        adapter = MarkdownQueryAdapter(str(ranked_docs), query='body-contains=authentication')
        result = adapter.get_structure()
        titles = [r['title'] for r in result['results']]
        assert titles == ['Heavy Mention', 'Light Mention']

    def test_relevance_score_present_without_explain(self, ranked_docs):
        """relevance_score is always attached when body-contains is used."""
        adapter = MarkdownQueryAdapter(str(ranked_docs), query='body-contains=authentication')
        result = adapter.get_structure()
        assert all('relevance_score' in r for r in result['results'])
        assert all('relevance_explain' not in r for r in result['results'])

    def test_explain_adds_score_breakdown(self, ranked_docs):
        """?explain adds a per-term score breakdown alongside relevance_score."""
        adapter = MarkdownQueryAdapter(str(ranked_docs), query='body-contains=authentication&explain')
        result = adapter.get_structure()
        heavy = next(r for r in result['results'] if r['title'] == 'Heavy Mention')
        assert heavy['relevance_explain']['term_counts']['authentication'] == 5
        assert heavy['relevance_explain']['heading_hits']['authentication'] == 1

    def test_explain_breakdown_is_shown_in_text_output(self, ranked_docs, capsys):
        """The text view prints the breakdown JSON carries; without ?explain it prints none."""
        from reveal.rendering.adapters.markdown_query import render_markdown_query
        for query, expected in (('body-contains=authentication&explain', True),
                                ('body-contains=authentication', False)):
            result = MarkdownQueryAdapter(str(ranked_docs), query=query).get_structure()
            render_markdown_query(result, 'text')
            out = capsys.readouterr().out
            assert ('relevance:' in out) is expected
            if expected:
                assert 'authentication x5' in out and 'in headings: authentication x1' in out

    def test_explicit_sort_overrides_relevance_ranking(self, ranked_docs):
        """An explicit sort= still wins over the default relevance ordering."""
        adapter = MarkdownQueryAdapter(str(ranked_docs), query='body-contains=authentication&sort=title')
        result = adapter.get_structure()
        titles = [r['title'] for r in result['results']]
        assert titles == sorted(titles)

    def test_explain_without_body_contains_is_refused(self, ranked_docs):
        """?explain needs a body match to explain: without one the request exits 2 naming match (BACK-2614 B7; it used
        to be a silent no-op)."""
        from reveal import api
        from reveal.errors import UnreadControlError
        with pytest.raises(UnreadControlError, match='requires match'):
            api.query('markdown', ranked_docs.as_posix(), explain=True)


@pytest.fixture
def fields_docs(tmp_path):
    """Markdown files with various frontmatter fields for ?fields= tests."""
    (tmp_path / "alpha.md").write_text(
        "---\ntitle: Alpha Doc\ntype: guide\nbook: good-strategy\ncohort: strategy\n---\n\nContent.\n"
    )
    (tmp_path / "beta.md").write_text(
        "---\ntitle: Beta Doc\ntype: reference\nbook: poor-charlie\ncohort: investing\n---\n\nContent.\n"
    )
    (tmp_path / "gamma.md").write_text(
        "---\ntitle: Gamma Doc\ntype: guide\n---\n\nNo book or cohort here.\n"
    )
    return tmp_path


class TestMarkdownAdapterExtraFields:
    """?fields= query param adds arbitrary frontmatter columns to listing (M3)."""

    def test_fields_parsed_into_extra_fields(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='fields=book,cohort')
        assert adapter.extra_fields == ['book', 'cohort']

    def test_fields_not_in_extra_fields_when_absent(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='type=guide')
        assert adapter.extra_fields is None

    def test_extra_fields_present_in_result_items(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='fields=book,cohort')
        result = adapter.get_structure()
        alpha = next(r for r in result['results'] if 'alpha' in r['path'])
        assert alpha.get('book') == 'good-strategy'
        assert alpha.get('cohort') == 'strategy'

    def test_extra_fields_missing_when_not_in_frontmatter(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='fields=book,cohort')
        result = adapter.get_structure()
        gamma = next(r for r in result['results'] if 'gamma' in r['path'])
        assert 'book' not in gamma
        assert 'cohort' not in gamma

    def test_extra_fields_marker_stored_in_item(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='fields=book')
        result = adapter.get_structure()
        alpha = next(r for r in result['results'] if 'alpha' in r['path'])
        assert alpha.get('_extra_fields') == ['book']

    def test_fields_combined_with_filter(self, fields_docs):
        adapter = MarkdownQueryAdapter(str(fields_docs), query='type=guide&fields=book')
        result = adapter.get_structure()
        assert result['matched_files'] == 2
        paths = [r['path'] for r in result['results']]
        assert not any('beta' in p for p in paths)

    def test_standard_fields_not_duplicated_in_extra(self, fields_docs):
        # 'type' is already a standard field — requesting it via fields= shouldn't break anything
        adapter = MarkdownQueryAdapter(str(fields_docs), query='fields=type,book')
        result = adapter.get_structure()
        alpha = next(r for r in result['results'] if 'alpha' in r['path'])
        # 'type' is already in result from standard inclusion
        assert alpha.get('type') == 'guide'
        assert alpha.get('book') == 'good-strategy'
