"""An option a command's help lists is one that some answer of the command takes (BACK-3503).

``reveal overview --help`` listed ``--no-git`` and ``--tests``, and ``reveal health --help`` listed ``--verbose`` and
``--no-breadcrumbs``: each exits 2 on every request. Generated from every parser and every declared noun: each option the
help shows is given a valid value beside each answer of its command, and at least one answer must take it.
"""
import argparse
import re
import shlex

import pytest

from conftest import _run_reveal_in
from option_cells import options, samples, takes_value
from test_check_and_health_options_back3243 import CHECK, HEALTH, LISTED, tree as checked_tree  # noqa: F401
from test_every_option_is_read_or_refused_back3191 import ANSWERS, VALUES, tree as path_tree  # noqa: F401
from test_self_consistency_back2654 import (FORMS, NOUNS, _CLAUDE_RESOURCES, _NAMED_VALUES, _answer_requests, _spec,
                                            harness, sheets_workbook)  # noqa: F401

from reveal.cli.invocation import COMMANDS
from reveal.cli.parser import create_argument_parser
from reveal.cli.routing.declared import create_declared_parser
from reveal.cli.routing.formats import show_subcommand_formats
from reveal.main import _subcommand_formats

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]

# They write files, the clipboard, a log or the configuration, or read a list; each is tested where it is an answer.
EFFECTS = {'copy', 'perf', 'disable_breadcrumbs', 'stdin', 'output', 'format'}
NOTED = r'--(?:max-items|max-snippet-chars|breadcrumbs)\b'  # taken by an answer with nothing for them to shape (BACK-2744)
# dev and offline write files or download, and every option each declares is read (O1 inventory of BACK-3191).
WRITING = {'dev', 'offline'}
# Answers a noun's default requests do not reach, each a resource of its own.
RESOURCES = {
    'claude': [f'claude://{resource}' for resource in (*_CLAUDE_RESOURCES, 'session/infernal-earth-0118/messages')],
    'codex': ['codex://019e5cc5', 'codex://019e5cc5/exchanges'],
    'help': ['help://search', 'help://rules'], 'markdown': ['reveal markdown proj'], 'imports': ['reveal imports proj --importers'],
}
VIEWS = [['a.py', 'f', '--view', view] for view in ('flow', 'effects')]
URIS = [['claude://'], ['env://'], ['sqlite://proj/app.db', '--view=health'], ['ssl://127.0.0.1:1', '--check'], ['ssl://nginx://proj/*.conf', '--check']]
NAMES = {'ref': 'v1', 'base_path': 'claude-wide'}  # things of the fixture that no example can know


def _listed(parser):
    """(spelling, action) of each option the parser's help shows."""
    return [(spelling, action) for spelling, action in options(parser)
            if action.help is not argparse.SUPPRESS and action.dest not in EFFECTS]


def _refusal(base, given, run):
    """Why *base* refuses the option in each way it can be *given*, or None when it takes one or gives it itself."""
    if any(word.partition('=')[0] == given[0][0].partition('=')[0] for word in base):
        return None
    said = None
    for words in given:
        said = run([*base, *words] if words[0].startswith('-') else words)
        if said is None:
            return None
    return said


def _never_taken(listed, bases, run, given):
    """{option: the last refusal} of each listed option that every answer refuses, and how many are listed."""
    never = {}
    for spelling, action in listed:
        said = None
        for base in bases:
            said = _refusal(base, given(spelling, action), run)
            if said is None:
                break
        else:
            never[spelling] = said
    return never, len(listed)


def _shown_words(action):
    """The words the help offers for an option with a closed set of them; none for any other."""
    if isinstance(action.metavar, str) and action.metavar.startswith('{'):
        return action.metavar.strip('{}').split(',')
    return [str(word) for word in action.choices or () if word]


def _words_never_taken(offered, bases, run, given):
    """{(option, word): the last refusal} of each word the help offers that every answer refuses, and how many it offers."""
    never, count = {}, 0
    for spelling, action in offered:
        for word in _shown_words(action):
            refusal, *_ = _never_taken([(spelling, action)], bases, run, lambda spelling, action: given(spelling, action, word))
            never.update({(spelling, word): said for said in refusal.values()})
            count += 1
    return never, count


def _with_words(parser):
    """(spelling, action) of each option the help shows a closed set of words for, ``--format`` included."""
    return [(spelling, action) for spelling, action in options(parser) if action.help is not argparse.SUPPRESS and _shown_words(action)]


def _runner(folder, stdin=None):
    def run(words):
        done = _run_reveal_in(folder, *words, stdin=stdin)
        return done.stderr.strip().split('\n')[-1][:160] if done.returncode == 2 else None
    return run


def _harness_runner(harness):
    """As ``_runner``, on the recipe fixture. An operations check exits 2 for its verdict too, with its answer on stdout."""
    def run(words):
        code, out, err, _ = harness.run_subcommand(*words)
        return err.strip().split('\n')[-1][:200] if (code == 2 and not out.strip()) or (
            'has no effect' in err and not re.search(NOTED, err)) else None
    return run


def _one_value(spelling, action):
    return [[spelling, VALUES.get(action.dest) or samples(action)[0]] if takes_value(action) else [spelling]]


def _named(parser):
    """The options ``reveal --help`` shows: each listed one, and those a collapsed group's digest names."""
    digests = ' '.join(group.description or '' for group in parser._action_groups)
    named = set(re.findall(r'(?<![\w-])--[a-z][\w-]*', digests))
    return _listed(parser) + [(spelling, action) for spelling, action in options(parser)
                              if spelling in named and action.help is argparse.SUPPRESS and action.dest not in EFFECTS]


def test_the_main_help(path_tree, harness):  # noqa: F811
    """A path's answers, and resources': ``--since``, ``--until`` and ``--fail-on`` are a URI's, some options a host's."""
    (harness.root / 'proj' / 'site.conf').write_text('server { listen 443 ssl; server_name 127.0.0.1; }\n', encoding='utf-8')
    never, listed = _never_taken(_named(create_argument_parser('test', full_help=False)), [*URIS, *VIEWS, *ANSWERS.values()],
                                 _main_runner(path_tree, harness), _one_value)
    assert never == {} and listed > 30


def _main_runner(path_tree, harness):  # noqa: F811
    on_paths, on_resources = _runner(path_tree), _harness_runner(harness)
    return lambda words: (on_resources if words[:2] in [uri[:2] for uri in URIS] or [words[0]] in URIS else on_paths)(words)


def test_every_word_the_main_help_offers(path_tree, harness):  # noqa: F811
    """``--fail-on {none,findings,low,medium,high}``: a path refuses each, a URI takes ``none``, and ``sqlite://``
    ``findings``."""
    never, offered = _words_never_taken(_with_words(create_argument_parser('test')), [*URIS, *VIEWS, *ANSWERS.values()],
                                        _main_runner(path_tree, harness), lambda spelling, action, word: [[spelling, word]])
    assert never == {} and offered >= 4


@pytest.mark.parametrize('command,answers', [('check', CHECK), ('health', HEALTH)], ids=('check', 'health'))
def test_every_word_the_help_of_check_and_health_offers(checked_tree, command, answers):  # noqa: F811
    """``reveal health --help`` offered ``--fail-on low``, ``medium`` and ``high``, which every target refuses."""
    parser = COMMANDS[command].load()[0]
    show_subcommand_formats(parser, _subcommand_formats(command))  # as the command's own --help does
    never, offered = _words_never_taken(_with_words(parser), [[command, *words] for words in answers.values()],
                                        _runner(checked_tree, LISTED[command]), lambda spelling, action, word: [[spelling, word]])
    assert never == {} and offered >= 4


@pytest.mark.parametrize('command,answers', [('check', CHECK), ('health', HEALTH)], ids=('check', 'health'))
def test_the_help_of_check_and_health(checked_tree, command, answers):  # noqa: F811
    bases = [[command, *words] for words in answers.values()] + ([['health', 'ssl://127.0.0.1:1']] if command == 'health' else [])
    never, listed = _never_taken(_listed(COMMANDS[command].load()[0]), bases, _runner(checked_tree, LISTED[command]), _one_value)
    assert never == {} and listed >= 6


def _noun_words(noun):
    """How an option of *noun* is given: with a value of its declaration's, and as each of its examples shows it: with
    the options that go with it, or a whole request."""
    def given(spelling, action):
        spec = _spec(noun, spelling.lstrip('-')) or _spec(noun, action.dest)
        if spec is None:
            return [[spelling, NAMES.get(action.dest) or samples(action)[0]] if takes_value(action) else [spelling]]
        name = NAMES.get(spec.name) or (None if spec.choices else _NAMED_VALUES.get(spec.name))
        value = name or (str(spec.choices[0]) if spec.choices else
                         {'integer': '2', 'number': '2', 'boolean': 'on'}.get(spec.type, samples(action)[0]))
        shown = [shlex.split(example.removeprefix('reveal ')) for example in spec.examples if example.startswith(('--', 'reveal '))]
        return [[spelling, value] if takes_value(action) else [spelling],
                *(words for words in shown if not name and any(word.partition('=')[0] in action.option_strings for word in words))]
    return given


@pytest.mark.parametrize('noun', [noun for noun in NOUNS if FORMS[noun] and noun != 'reveal'])
def test_the_help_of_a_noun(harness, noun):  # noqa: F811
    bases = [argv for name, _, _, argv in _answer_requests() if name == noun]
    bases += [shlex.split(request.removeprefix('reveal ')) for request in RESOURCES.get(noun, [])]
    never, listed = _never_taken(_listed(create_declared_parser(noun)), bases, _harness_runner(harness), _noun_words(noun))
    assert never == {} and listed


@pytest.mark.parametrize('noun', [noun for noun in NOUNS if FORMS[noun] and noun != 'reveal'])
def test_every_word_the_help_of_a_noun_offers(harness, noun):  # noqa: F811
    bases = [argv for name, _, _, argv in _answer_requests() if name == noun]
    bases += [shlex.split(request.removeprefix('reveal ')) for request in RESOURCES.get(noun, [])]

    def given(spelling, action, word):
        spec = _spec(noun, spelling.lstrip('-')) or _spec(noun, action.dest)
        shown = [shlex.split(example.removeprefix('reveal ')) for example in (spec.examples if spec else ())
                 if example.startswith(('--', 'reveal '))]
        return [[spelling, word], *(words for words in shown if word in words or f'{spelling}={word}' in words)]
    never, offered = _words_never_taken(_with_words(create_declared_parser(noun)), bases, _harness_runner(harness), given)
    assert never == {} and offered


def test_every_command_is_tested_here():
    assert set(COMMANDS) - {'check', 'health', *WRITING} <= {noun for noun in NOUNS if FORMS[noun]}
