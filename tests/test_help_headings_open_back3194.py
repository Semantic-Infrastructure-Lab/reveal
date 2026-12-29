"""Every level-2 heading of every help guide opens from its words, and a miss says so with a command that runs (BACK-3194).

``help://imports`` lists "Fan-in Ranking" among its sections, and ``help://imports/fan-in-ranking`` exited 2: the lookup
turned every hyphen of the request into a space and compared it with a heading that keeps its own. Its hint then named
``--section '<Heading>'``, which the help noun refuses. The headings are read from the guides, so a new one is covered.
"""
import re
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct
from reveal.adapters.help import HelpAdapter, _markdown_headings, _strip_frontmatter
from reveal.utils.github_anchors import heading_slug
from reveal.utils.lines import split_lines

DOCS = Path(reveal.__file__).parent / 'docs'
HELP = HelpAdapter('help://')
# One name per guide, its shortest: ``imports``, which is a noun as well, for ``imports-adapter``.
TOPICS = {min(names, key=len): file for file, names in
          {entry.file: [name for name, other in HELP.help_topics.items() if other.file == entry.file]
           for entry in HELP.help_topics.values()}.items()}


def _headings(topic):
    lines = split_lines(_strip_frontmatter((DOCS / TOPICS[topic]).read_text(encoding='utf-8')))
    return list(dict.fromkeys(text for _, level, text in _markdown_headings(lines) if level == 2))


def _opened(topic, words):
    """The first line of the section ``help://topic/words`` answers, or what it says instead. An adapter's structured
    section of that name (``help://ast/workflows``) is an answer too: it holds no heading line."""
    answer = HELP.get_element(f'{topic}/{words}') or {'error': 'no such topic'}
    if answer.get('error'):
        return answer['error']
    return answer['content'].split('\n')[0].lstrip('#').strip() if answer['type'] == 'static_guide' else None


@pytest.mark.parametrize('topic', sorted(TOPICS))
def test_every_heading_of_a_guide_opens_from_its_words(topic):
    """Typed as the heading with a hyphen for each space, and as the anchor GitHub gives it."""
    missed = {}
    for heading in _headings(topic):
        for words in (heading.replace(' ', '-'), heading_slug(heading)):
            opened = _opened(topic, words)
            if opened not in (None, heading):
                missed[words] = opened
    assert missed == {}


def test_the_guides_hold_headings_with_hyphens_and_signs_to_try():
    headings = [heading for topic in TOPICS for heading in _headings(topic)]
    assert sum('-' in heading for heading in headings) > 20 and sum('&' in heading for heading in headings) > 5


@pytest.mark.cli
def test_the_command_opens_it_and_a_miss_names_only_what_runs():
    ranking = _run_reveal_direct('help://imports/fan-in-ranking')
    assert ranking.returncode == 0 and ranking.stdout.lstrip().startswith('## Fan-in Ranking')
    assert _run_reveal_direct('help://imports/quick-start').returncode == 0
    miss = _run_reveal_direct('help://imports/no-such-heading')
    assert miss.returncode == 2 and '--section' not in miss.stderr
    taught = re.findall(r'(?:reveal )?(help://[\w/-]+)(?=[\s).])', miss.stderr)
    assert 'help://imports/quick-start' in taught
    assert {uri: _run_reveal_direct(uri).returncode for uri in taught} == dict.fromkeys(taught, 0)
