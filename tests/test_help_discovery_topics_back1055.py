"""The discovery flags D22 folds each have a help:// topic that gives the same answer (BACK-1055 H6)."""
import json
import os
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


def _text(*args):
    done = _reveal(*args)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _json(*args):
    return json.loads(_text(*args, '--format', 'json'))


@pytest.mark.until_cut
@pytest.mark.parametrize('flag, topic', [
    (['--explain', 'B001'], 'help://rules/B001'),
    (['--explain', 'C901'], 'help://rules/C901'),
    (['--profiles'], 'help://profiles'),
    (['--language-info', 'python'], 'help://languages/python'),
    (['--language-info', '.rs'], 'help://languages/.rs'),
    (['--help-all'], 'help://flags'),
])
def test_the_topic_prints_what_the_flag_prints(flag, topic):
    assert _text(topic) == _text(*flag)


def test_a_rule_topic_carries_the_rule_as_data():
    answer = _json('help://rules/C901')
    assert answer['type'] == 'help_rule'
    assert answer['rule']['code'] == 'C901'
    assert answer['rule']['severity'] and answer['rule']['description']
    assert isinstance(answer['rule']['thresholds'], dict)


def test_the_profiles_topic_carries_the_profiles_as_data():
    from reveal.rules.profiles import list_profiles
    answer = _json('help://profiles')
    assert answer['type'] == 'help_profiles'
    assert answer['profiles'] == list_profiles()


@pytest.mark.until_cut
def test_the_capabilities_topic_answers_both_inspection_flags():
    topic = f'help://capabilities/{_SOURCE}'
    flag = json.loads(_text(_SOURCE, '--capabilities'))
    flag.pop('meta', None)  # the flag's retirement note
    assert _json(topic)['capabilities'] == flag
    assert _text(topic).startswith(_text(_SOURCE, '--explain-file'))


def test_the_capabilities_topic_takes_an_absolute_path():
    absolute = (_ROOT / _SOURCE).as_posix()
    assert _json(f'help://capabilities/{absolute}')['capabilities']['file'] == absolute


@pytest.mark.parametrize('topic, said', [
    ('help://rules/ZZZ999', 'ZZZ999'),
    ('help://languages/klingon', 'klingon'),
    ('help://capabilities/no/such/file.py', 'no/such/file.py'),
    ('help://capabilities/', 'help://capabilities/PATH'),
])
def test_a_topic_that_names_nothing_is_an_invalid_request(topic, said):
    done = _reveal(topic)
    assert done.returncode == 2, done.stdout
    assert said in done.stderr + done.stdout


def test_the_schema_topic_lists_every_built_in_schema_from_the_schema_files():
    from reveal.schemas.frontmatter import list_schemas, load_schema
    answer = _json('help://schema')
    assert [row['name'] for row in answer['schemas']] == sorted(list_schemas())
    page = _text('help://schema')
    for name in list_schemas():
        required = load_schema(name).get('required_fields', [])
        row = next(line for line in page.splitlines() if line.startswith(f'| **{name}** |'))
        assert all(f'`{field}`' in row for field in required)
    assert '<!-- builtin-schemas -->' not in page
    assert '<!-- builtin-schemas -->' not in _text('help://schema/full')


@pytest.mark.parametrize('topic', ['profiles', 'flags'])
def test_the_new_topics_are_offered_for_a_near_miss(topic):
    done = _reveal(f'help://{topic[:-1]}')
    assert done.returncode == 2
    assert topic in done.stderr
