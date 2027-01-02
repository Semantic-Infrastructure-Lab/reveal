"""BACK-3579: a schema page prints each example as the whole command, so two different examples are two command lines.

``help://schemas/git`` printed ten of its fourteen as the bare resource: ``reveal git://src/app.py`` stood for the
history, three blames, the ownership and the timeline, and the options were in a JSON key the text page never showed.
"""
import json
from collections import defaultdict

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.base import list_supported_schemes
from reveal.cli.invocation import RETIREMENTS, refused_noun_row

pytestmark = pytest.mark.component


def _page(scheme, *options):
    run = _run_reveal_direct(f'help://schemas/{scheme}/full', *options)
    assert run.returncode == 0, run.stderr
    return run.stdout


def _printed_examples(page):
    """``(command line, description)`` of each example the text page prints."""
    section = page.split('## Example Queries\n', 1)[1].split('\n\n', 1)[0].split('\n')
    return [(line.strip(), after.strip()[len('-> '):]) for line, after in zip(section, section[1:])
            if after.strip().startswith('-> ')]


def _two_meanings(examples):
    """The command lines listed under more than one description."""
    described = defaultdict(set)
    for command, description in examples:
        described[command].add(description)
    return {command: sorted(texts) for command, texts in described.items() if len(texts) > 1}


SCHEMES = [scheme for scheme in sorted(list_supported_schemes())
           if refused_noun_row(scheme) is None and f'scheme:{scheme}' not in RETIREMENTS]


@pytest.mark.parametrize('scheme', SCHEMES)
def test_no_schema_page_prints_one_command_for_two_examples(scheme):
    examples = _printed_examples(_page(scheme))
    assert len(examples) == len(json.loads(_page(scheme, '--format', 'json'))['example_queries']) > 0
    assert _two_meanings(examples) == {}


def test_git_examples_are_the_commands_their_descriptions_name():
    printed = dict((description, command) for command, description in _printed_examples(_page('git')))
    assert printed['File blame detailed (line-by-line)'] == 'reveal git://src/app.py --view blame --detail full'
    assert printed['File contents at tag'] == 'reveal git://src/app.py@v1.0 --detail raw'
    assert printed['File structure at tag'] == 'reveal git://src/app.py@v1.0'
    assert printed['Monthly commit/author counts for the whole repo'] == 'reveal git://. --view history --bucket month'


def test_the_check_sees_a_command_with_two_descriptions():
    page = '## Example Queries\n  reveal x://a\n    -> one\n    output_type: t\n  reveal x://a\n    -> two\n\n## Notes\n'
    assert _two_meanings(_printed_examples(page)) == {'reveal x://a': ['one', 'two']}
