"""Ignored-input evidence belongs in the JSON answer, before MCP transports it."""
import json
from contextlib import closing
import sqlite3
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import pytest

from conftest import without_request_note_lines, without_request_notes
from reveal.main import main
from reveal.cli.defaults import _default_args
from reveal.cli.routing.ledger import FlagLedger
from reveal.utils.json_utils import print_json_result
from reveal.utils.query_parser import parse_query_params, warn_unknown_query_params
from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.mcp, pytest.mark.component]


@pytest.fixture
def resources(tmp_path):
    (tmp_path / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'object.json').write_text('{"value": 1}', encoding='utf-8')
    database = tmp_path / 'data.db'
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute('CREATE TABLE items (id INTEGER)')
    return tmp_path


def _cli(uri, *options):
    out, err = StringIO(), StringIO()
    code = 0
    with redirect_stdout(out), redirect_stderr(err):
        try:
            main(['reveal', uri, *options])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def _ignored(answer, field):
    warnings = answer.get('meta', {}).get('warnings', [])
    return [warning for warning in warnings
            if field in warning.get('fields', []) and warning.get('type') in
            ('unknown_query_param', 'unused_query_param', 'unused_flag')]


def test_cli_json_and_text_preserve_unknown_and_unused_inputs(resources):
    # BACK-2654 rule 3: calls, a declared noun, rejects the unknown control (exit 2 naming its controls) in both formats.
    for fmt in ('json', 'text'):
        code, out, err = _cli('calls', str(resources), '--callees', 'main', '--detail', 'full', '--bogus', '1',
                              '--format', fmt)
        assert code == 2 and "unsupported control '--bogus'; supported controls: --callers, --callees, --depth" in err, (
            fmt, err)
    # JSON: the where filter is a control only the data (an object) leaves unread: the one shared warning, in the JSON
    # and in the text answer (BACK-2656, Q2).
    json_uri = f'json://{resources / "object.json"}'
    code, out, err = _cli(json_uri, '--where', 'bogus=1', '--format', 'json')
    assert code == 0 and not err, err
    assert [(w['type'], w['fields']) for w in json.loads(out)['meta']['warnings']] == [('control_unread_by_data', ['where'])]
    code, out, err = _cli(json_uri, '--where', 'bogus=1', '--format', 'text')
    assert code == 0 and "'where' has no effect on this data" in out and 'bogus' not in err, (out, err)
    # sqlite is declared since BACK-2626: each of these inputs is refused by name. help:// and reveal:// are declared
    # since BACK-2767; nginx:// prints its own query warning on stderr.
    for uri, field, options in (
        (f'sqlite://{resources / "data.db"}?bogus=1', 'bogus', ()),
        (f'sqlite://{resources / "data.db"}?limit=1', 'limit', ()),
        (f'sqlite://{resources / "data.db"}', '--depth', ('--depth', '4')),
    ):
        code, out, err = _cli(uri, '--format', 'json', *options)
        assert code == 2 and f"unsupported control '{field}'; supported controls: --view" in err, (uri, err)
    # reveal:// (declared, no controls): --depth is refused (BACK-2983); --select without --check is an input it does not
    # read, which the ledger discloses once, in the JSON answer, or on stderr in text.
    target = 'reveal://'
    code, out, err = _cli(target, '--format', 'json', '--depth', '4')
    assert code == 2 and "unsupported control '--depth'; supported controls: (none)" in err, err
    code, out, err = _cli(target, '--format', 'json', '--select', 'B001')
    assert code == 0, err
    answer = json.loads(out)
    assert len(_ignored(answer, '--select')) == 1, answer
    assert '--select' not in err and 'has no effect' not in err, err
    code, out, err = _cli(target, '--format', 'text', '--select', 'B001')
    assert code == 0 and out
    assert '--select' in err and 'has no effect' in err, err


@pytest.mark.until_cut
def test_retiring_nouns_preserve_unknown_and_unused_inputs(resources):
    """trace:// (declared) rejects the unknown key; depends:// (undeclared until its cut) discloses each ignored input
    in the JSON answer, never on stderr, and on stderr in text."""
    for fmt in ('json', 'text'):
        code, out, err = _cli(f'trace://{resources}?from=main&bogus=1', '--format', fmt)
        assert code == 2 and "unsupported control 'bogus'; supported controls: --from, --depth" in err, (fmt, err)
    json_uri = f'json://{resources / "object.json"}?bogus=1'
    code, out, err = _cli(json_uri, '--format', 'json')
    assert code == 0 and not err, err
    assert [(w['type'], w['fields']) for w in without_request_notes(json.loads(out))['meta']['warnings']] == [('control_unread_by_data',
                                                                                        ['where'])]
    code, out, err = _cli(json_uri, '--format', 'text')
    assert code == 0 and "'where' (bogus=1) has no effect on this data" in out and 'bogus' not in without_request_note_lines(err), (out, err)  # BACK-2716
    for uri, field, options in (
        (f'depends://{resources}?bogus=1', 'bogus', ()),
        (f'depends://{resources}?limit=1', 'limit', ()),
        (f'depends://{resources}', '--depth', ('--depth', '4')),
    ):
        code, out, err = _cli(uri, '--format', 'json', *options)
        assert code == 0, (uri, err)
        answer = json.loads(out)
        assert len(_ignored(answer, field)) == 1, (uri, answer)
        assert field not in err and 'has no effect' not in err, (uri, err)
        code, out, err = _cli(uri, '--format', 'text', *options)
        assert code == 0 and out
        assert field in err and ('ignored' in err or 'has no effect' in err)


def test_json_writer_uses_live_accounting_without_mutation_or_context_leaks():
    ledger = FlagLedger(_default_args(format='json'))
    args = ledger.track(_default_args(format='json'))
    result = {'type': 'probe', 'meta': {'warnings': [{'type': 'existing', 'message': 'keep me'}]}}
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        with ledger.dispatching('probe?used=1&bogus=1&unread=1', 'probe'):
            params = parse_query_params('used=1&bogus=1&unread=1')
            params.get('used')
            warn_unknown_query_params(params, {'used', 'unread'}, adapter='probe')
            # The normal renderer chooses the format before calling the JSON writer.
            assert args.format == 'json'
            print_json_result(result)
        ledger.report('probe')
    answer = json.loads(out.getvalue())
    assert not err.getvalue()
    assert not _ignored(answer, 'used')
    assert len(_ignored(answer, 'bogus')) == len(_ignored(answer, 'unread')) == 1
    assert len(result['meta']['warnings']) == 1  # no mutation of the producer's answer
    clean = StringIO()
    print_json_result(result, file=clean)
    assert not _ignored(json.loads(clean.getvalue()), 'bogus')


def test_json_dispatch_without_shared_writer_keeps_deferred_warning_fallback():
    ledger = FlagLedger(_default_args(format='json'))
    err = StringIO()
    with redirect_stderr(err):
        with ledger.dispatching('probe?bogus=1', 'probe'):
            params = parse_query_params('bogus=1')
            warn_unknown_query_params(params, (), adapter='probe')
        ledger.report('probe')
    assert err.getvalue().count('Unknown query param') == 1


def test_text_primary_keeps_warning_and_json_artifact_has_the_same_fact(resources):
    artifact = resources / 'answer.json'
    code, out, err = _cli('reveal://', '--select', 'B001', '--format', 'text', '--output', f'json={artifact}')
    assert code == 0 and out and '--select' in err
    assert len(_ignored(json.loads(artifact.read_text(encoding='utf-8')), '--select')) == 1
    assert _cli('reveal://', '--depth', '4', '--format', 'text')[0] == 2  # refused now (BACK-2983)


@pytest.mark.until_cut
def test_text_primary_keeps_a_query_key_warning_and_json_artifact_has_the_same_fact(resources):
    """depends:// (undeclared until its cut) discloses an unknown URI key."""
    artifact = resources / 'answer.json'
    code, out, err = _cli(f'depends://{resources}?bogus=1', '--format', 'text', '--output', f'json={artifact}')
    assert code == 0 and out and 'bogus' in err
    assert len(_ignored(json.loads(artifact.read_text(encoding='utf-8')), 'bogus')) == 1


def test_nested_and_failed_dispatches_restore_outer_warning_context():
    outer = FlagLedger(_default_args(format='json'))
    inner = FlagLedger(_default_args(format='json'))
    with outer.dispatching('probe?outer=1', 'probe'):
        with pytest.raises(ValueError, match='stop'):
            with inner.dispatching('probe?inner=1', 'probe'):
                raise ValueError('stop')
        out = StringIO()
        print_json_result({'type': 'probe'}, file=out)
        answer = json.loads(out.getvalue())
        assert len(_ignored(answer, 'outer')) == 1
        assert not _ignored(answer, 'inner')
    out = StringIO()
    print_json_result({'type': 'probe'}, file=out)
    assert not _ignored(json.loads(out.getvalue()), 'outer')


def test_sdk_provenance_keeps_one_json_value_and_diagnostics_without_leaking(resources):
    root = str(resources)
    provenance = ('--format', 'json', '--provenance')

    async def scenario(session):
        # BACK-2654 rule 3: calls rejects the unknown control.
        for entry in ('main', 'absent'):
            rejected = await session.call_tool('reveal_run', {'args': [
                'calls', root, '--callees', entry, '--detail', 'full', '--bogus', '1', *provenance]})
            assert rejected.is_error and "unsupported control '--bogus'" in _text(rejected), _text(rejected)
        refused = await session.call_tool('reveal_run', {'args': ['reveal://', '--depth', '4', *provenance]})
        assert refused.is_error and "unsupported control '--depth'" in _text(refused), _text(refused)  # BACK-2983
        for args, warning in (([f'json://{resources / "object.json"}', '--where', 'bogus=1'], ('control_unread_by_data', ['where'])),
                              (['reveal://', '--select', 'B001'], None)):  # reads no --select without --check: disclosed
            result = await session.call_tool('reveal_run', {'args': [*args, *provenance]})
            assert not result.is_error, _text(result)
            answer = json.loads(_text(result))
            if warning:  # JSON: the data leaves the where filter unread (BACK-2656, Q2)
                assert [(w['type'], w['fields']) for w in answer['meta']['warnings']] == [warning], answer
            else:
                assert len(_ignored(answer, '--select')) == 1, answer
            assert answer['execution']['command']
        # Text names the rejected input too. A later clean JSON answer has no stale warning.
        text = await session.call_tool('reveal_run', {'args': ['calls', root, '--callees', 'main', '--detail', 'full',
                                                               '--bogus', '1']})
        assert text.is_error and 'bogus' in _text(text)
        clean = await session.call_tool('reveal_run', {'args': ['calls', root, '--callees', 'main', '--detail', 'full',
                                                                *provenance]})
        assert not clean.is_error, _text(clean)
        assert not _ignored(json.loads(_text(clean)), 'bogus')
        sibling = await session.call_tool('reveal_run', {'args': ['calls', root, '--callees', 'main', '--detail', 'full']})
        assert not sibling.is_error and 'bogus' not in _text(sibling)

    _run(resources, scenario)


@pytest.mark.until_cut
def test_sdk_retiring_tools_keep_one_json_value_and_diagnostics_without_leaking(resources):
    async def scenario(session):
        # BACK-2654 rule 3: trace rejects the unknown key (it used to answer with it disclosed as ignored).
        for uri in (f'trace://{resources}?from=main&bogus=1', f'trace://{resources}?from=absent&bogus=1'):
            rejected = await session.call_tool('reveal_query', {'uri': uri, 'provenance': True})
            assert rejected.is_error and "unsupported control 'bogus'" in _text(rejected), _text(rejected)
        for uri, warning in ((f'json://{resources / "object.json"}?bogus=1', ('control_unread_by_data', ['where'])),
                             (f'depends://{resources}?bogus=1', None)):  # undeclared: the key is disclosed as ignored
            result = await session.call_tool('reveal_query', {'uri': uri, 'provenance': True})
            assert not result.is_error, _text(result)
            answer = json.loads(_text(result))
            if warning:  # JSON: the data leaves the where filter unread (BACK-2656, Q2)
                assert [(w['type'], w['fields']) for w in without_request_notes(answer)['meta']['warnings']] == [warning], answer  # BACK-2716
            else:
                assert len(_ignored(answer, 'bogus')) == 1, answer
            assert answer['execution']['command']
        # Text names the rejected input too. A later clean JSON answer has no stale warning.
        text = await session.call_tool('reveal_query', {'uri': f'trace://{resources}?from=main&bogus=1'})
        assert text.is_error and 'bogus' in _text(text)
        clean = await session.call_tool('reveal_query', {
            'uri': f'trace://{resources}?from=main', 'provenance': True})
        assert not clean.is_error
        assert not _ignored(json.loads(_text(clean)), 'bogus')
        sibling = await session.call_tool('reveal_trace', {'path': str(resources), 'entry_point': 'main'})
        assert not sibling.is_error and 'bogus' not in _text(sibling)

    _run(resources, scenario)
