"""Each discovery flag D22 folds keeps its answer, notes its help:// replacement, and the replacement holds the
same data (BACK-1055 H7).

The folded flags retire at the cut, so every test that runs one is checked until the cut; the help:// topics that
replace them carry the lasting assertions, with members established by running them (BACK-2938)."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SOURCE = 'reveal/version.py'


def _reveal(*args):
    env = dict(os.environ, PYTHONPATH=str(_ROOT), REVEAL_NO_UPDATE_CHECK='1')
    return subprocess.run([sys.executable, '-m', 'reveal', *args], cwd=str(_ROOT), env=env, capture_output=True,
                          text=True, encoding='utf-8', timeout=180)


def _ok(*args):
    done = _reveal(*args)
    assert done.returncode == 0, done.stderr
    return done


def _json(*args):
    return json.loads(_ok(*args, '--format', 'json').stdout)


def _notes(done):
    return [line for line in done.stderr.splitlines() if line.startswith('note: ')]


@pytest.mark.until_cut
@pytest.mark.parametrize('argv, replacement', [
    (['--adapters'], 'reveal help://adapters'),
    (['--discover'], 'reveal help://schemas/all'),
    (['--languages'], 'reveal help://languages'),
    (['--list-supported'], 'reveal help://languages'),
    (['-l'], 'reveal help://languages'),
    (['--language-info', 'python'], 'reveal help://languages/LANG'),
    (['--rules'], 'reveal help://rules'),
    (['--explain', 'B001'], 'reveal help://rules/CODE'),
    (['--profiles'], 'reveal help://profiles'),
    (['--schema'], 'reveal help://output'),
    (['--list-schemas'], 'reveal help://schema'),
    ([_SOURCE, '--explain-file'], 'reveal help://capabilities/PATH'),
    ([_SOURCE, '--capabilities'], 'reveal help://capabilities/PATH'),
    (['--help-all'], 'reveal help://flags'),
    (['--rules', '--all'], 'reveal help://rules --where internal=true'),
    (['--adapters', '--all'], 'reveal help://adapters --where internal=true'),
    (['--discover', '--all'], 'reveal help://schemas/reveal'),
    ([_SOURCE, '--format', 'typed'], '--typed --format json'),
    ([_SOURCE, '--format=typed'], '--typed --format json'),
])
def test_the_flag_still_answers_and_notes_its_replacement(argv, replacement):
    done = _ok(*argv)
    assert done.stdout.strip()
    said = done.stderr + done.stdout
    assert said.count('is deprecated and works until 1.0') == 1, done.stderr
    assert replacement in said


@pytest.mark.until_cut
@pytest.mark.parametrize('argv', [
    ['--rules'], ['--rules', '--all'], ['--adapters'], ['--discover'], ['--languages'], [_SOURCE, '--capabilities'],
])
def test_a_json_answer_stays_one_document(argv):
    done = _ok(*argv, '--format', 'json')
    json.loads(done.stdout)
    assert 'is deprecated' in done.stdout + done.stderr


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
    assert typed['type'] == 'python' and typed['tree'] and typed['meta']['warnings'] == []


@pytest.mark.until_cut
def test_typed_format_answers_as_typed_json():
    done = _ok(_SOURCE, '--format', 'typed')
    old = json.loads(done.stdout)
    assert [w['field'] for w in old['meta']['warnings']] == ['flag:--format=typed'] and not _notes(done)
    old['meta']['warnings'] = []
    assert _json(_SOURCE, '--typed') == old


CORE_ADAPTERS = {'ast', 'calls', 'claude', 'git', 'help', 'imports', 'json', 'markdown', 'metrics', 'sqlite'}


def test_the_adapter_topics_list_the_same_adapters():
    listing, full = _json('help://adapters'), _json('help://schemas/all')
    assert set(listing['adapters']) == set(full['adapters']) and CORE_ADAPTERS <= set(listing['adapters'])
    assert 'reveal' not in listing['adapters']


@pytest.mark.until_cut
def test_adapters_data_is_in_the_adapter_topics():
    flag, listing, full = _json('--adapters'), _json('help://adapters'), _json('help://schemas/all')
    assert set(listing['adapters']) == set(flag['adapters']) == set(full['adapters'])
    assert full['adapters'] == flag['adapters']


@pytest.mark.until_cut
def test_discover_data_is_in_the_schema_topic():
    assert _json('help://schemas/all')['adapters'] == _json('--discover')['adapters']


def test_the_internal_adapter_is_found_by_where():
    assert set(_json('help://adapters', '--where', 'internal=true')['adapters']) == {'reveal'}
    assert _json('help://schemas/reveal')['adapter'] == 'reveal'


@pytest.mark.until_cut
def test_the_internal_adapter_that_all_added_is_found_by_where():
    added = set(_json('--adapters', '--all')['adapters']) - set(_json('--adapters')['adapters'])
    assert added
    assert set(_json('help://adapters', '--where', 'internal=true')['adapters']) == added
    assert _json('help://schemas/reveal')['adapter'] == 'reveal'


def test_the_languages_topic_lists_python():
    topic = _json('help://languages')
    python = [row for row in topic['explicit'] if row['name'] == 'Python']
    assert [row['extensions'] for row in python] == [['.py', '.pyi']] and topic['fallback']


@pytest.mark.until_cut
def test_languages_data_is_in_the_languages_topic():
    flag, topic = _json('--languages'), _json('help://languages')
    assert topic['explicit'] == flag['explicit']
    assert topic['fallback'] == flag['fallback']


@pytest.mark.until_cut
def test_every_supported_extension_is_in_the_languages_topic():
    listed = {line.split()[-1] for line in _ok('--list-supported').stdout.splitlines()
              if line.startswith('  ') and line.split() and line.split()[-1].startswith('.') and ':' not in line}
    topic = _json('help://languages')
    known = {ext for row in topic['explicit'] + topic['fallback'] for ext in row['extensions']}
    assert listed and listed <= known


def _by_code(rows):
    return {row['code']: row for row in rows}


def _rules(*args):
    return _by_code(row for rows in _json('help://rules', *args)['categories'].values() for row in rows)


def test_the_rules_topic_counts_its_rules():
    rules = _rules()
    assert 'B001' in rules and len(rules) == _json('help://rules')['rule_count']


@pytest.mark.until_cut
def test_rules_data_is_in_the_rules_topic():
    assert _rules() == _by_code(_json('--rules')['rules'])


def test_the_internal_rules_are_found_by_where():
    public, internal = _rules(), _rules('--where', 'internal=true')
    assert 'V001' in internal and not set(internal) & set(public)
    assert _json('help://rules', '--where', 'internal=true')['rule_count'] == len(internal)
    assert _rules('--where', 'internal=false') == public


@pytest.mark.until_cut
def test_the_internal_rules_that_all_added_are_found_by_where():
    public = {row['code'] for row in _json('--rules')['rules']}
    both = _by_code(_json('--rules', '--all')['rules'])
    internal = _rules('--where', 'internal=true')
    assert internal and set(internal) == set(both) - public
    assert internal == {code: both[code] for code in internal}
    assert _json('help://rules', '--where', 'internal=true')['rule_count'] == len(internal)
    assert _rules('--where', 'internal=false') == _rules()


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


@pytest.mark.until_cut
def test_every_schema_name_is_in_the_schema_topic():
    names = [row['name'] for row in _json('help://schema')['schemas']]
    listed = _ok('--list-schemas').stdout
    assert all(f'\n  {name}\n' in listed for name in names)
    assert f'Total: {len(names)} schemas' in listed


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
