"""``help://rules --format json`` names the commands to run next ``next_steps``, as ``help://quick`` and the other nouns do
(BACK-3390). It was ``next``."""
import json

from conftest import _run_reveal_direct


def test_the_rule_catalog_says_next_steps():
    for request in (['help://rules'], ['help://rules', '--where', 'internal=true']):
        answer = json.loads(_run_reveal_direct(*request, '--format', 'json').stdout)
        assert answer['type'] == 'help_rules' and 'next' not in answer
        assert answer['next_steps'] and all(step.startswith('reveal ') for step in answer['next_steps'])


def test_its_text_still_prints_them():
    """The control."""
    printed = _run_reveal_direct('help://rules').stdout.partition('## Next')[2]
    assert [line.split('-> ')[1] for line in printed.splitlines() if '-> ' in line] == ['reveal help://schemas/index', 'reveal help://quick']
