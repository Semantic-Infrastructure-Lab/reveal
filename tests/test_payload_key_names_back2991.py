"""BACK-2991 (Scott 2026-12-15): payload keys of declared nouns are frozen names at 1.0 (additions in a minor, renames
only in 2.0), so none may be a leftover the freeze would lock in.

Checked on every answer of the contract harness plus the answers that carried the six found leftovers, at the levels
where they lived: the top-level payload, ``meta`` and the reserved ``query`` dict. A key fails when it

- starts with ``_`` (``_meta`` beside the envelope's ``meta``, ``_builtins_hidden``), or
- is a word the same noun retired as a spelling of one of its options (calls ``top`` for ``--limit``, pack ``since``
  for ``--against``, patches ``query.group`` for ``--view``).

Deeper rows are data-keyed (file names, symbol names) and are not field names, so their keys are not checked.

The words a row's ``kind`` holds are frozen names too (BACK-3501: ``--inputs`` rows said ``dep`` for the retired
``--deps``, ``--outputs`` rows ``mutation`` for ``--mutations``). So every ``kind`` value, at any depth, of the same
answers, of the file reads and of every element view, is held to RETIREMENTS: it may not be the singular or plural of a
flag that was renamed to another word.
"""
import json
import re
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import declared_adapter_class
from test_element_view_words_back3501 import ELEMENT_REQUESTS, SOURCE, request_words
from test_element_views_back2627 import LANGUAGES, target
from test_output_contract_compliance import FIXTURE_REQUESTS, _noun, _request, harness  # noqa: F401  (harness is a fixture)

ENVELOPE = {'contract_version', 'type', 'source', 'source_type', 'meta', 'metadata', 'query', 'next_steps', 'status',
            'issues', 'error', 'scope'}
# The answers that carried a leftover when this guard was written (BACK-2991), beside the harness's defaults.
KEY_REQUESTS = {
    'calls-ranking': ['calls', 'proj', '--sort=-callers', '--limit', '2'],
    'calls-callees-plain': ['calls', 'proj', '--callees', 'main'],
    'pack-against': ['pack', 'proj', '--against', 'HEAD'],
    'markdown-links': ['markdown', 'proj', '--view', 'links'],
    'markdown-match': ['markdown', 'proj', '--match', 'helper'],
    'git-ownership': ['git', 'proj/app.py', '--view', 'ownership'],
}
REQUESTS = {**FIXTURE_REQUESTS, **KEY_REQUESTS}
# Found by this guard and not fixed with it: strict xfails, so the fix makes the case pass and this entry is deleted.
KNOWN_LEFTOVERS: dict = {}
# A retired option word that is the right field name for what the key holds, with the reason.
ALLOWED = {
    ('calls', 'target'): "the name the request asked about, the word imports --importers and markdown --backlinks use; "
                         "only the flag --target retired (for --callers)",
}

# A ``kind`` value that is also a retired flag's word and is the right name for what the row is, with the reason.
ALLOWED_KINDS = {
    'write': "a variable event of --varflow and --keys (read, write): what the line does to the variable; the flag "
             "--writes was an alias of --outputs",
    'return': "a site of --view exits (return, raise, break): the statement's own keyword; the flag --returns is --view exits",
}


def _normal(word):
    return word.replace('-', '_')


def retired_words(noun):
    """The words *noun* retired as spellings of its options: legacy names and aliases that are a different word from
    the option's own name. A legacy spelling of ``view`` counts only when it carried its own value (``?group=MODE``),
    not when it was a bare selector naming a view (json ``?keys``, markdown ``--lint``): a view's name is a fine key."""
    spec = COMMANDS.get(noun)
    if spec is None or not spec.declared_adapter:
        return set()
    words = set()
    for param in declared_adapter_class(noun).PARAM_SPECS:
        legacies = [legacy for legacy in (param.legacy or ())
                    if param.name != 'view' or (not legacy.first and legacy.flag_value is None)]
        spellings = [legacy.name for legacy in legacies] + list(param.aliases or ())
        words |= {_normal(word) for word in spellings if word and _normal(word) != _normal(param.name)}
    return words


def leftover_keys(noun, payload):
    """(path, why) for each leftover key name in *payload*, an answer of *noun*."""
    retired = retired_words(noun)
    levels = [('', payload)] + [(f'{key}.', payload.get(key)) for key in ('meta', 'query')]
    found = []
    for prefix, level in levels:
        if not isinstance(level, dict):
            continue
        for key in level:
            if not isinstance(key, str) or (not prefix and key in ENVELOPE):
                continue
            if key.startswith('_'):
                found.append((prefix + key, 'starts with _'))
            elif _normal(key) in retired and (noun, key) not in ALLOWED:
                found.append((prefix + key, f'a word {noun} retired as an option spelling'))
    return found


@pytest.mark.parametrize('label', [pytest.param(label, marks=[pytest.mark.xfail(strict=True, reason=KNOWN_LEFTOVERS[label])]
                                                  if label in KNOWN_LEFTOVERS else []) for label in sorted(REQUESTS)])
def test_no_payload_key_is_a_leftover(harness, label):  # noqa: F811
    argv = _request(harness, label, REQUESTS)
    code, payload, _ = harness.answer(argv)
    assert isinstance(payload, dict), f'{label}: exit {code}, no JSON answer'
    assert not leftover_keys(_noun(argv), payload), leftover_keys(_noun(argv), payload)


@pytest.mark.parametrize('noun,payload,expected', [
    ('surface', {'_meta': {'known_limits': []}}, ['_meta']),
    ('calls', {'top': 3, 'target': 'x'}, ['top']),
    ('pack', {'since': 'main', 'meta': {'since': 'main'}}, ['since', 'meta.since']),
    ('patches', {'query': {'group': 'target'}}, ['query.group']),
    ('calls', {'_builtins_hidden': 2}, ['_builtins_hidden']),
    ('patches', {'tests': ['t']}, ['tests']),
])
def test_the_check_bites_on_each_leftover_it_was_written_for(noun, payload, expected):
    """Negative control: each leftover, as it was, fails the check."""
    assert [path for path, _ in leftover_keys(noun, payload)] == expected


def test_each_allowed_word_is_still_a_retired_word():
    """An exception that no longer matches a retired word is dead: delete it."""
    assert all(word in retired_words(noun) for noun, word in ALLOWED)


# -- the words of ``kind`` ---------------------------------------------------------------------------------------------

def _singular(word):
    return _normal(word.lower()).removesuffix('s')


def retired_kinds(noun=None):
    """The singular of every flag RETIREMENTS renamed to another word: the main parser's, and *noun*'s own. A row whose
    replacement still says the word (``--effects``: ``--view effects``) retired the spelling, not the word."""
    words = retired_words(noun)
    for key, entry in RETIREMENTS.items():
        spelled = re.fullmatch(rf'flag:(?:{re.escape(str(noun))}\.)?--([a-z-]+)', key)
        if spelled and spelled[1] not in re.findall(r'[a-z][a-z-]*', entry.replacement):
            words.add(spelled[1])
    return {_singular(word) for word in words}


def _kinds(value, path=''):
    """(path, value) of every string under a ``kind`` key, at any depth."""
    if isinstance(value, dict):
        if isinstance(value.get('kind'), str):
            yield f'{path}.kind'.lstrip('.'), value['kind']
        for key, item in value.items():
            yield from _kinds(item, f'{path}.{key}')
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _kinds(item, f'{path}[{index}]')


def leftover_kinds(payload, noun=None):
    """(path, value) for each ``kind`` in *payload* that is a word its command line retired."""
    retired = retired_kinds(noun) - set(ALLOWED_KINDS)
    return [(path, kind) for path, kind in _kinds(payload) if _singular(kind) in retired]


def _read(*argv):
    """The JSON document of a file read or an element view."""
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('label', sorted(REQUESTS))
def test_no_kind_is_a_retired_word(harness, label):  # noqa: F811
    argv = _request(harness, label, REQUESTS)
    assert not leftover_kinds(harness.answer(argv)[1], _noun(argv))


@pytest.mark.parametrize('label', sorted(REQUESTS))
def test_every_kind_is_lower_case(harness, label):  # noqa: F811
    """One case for a word that scripts compare (BACK-3390); the element views have their own test."""
    kinds = {kind for _, kind in _kinds(harness.answer(_request(harness, label, REQUESTS))[1])}
    assert kinds == {kind.lower() for kind in kinds}


@pytest.mark.parametrize('answer', sorted(ELEMENT_REQUESTS))
def test_no_kind_of_an_element_view_is_a_retired_word(tmp_path, answer):
    path = tmp_path / 'store.py'
    path.write_text(SOURCE, encoding='utf-8')
    element, controls, _ = ELEMENT_REQUESTS[answer]
    assert not leftover_kinds(_read(path.as_posix(), element, *request_words(controls)))


@pytest.mark.parametrize('language', LANGUAGES)
def test_no_kind_of_a_file_read_is_a_retired_word(language):
    """The outline, an element, and the two row lists that said a retired word, in every fixture language."""
    path, element, selected, _, _ = target(language)
    path = (Path(__file__).resolve().parent.parent / path).as_posix()
    for request in ([], [element], [element, '--inputs'], [':' + selected, '--outputs']):
        assert not leftover_kinds(_read(path, *request)), request


@pytest.mark.parametrize('payload,expected', [
    ({'findings': [{'kind': 'dep'}, {'kind': 'builtin'}]}, [('findings[0].kind', 'dep')]),
    ({'findings': [{'kind': 'mutation'}]}, [('findings[0].kind', 'mutation')]),
    ({'structure': {'rows': [{'kind': 'Calls'}]}}, [('structure.rows[0].kind', 'Calls')]),
    ({'findings': [{'kind': 'input'}, {'kind': 'output'}, {'kind': 'write'}, {'kind': 'file'}]}, []),
])
def test_the_kind_check_bites_on_the_words_it_was_written_for(payload, expected):
    assert leftover_kinds(payload) == expected


def test_each_allowed_kind_is_still_a_retired_word():
    assert set(ALLOWED_KINDS) <= retired_kinds()
