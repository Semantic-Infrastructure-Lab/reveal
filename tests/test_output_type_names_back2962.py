"""No live noun answers with a ``type`` named after a retired noun (BACK-2962).

``type`` is a required envelope field and 1.0 freezes the envelope, so a name kept from a noun that no longer exists
(``metrics`` answering ``stats_summary``) would teach that noun for good. The retired nouns come from RETIREMENTS, never
from a list here: a noun retired later is judged the day its row lands.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.registry import _ADAPTER_REGISTRY
from reveal.cli.invocation import COMMANDS, RETIREMENTS


def _retired_nouns():
    """Every noun with its own ``scheme:`` or ``subcommand:`` row."""
    return {key.partition(':')[2] for key in RETIREMENTS if key.startswith(('scheme:', 'subcommand:'))}


def _named_after(answer_type, nouns):
    return sorted(noun for noun in nouns if answer_type == noun or answer_type.startswith(f'{noun}_'))


def _live_schemes():
    _ADAPTER_REGISTRY.load_all()
    return sorted(set(_ADAPTER_REGISTRY) - _retired_nouns())


def test_the_retired_nouns_are_read_from_the_table():
    """Positive control: an empty or wrong set would pass every case below."""
    retired = _retired_nouns()
    assert {'stats', 'classify', 'testability'} <= retired
    assert not retired & {'metrics', 'patches', 'calls', 'imports', 'overview'}
    assert _named_after('stats_summary', retired) == ['stats']
    assert _named_after('metrics_summary', retired) == []


@pytest.mark.parametrize('scheme', _live_schemes())
def test_no_declared_answer_is_named_after_a_retired_noun(scheme):
    schema = _ADAPTER_REGISTRY[scheme].get_schema() or {}
    declared = [entry['type'] for entry in schema.get('output_types', []) if isinstance(entry.get('type'), str)]
    declared += [entry['output_type'] for entry in schema.get('example_queries', []) if entry.get('output_type')]
    named = {name: _named_after(name, _retired_nouns()) for name in declared}
    assert not {name: nouns for name, nouns in named.items() if nouns}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'proj'
    (root / 'tests').mkdir(parents=True)
    (root / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    (root / 'tests' / 'test_app.py').write_text(
        "from unittest.mock import patch\n\n\n@patch('app.main')\ndef test_main(fake):\n    assert fake\n", encoding='utf-8')
    return root


@pytest.mark.parametrize('words,expected', [
    (('metrics', ''), 'metrics_summary'),
    (('metrics', 'app.py'), 'metrics_file'),
    (('metrics', '', '--view', 'hotspots'), 'metrics_summary'),
    (('metrics', '', '--view', 'provenance'), 'metrics_provenance'),
    (('metrics', 'app.py', '--view', 'provenance'), 'metrics_provenance'),
    (('patches', '', '--view', 'pressure'), 'patches_pressure'),
])
def test_the_answers_carry_the_noun_that_gives_them(project, words, expected):
    noun, target, *flags = words
    assert noun in COMMANDS
    result = run(noun, str(project / target), *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['type'] == expected


def test_a_refusal_names_the_answer_by_its_new_name(project):
    result = run('metrics', str(project / 'app.py'), '--limit', '1')
    assert result.returncode == 2
    assert 'not read by this answer (metrics_file' in result.stderr, result.stderr
