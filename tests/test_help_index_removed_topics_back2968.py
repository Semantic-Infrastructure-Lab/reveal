"""The help index and every help page's pointers list a topic only while it answers (BACK-2968, ruling BACK-2958).

A noun whose ``scheme:`` or ``subcommand:`` row is at the error stage is refused: ``help://NOUN`` exits 2 with the row's
text (BACK-2771, BACK-2937). From the cut ``help://`` still listed seven such topics ("Details: reveal help://trace"), and
``help://patches`` pointed at ``help://testability``: each printed command is refused when a reader runs it. The one filter
is ``HelpAdapter._listable`` (adapters, topics, guides and the schema index); the two guide lines that pointed at the
retired guide were rewritten. A test file off ``cut_pending.txt`` runs with every row at the error stage, so the tests
below are the cut's output; the ``until_cut`` one pins today's note-stage index, which must not change.

Controls: a live topic stays listed and its pointers stay (sibling path); a retired noun still at the note stage keeps its
index entry.
"""
import json
import re

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import refused_noun_row

POINTER = re.compile(r'help://(?:schemas/)?([\w-]+)')


def _index_json():
    result = _run_reveal_direct('help://', '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    return document.get('data', document)


def _refused(topics):
    return sorted(topic for topic in topics if refused_noun_row(topic))


def test_the_error_stage_has_refused_nouns_to_list():
    """Positive control: the cut has removed nouns, so the zeros below mean something."""
    assert all(refused_noun_row(word) for word in ('trace', 'testability', 'stats', 'deps'))
    assert not refused_noun_row('patches')


def test_the_index_json_lists_no_refused_topic():
    data = _index_json()
    listed = {*data['available_topics'], *(a['scheme'] for a in data['adapters']),
              *(guide['topic'] for guide in data['static_guides'])}
    assert not _refused(listed), _refused(listed)
    assert {'ast', 'patches', 'calls'} <= listed  # sibling path: live topics stay listed


def test_the_index_text_points_at_no_refused_topic():
    result = _run_reveal_direct('help://')
    assert result.returncode == 0, result.stderr
    pointed = {match.group(1) for match in POINTER.finditer(result.stdout)}
    assert not _refused(pointed), _refused(pointed)
    assert 'Details: reveal help://patches' in result.stdout


def test_the_schema_index_names_no_refused_topic():
    data = json.loads(_run_reveal_direct('help://schemas', '--format', 'json').stdout)
    data = data.get('data', data)
    listed = {*data['available_adapters'], *data['retired_adapters']}
    assert not _refused(listed), _refused(listed)
    assert 'patches' in listed


def test_no_listed_page_points_at_a_refused_topic():
    """Every topic the index lists, first screen and ``/full``: no ``help://X`` or ``help://schemas/X`` pointer to a
    refused X. A retired noun's own adapter guide (``testability-adapter``) goes with its noun and is not listed."""
    topics = [topic for topic in _index_json()['available_topics']
              if not refused_noun_row(topic.removesuffix('-adapter'))]
    assert len(topics) > 80
    offenders = []
    for topic in topics:
        for suffix in ('', '/full'):
            result = _run_reveal_direct(f'help://{topic}{suffix}')
            if suffix and result.returncode:
                continue  # a topic with no /full form
            assert result.returncode == 0, (topic, result.stderr[:200])
            offenders += [f'{topic}{suffix}: {line.strip()[:120]}' for line in result.stdout.splitlines()
                          if _refused(match.group(1) for match in POINTER.finditer(line))]
    assert not offenders, '\n'.join(offenders)


def test_help_patches_does_not_promise_a_removed_noun_still_answers():
    text = ' '.join(_run_reveal_direct('help://patches', '--format', 'json').stdout.split())
    assert 'still answer, with a replaced-by note, until the cut release' not in text
    assert 'help://testability' not in text
    assert 'help://schemas/patches' in text  # sibling pointer stays


@pytest.mark.until_cut
def test_at_the_note_stage_the_index_still_lists_the_retired_adapters():
    """Today's output is unchanged: a retired noun that still answers keeps its index entry and pointer."""
    assert not refused_noun_row('testability')
    data = _index_json()
    listed = {a['scheme']: a for a in data['adapters']}
    assert {'testability', 'trace', 'stats'} <= set(listed)
    assert listed['testability'].get('retired')
    text = _run_reveal_direct('help://').stdout
    assert 'Details: reveal help://testability' in text
    assert 'still answer, with a note, until the cut release' in text
    assert 'testability' in data['available_topics']
