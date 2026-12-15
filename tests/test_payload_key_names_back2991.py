"""BACK-2991 (Scott 2026-12-15): payload keys of declared nouns are frozen names at 1.0 (additions in a minor, renames
only in 2.0), so none may be a leftover the freeze would lock in.

Checked on every answer of the contract harness plus the answers that carried the six found leftovers, at the levels
where they lived: the top-level payload, ``meta`` and the reserved ``query`` dict. A key fails when it

- starts with ``_`` (``_meta`` beside the envelope's ``meta``, ``_builtins_hidden``), or
- is a word the same noun retired as a spelling of one of its options (calls ``top`` for ``--limit``, pack ``since``
  for ``--against``, patches ``query.group`` for ``--view``).

Deeper rows are data-keyed (file names, symbol names) and are not field names, so they are not walked.
"""
import pytest

from reveal.cli.invocation import COMMANDS
from reveal.cli.routing.declared import declared_adapter_class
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
KNOWN_LEFTOVERS = {
    'claude': 'BACK-2996: claude answers carry _display (the renderer\'s head/tail/range/max-snippet-chars) in JSON',
    'claude://': 'BACK-2996: claude answers carry _display (the renderer\'s head/tail/range/max-snippet-chars) in JSON',
}
# A retired option word that is the right field name for what the key holds, with the reason.
ALLOWED = {
    ('calls', 'target'): "the name the request asked about, the word imports --importers and markdown --backlinks use; "
                         "only the flag --target retired (for --callers)",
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
