"""Typed effects controls cross direct, registered SDK and actual stdio boundaries.

Since BACK-2627 X13 reveal_nav runs the CLI's command line: ``view='effects'`` is the CLI's ``--view effects`` and the
typed controls are the CLI's flags, judged by the CLI; each answer equals ``reveal_run`` over that command line (D21).
``flag='effects'`` is the CLI's legacy ``--effects`` (its answer with its row's note) until the cut; with ``--in-loops``
its ``--depth`` is the view's ``--nesting-depth``."""
import asyncio

import pytest

pytest.importorskip('mcp')
from mcp.types import CallToolRequestParams

from test_effects_activation_back2461 import project
from test_mcp_expected_errors_back1992 import _run as _stdio, _text

pytestmark = [pytest.mark.mcp, pytest.mark.component]

CASES = [({}, ()), ({'mode': 'ordinary'}, ()), ({'mode': 'loops'}, ('--in-loops',)),
         ({'mode': 'state'}, ('--state',)), ({'transitive': True}, ('--transitive',)),
         ({'transitive': True, 'depth': 1}, ('--transitive', '--depth', '1')),
         ({'mode': 'loops', 'nesting_depth': 8}, ('--in-loops', '--nesting-depth', '8'))]
# The same requests on the legacy --effects flag, whose --depth with --in-loops is the nesting depth.
LEGACY_CASES = [*CASES[:-1], ({'mode': 'loops', 'depth': 8}, ('--in-loops', '--depth', '8'))]
INVALID = [{'mode': 'unknown'}, {'mode': 'loops', 'transitive': True},
           {'mode': 'state', 'depth': 2}, {'depth': 2},
           *({'transitive': True, 'depth': value} for value in (0, -1, 6, True, '2', 2.0)),
           *({'transitive': value} for value in ('false', 'yes', 1, 0)),
           {'mode': 'loops,state'}, {'mode': ['loops', 'state']}]
# A flag smuggled in flag_value: refused beside the legacy flag='effects' ("effects takes no flag_value").
FLAG_VALUE_ONLY = {'flag_value': '--transitive'}


def _arguments(project, controls):
    return {'path': str(project), 'element': 'entry', 'view': 'effects', **controls}


def _legacy_arguments(project, controls):
    return {'path': str(project), 'element': 'entry', 'flag': 'effects', **controls}


def _cli(project, *flags, element='entry'):
    """``reveal PROJECT ENTRY FLAGS`` through the MCP transport's command-line tool."""
    from reveal.mcp_server import reveal_run
    return reveal_run(['--format', 'text', *flags, '--', str(project), element])


def _sdk(arguments):
    from reveal.mcp_server import mcp

    async def call():
        return await mcp._handle_call_tool(None, CallToolRequestParams(name='reveal_nav', arguments=arguments))
    return asyncio.run(call())


@pytest.mark.parametrize('controls,flags', CASES)
def test_direct_and_registered_sdk_match_cli_text(project, controls, flags):
    from reveal.mcp_server import _ToolFailure, reveal_nav

    expected = _cli(project, '--view', 'effects', *flags)
    assert not isinstance(expected, _ToolFailure) and 'deprecated' not in expected, expected
    direct = reveal_nav(**_arguments(project, controls))
    assert direct == expected
    answer = _sdk(_arguments(project, controls))
    assert not answer.is_error, _text(answer)
    assert _text(answer) == expected


@pytest.mark.until_cut
@pytest.mark.parametrize('controls,flags', LEGACY_CASES)
def test_legacy_effects_flag_matches_cli_text(project, controls, flags):
    from reveal.mcp_server import reveal_nav

    expected = _cli(project, '--effects', *flags)
    assert expected.count('deprecated') == 1, expected  # the legacy --effects row's note, as on the CLI
    direct = reveal_nav(**_legacy_arguments(project, controls))
    assert direct == expected
    answer = _sdk(_legacy_arguments(project, controls))
    assert not answer.is_error, _text(answer)
    assert _text(answer) == expected


@pytest.mark.parametrize('arguments', [_arguments, pytest.param(_legacy_arguments, marks=pytest.mark.until_cut)])
@pytest.mark.parametrize('controls', INVALID)
def test_invalid_typed_requests_are_authored_sdk_errors(project, controls, arguments):
    answer = _sdk(arguments(project, controls))
    assert answer.is_error, _text(answer)
    assert 'Traceback' not in _text(answer) and 'internal error' not in _text(answer).lower()


@pytest.mark.parametrize('arguments', [
    pytest.param(_arguments, marks=pytest.mark.xfail(strict=True, reason=(
        'BACK-2938 finding: with no flag, reveal_nav drops flag_value unread (_nav_words) and answers exit 0'))),
    pytest.param(_legacy_arguments, marks=pytest.mark.until_cut)])
def test_a_flag_value_without_a_flag_that_reads_it_is_refused(project, arguments):
    answer = _sdk(arguments(project, FLAG_VALUE_ONLY))
    assert answer.is_error, _text(answer)
    assert 'Traceback' not in _text(answer) and 'internal error' not in _text(answer).lower()


@pytest.mark.parametrize('controls,flags', [({'mode': 'ordinary'}, ()), ({'transitive': True}, ('--transitive',)),
                                            ({'depth': 1}, ('--depth', '1')), ({'mode': 'loops'}, ('--in-loops',))])
def test_controls_on_other_flags_are_the_clis(project, controls, flags):
    """The CLI judges a control on another view: boundary reads --transitive, refuses --depth without it and
    --in-loops (an effects switch); ordinary is no switch at all."""
    from reveal.mcp_server import _ToolFailure

    expected = _cli(project, '--view', 'boundary', *flags)
    answer = _sdk({**_arguments(project, controls), 'view': 'boundary'})
    assert answer.is_error == isinstance(expected, _ToolFailure), _text(answer)
    assert expected.removeprefix('[reveal error: ').removesuffix(']') in _text(answer)


@pytest.mark.parametrize('controls', [{'depth': True}, {'depth': '2'}, {'depth': 2.0}, {'transitive': 1}, {'transitive': 0}, {'transitive': 'false'}, {'mode': ['loops', 'state']}])
def test_direct_calls_also_validate_exact_types(project, controls):
    from reveal.mcp_server import reveal_nav

    result = reveal_nav(**_arguments(project, controls))
    assert '[reveal error:' in result


def test_mcp_invocation_records_only_controls_actually_supplied(project, monkeypatch):
    """The recorded invocation is the command line the tool ran: the supplied controls only, each its CLI flag."""
    from reveal.mcp_server import reveal_nav
    from reveal.cli.invocation import current_invocation
    import reveal.cli.routing.file as file_route

    real_handle = file_route.handle_file
    invocations = []

    def handle(*args, **kwargs):
        invocations.append(current_invocation().argv)
        return real_handle(*args, **kwargs)

    monkeypatch.setattr(file_route, 'handle_file', handle)
    for controls, flags in CASES:
        result = reveal_nav(**_arguments(project, controls))
        assert '[reveal error:' not in result
        spelled = ' '.join(flags).replace('--depth ', '--depth=').replace('--nesting-depth ', '--nesting-depth=').split()
        switch = [word for word in spelled if word in ('--in-loops', '--state')]  # mode's switch is spelled first
        words = [*switch, '--view=effects', *(word for word in spelled if word not in switch)]
        assert invocations[-1] == ('--format', 'text', *words, '--', str(project), 'entry')


@pytest.mark.until_cut
def test_mcp_invocation_records_the_legacy_effects_flag(project, monkeypatch):
    from reveal.mcp_server import reveal_nav
    from reveal.cli.invocation import current_invocation
    import reveal.cli.routing.file as file_route

    real_handle = file_route.handle_file
    invocations = []

    def handle(*args, **kwargs):
        invocations.append(current_invocation().argv)
        return real_handle(*args, **kwargs)

    monkeypatch.setattr(file_route, 'handle_file', handle)
    for controls, flags in LEGACY_CASES:
        result = reveal_nav(**_legacy_arguments(project, controls))
        assert '[reveal error:' not in result
        spelled = ' '.join(flags).replace('--depth ', '--depth=').split()
        assert invocations[-1] == ('--format', 'text', '--effects', *spelled, '--', str(project), 'entry')


@pytest.mark.until_cut
def test_legacy_mcp_defaults_keep_answer_and_add_only_correction(project):
    from reveal.mcp_server import reveal_nav

    for old, mode in [('sideeffects', 'ordinary'), ('fanout', 'loops'), ('statewrites', 'state')]:
        old_text = reveal_nav(str(project), 'entry', old)
        new_text = reveal_nav(str(project), 'entry', view='effects', mode=mode)
        assert old_text.startswith(new_text.rstrip())
        assert old_text.count('deprecated') == 1
        registered = _sdk({'path': str(project), 'element': 'entry', 'flag': old})
        assert not registered.is_error and _text(registered).rstrip() == old_text.rstrip()


def test_stdio_valid_modes_strict_errors_and_sibling_recovery(tmp_path, project):
    async def scenario(session):
        for controls, flags in CASES:
            answer = await session.call_tool('reveal_nav', _arguments(project, controls))
            assert not answer.is_error, _text(answer)
            assert _text(answer) == _cli(project, '--view', 'effects', *flags)
            assert 'deprecated' not in _text(answer)
        for controls in INVALID:
            answer = await session.call_tool('reveal_nav', _arguments(project, controls))
            assert answer.is_error, (controls, _text(answer))
        other = await session.call_tool('reveal_nav', {**_arguments(project, {'depth': 1}), 'view': 'boundary'})
        assert other.is_error
        recovered = await session.call_tool('reveal_nav', _arguments(project, {}))
        assert not recovered.is_error
        line = await session.call_tool('reveal_nav', {**_arguments(project, {}), 'element': ':6-10'})
        assert not line.is_error
        unrelated = await session.call_tool('reveal_nav', {'path': str(project), 'element': 'entry', 'flag': 'varflow', 'flag_value': 'items'})
        assert not unrelated.is_error and 'deprecated' not in _text(unrelated)
    _stdio(tmp_path, scenario)


@pytest.mark.until_cut
def test_stdio_legacy_flags_keep_their_answers_and_notes(tmp_path, project):
    async def scenario(session):
        legacy = await session.call_tool('reveal_nav', {'path': str(project), 'element': 'entry', 'flag': 'sideeffects'})
        assert not legacy.is_error and _text(legacy).count('deprecated') == 1
        for controls, flags in LEGACY_CASES:
            answer = await session.call_tool('reveal_nav', _legacy_arguments(project, controls))
            assert not answer.is_error, _text(answer)
            assert _text(answer) == _cli(project, '--effects', *flags)  # the --effects row's note included
        for controls in [*INVALID, FLAG_VALUE_ONLY]:
            answer = await session.call_tool('reveal_nav', _legacy_arguments(project, controls))
            assert answer.is_error, (controls, _text(answer))
        other = await session.call_tool('reveal_nav', {**_legacy_arguments(project, {'depth': 1}), 'flag': 'boundary'})
        assert other.is_error
        recovered = await session.call_tool('reveal_nav', _legacy_arguments(project, {}))
        assert not recovered.is_error
        line = await session.call_tool('reveal_nav', {**_legacy_arguments(project, {}), 'element': ':6-10'})
        assert not line.is_error
        unrelated = await session.call_tool('reveal_nav', {'path': str(project), 'element': 'entry', 'flag': 'varflow', 'flag_value': 'items'})
        assert not unrelated.is_error and 'deprecated' not in _text(unrelated)
    _stdio(tmp_path, scenario)


def test_registered_schema_preserves_positional_fields_and_adds_typed_controls():
    from reveal.mcp_server import mcp

    tools = asyncio.run(mcp.list_tools())
    tool = next(tool for tool in tools if tool.name == 'reveal_nav')
    schema = tool.input_schema
    assert schema['required'] == ['path', 'element']  # flag is optional since the view is typed (BACK-2627 X13)
    properties = schema['properties']
    assert properties['flag']['default'] == properties['flag_value']['default'] == ''
    assert properties['mode']['default'] is None
    assert properties['mode']['anyOf'] == [{'enum': ['ordinary', 'loops', 'state'], 'type': 'string'}, {'type': 'null'}]
    assert properties['transitive']['type'] == 'boolean' and properties['transitive']['default'] is False
    assert properties['depth']['default'] is None
    assert properties['depth']['anyOf'] == [{'type': 'integer'}, {'type': 'null'}]


def test_registered_effects_rejects_directory_as_authored_request_error(project):
    answer = _sdk({**_arguments(project, {}), 'path': str(project.parent)})
    assert answer.is_error and 'element views read one file' in _text(answer)  # the resource refusal (BACK-2627 E13)
