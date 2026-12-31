"""Each discovery flag D22 folds keeps its answer, notes its help:// replacement, and the replacement holds the
same data (BACK-1055 H7).

The folded flags are refused; the help:// topics that
replace them carry the assertions, with members established by running them (BACK-2938)."""
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_in

_ROOT = Path(__file__).resolve().parent.parent
_SOURCE = 'reveal/version.py'


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch):
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')


def _reveal(*args):
    return _run_reveal_in(_ROOT, *args)


def _ok(*args):
    done = _reveal(*args)
    assert done.returncode == 0, done.stderr
    return done


def _json(*args):
    return json.loads(_ok(*args, '--format', 'json').stdout)


@pytest.mark.parametrize('topic', [
    'help://adapters', 'help://schemas/all', 'help://languages', 'help://languages/python', 'help://rules',
    'help://rules/B001', 'help://profiles', 'help://output', 'help://schema', f'help://capabilities/{_SOURCE}',
    'help://flags',
])
def test_the_replacement_says_no_note(topic):
    assert 'is deprecated' not in _ok(topic).stderr


def test_the_bare_command_says_no_note():
    assert 'is deprecated' not in _ok().stderr


def test_typed_answers_typed_json():
    typed = _json(_SOURCE, '--typed')
    assert typed['type'] == 'typed_structure' and typed['tree'] and typed['meta']['warnings'] == []


CORE_ADAPTERS = {'ast', 'calls', 'claude', 'git', 'help', 'imports', 'json', 'markdown', 'metrics', 'sqlite'}


def test_the_adapter_topics_list_the_same_adapters():
    listing, full = _json('help://adapters'), _json('help://schemas/all')
    assert set(listing['adapters']) == set(full['adapters']) and CORE_ADAPTERS <= set(listing['adapters'])
    assert 'reveal' not in listing['adapters']


def test_the_internal_adapter_is_found_by_where():
    """A process of its own: another test of this one may have registered an internal adapter (``demo``)."""
    done = subprocess.run([sys.executable, '-m', 'reveal', 'help://adapters', '--where', 'internal=true', '--format', 'json'],
                          cwd=_ROOT, capture_output=True, text=True, encoding='utf-8', timeout=180)
    assert done.returncode == 0, done.stderr
    assert set(json.loads(done.stdout)['adapters']) == {'reveal'}
    assert _json('help://schemas/reveal')['adapter'] == 'reveal'


def test_the_languages_topic_lists_python():
    topic = _json('help://languages')
    python = [row for row in topic['explicit'] if row['name'] == 'Python']
    assert [row['extensions'] for row in python] == [['.py', '.pyi']] and topic['fallback']


def _by_code(rows):
    return {row['code']: row for row in rows}


def _rules(*args):
    return _by_code(row for rows in _json('help://rules', *args)['categories'].values() for row in rows)


def test_the_rules_topic_counts_its_rules():
    rules = _rules()
    assert 'B001' in rules and len(rules) == _json('help://rules')['rule_count']


def test_the_internal_rules_are_found_by_where():
    public, internal = _rules(), _rules('--where', 'internal=true')
    assert 'V001' in internal and not set(internal) & set(public)
    assert _json('help://rules', '--where', 'internal=true')['rule_count'] == len(internal)
    assert _rules('--where', 'internal=false') == public


@pytest.mark.parametrize('argv, said', [
    (['help://rules', '--where', 'severity=high'], 'internal'),
    (['help://rules', '--where', 'internal=maybe'], 'internal'),
    (['help://profiles', '--where', 'internal=true'], "'where' is not read by this answer"),
])
def test_where_refuses_what_it_does_not_filter(argv, said):
    done = _reveal(*argv)
    assert done.returncode == 2, done.stdout
    assert said in done.stderr


def test_the_schema_topic_names_the_front_matter_schemas():
    names = [row['name'] for row in _json('help://schema')['schemas']]
    assert {'hugo', 'jekyll', 'mkdocs', 'obsidian', 'session'} <= set(names)


def test_the_output_topic_names_every_required_field_the_schema_flag_names():
    from reveal.reveal_types import CONTRACT_VERSION
    page = _ok('help://output/full').stdout
    for field in ('contract_version', 'type', 'source', 'source_type'):
        assert field in page
    assert CONTRACT_VERSION in page


def test_the_folded_flags_leave_the_help_listing():
    listing = _ok('--help').stdout
    for flag in ('--adapters', '--discover', '--languages', '--list-supported', '--language-info', '--rules',
                 '--explain', '--profiles', '--schema', '--list-schemas', '--explain-file', '--capabilities',
                 '--help-all'):
        assert not any(line.strip().startswith((flag + ' ', flag + ',')) or line.strip() == flag
                       for line in listing.splitlines()), flag


def test_each_replacement_command_runs():
    from reveal.cli.invocation import RETIREMENTS, discovery_retirement_keys
    for key in discovery_retirement_keys():
        words = shlex.split(RETIREMENTS[key].replacement.partition(' (')[0].split(' and ')[0])
        if words[0] != 'reveal':
            continue
        words = [w.replace('PATH', _SOURCE).replace('LANG', 'python').replace('CODE', 'B001') for w in words[1:]]
        assert _reveal(*words).returncode == 0, key
