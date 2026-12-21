"""BACK-2901: a reStructuredText file reads as a section outline, and a section reads by its title."""

import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.analyzers.rst import RstAnalyzer
from reveal.registry import get_analyzer

DOC = """=====
Title
=====

Intro text.

Install
=======

Run pip.

From source
-----------

Clone it.


Usage
=====

Use it.
"""


@pytest.fixture
def doc(tmp_path):
    path = tmp_path / 'README.rst'
    path.write_text(DOC, encoding='utf-8')
    return path


def test_rst_has_its_own_analyzer(doc):
    assert get_analyzer(str(doc)) is RstAnalyzer


def test_levels_follow_the_order_adornment_styles_first_appear(doc):
    headings = RstAnalyzer(str(doc)).get_structure()['headings']
    assert [(h['name'], h['level'], h['line'], h['line_end']) for h in headings] == [
        ('Title', 1, 1, 21),          # overline + underline '=' is its own style, first seen
        ('Install', 2, 7, 15),        # underline-only '=' is a second style; runs to its subsection's end
        ('From source', 3, 12, 15),   # '-', third; trailing blank lines are not part of it
        ('Usage', 2, 18, 21),
    ]


def test_an_overline_makes_a_distinct_style(tmp_path):
    path = tmp_path / 'a.rst'
    path.write_text('A\n=\n\n===\nB\n===\n\nC\n=\n', encoding='utf-8')
    levels = {h['name']: h['level'] for h in RstAnalyzer(str(path)).get_structure()['headings']}
    assert levels == {'A': 1, 'B': 2, 'C': 1}


def test_a_section_reads_by_title_with_its_subsections(doc):
    result = run(str(doc), 'Install')
    assert result.returncode == 0, result.stderr
    assert 'Run pip.' in result.stdout and 'Clone it.' in result.stdout and 'Use it.' not in result.stdout


def test_a_title_matches_ignoring_case(doc):
    result = run(str(doc), 'from SOURCE', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['name'] == 'From source'


def test_a_missing_title_exits_2_naming_the_sections(doc):
    result = run(str(doc), 'Deploy')
    assert result.returncode == 2
    assert 'matches a section title' in result.stderr
    assert 'Available: Title, Install, From source, Usage' in result.stderr


def test_the_outline_nests_by_level(doc):
    result = run(str(doc), '--outline')
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert any(line.startswith('Title') for line in lines)
    assert any('└─ From source' in line for line in lines)


def test_a_document_without_sections_has_no_structure(tmp_path):
    path = tmp_path / 'plain.rst'
    path.write_text('Just a paragraph.\n', encoding='utf-8')
    assert RstAnalyzer(str(path)).get_structure() == {}
