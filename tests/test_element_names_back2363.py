"""Mechanical nav names preserve complete answers, modes and source spans."""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run, invalid_request_document
from test_conformance_matrix import EXPECTED, EXTENSIONS

pytestmark = pytest.mark.conformance
NAMES = {'deps': 'inputs', 'mutations': 'outputs', 'writes': 'outputs', 'calls': 'callsites'}
CURRENT = ('inputs', 'outputs', 'callsites')


def cases():
    for language in [*sorted(EXPECTED), 'tsx']:
        if language == 'tsx':
            path = Path('tests/fixtures/smoke/tsx/sample.tsx')
            element, selected = 'processOrder', '13-13'
        else:
            path = Path('tests/fixtures/conformance') / language / ('sample.' + EXTENSIONS[language])
            element = EXPECTED[language]['entry_function']
            selected = EXPECTED[language]['mutations_probe']['range']
        for new in CURRENT:
            for mode, positionals, extra in [
                ('named', [element], []), ('range', [':' + selected], []), ('flat', [], []),
                ('selected', [element], [selected] if new == 'callsites' else ['--range', selected]),
            ]:
                yield pytest.param(path, new, positionals, extra, id=f'{language}-{new}-{mode}')


@pytest.mark.parametrize('path,new,positionals,extra', list(cases()))
def test_current_names_answer_every_mode_with_no_note(path, new, positionals, extra):
    canonical = run(path.as_posix(), *positionals, '--' + new, *extra, '--format', 'json')
    assert canonical.returncode == 0, canonical.stderr
    answer = json.loads(canonical.stdout)
    assert answer['meta']['view'] == new
    assert not answer['meta'].get('warnings') and 'deprecated' not in canonical.stderr


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'sample.py'
    path.write_text('def extract(value):\n    total = len(value)\n'
                    '    answer = transform(total, outside)\n    return answer\n', encoding='utf-8')
    return path.as_posix()


def test_inputs_keep_candidate_and_builtin_distinction(source):
    response = run(source, 'extract', '--inputs', '--format', 'json')
    assert response.returncode == 0
    findings = json.loads(response.stdout)['findings']
    assert {'kind': 'builtin', 'var': 'len', 'line': 2, 'first_write_line': None} in findings
    assert {'kind': 'input', 'var': 'outside', 'line': 3, 'first_write_line': None} in findings


def test_outputs_are_range_hazards_and_callsites_keep_optional_range(source):
    whole = run(source, 'extract', '--outputs', '--format', 'json')
    assert whole.returncode == 0 and json.loads(whole.stdout)['findings'] == []
    ranged = run(source, ':2-2', '--outputs', '--format', 'json')
    assert ranged.returncode == 0
    assert json.loads(ranged.stdout)['findings'] == [
        {'kind': 'output', 'var': 'total', 'line': 2, 'next_read_line': 3}]
    calls = run(source, 'extract', '--callsites', '3-3', '--format', 'json')
    assert calls.returncode == 0
    result = json.loads(calls.stdout)
    assert (result['meta']['line_start'], result['meta']['line_end']) == (3, 3)
    assert len(result['findings']) == 1 and result['findings'][0]['line'] == 3


def test_provenance_records_the_current_spelling(source, monkeypatch):
    import shlex

    # Other workers may change the shared checkout's Git state between requests.
    monkeypatch.chdir(Path(source).parent)
    args = [source, 'extract', '--inputs', '--provenance', '--format', 'json']
    current = run(*args)
    assert current.returncode == 0
    answer = json.loads(current.stdout)
    assert answer['execution']['repo'] is None
    assert answer['execution']['command'] == shlex.join(['reveal', *args])
    assert not answer['meta'].get('warnings')


def test_callsites_equals_range(source):
    current = run(source, 'extract', '--callsites=3-3', '--format', 'json')
    assert current.returncode == 0
    answer = json.loads(current.stdout)
    assert (answer['meta']['line_start'], answer['meta']['line_end']) == (3, 3)
    assert len(answer['findings']) == 1 and answer['findings'][0]['line'] == 3


@pytest.mark.parametrize('abbreviation,old', [('mutation', 'mutations'), ('writ', 'writes')])
def test_abbreviated_retired_flags_are_unknown_options(source, abbreviation, old, monkeypatch):
    """An abbreviation cannot bypass a retired flag's note or cut: it is no spelling of the flag at all (BACK-2705), so
    it exits 2 as an unknown option at every retirement stage."""
    from reveal.cli.invocation import RETIREMENTS, Retirement

    key = 'flag:--' + old
    entry = RETIREMENTS[key]
    for stage in ('note', 'error'):
        monkeypatch.setitem(RETIREMENTS, key, Retirement(entry.old, entry.replacement, stage))
        rejected = run(source, 'extract', '--' + abbreviation)
        assert rejected.returncode == 2 and rejected.stdout == ''
        assert f'unrecognized arguments: --{abbreviation}' in rejected.stderr
    assert run(source, 'extract', '--outputs').returncode == 0


@pytest.mark.expects_refusal
@pytest.mark.parametrize('old', list(NAMES))
def test_cut_stage_is_two_naming_the_current_name(source, old, monkeypatch):
    from reveal.cli.invocation import RETIREMENTS, Retirement

    key = 'flag:--' + old
    entry = RETIREMENTS[key]
    monkeypatch.setitem(RETIREMENTS, key, Retirement(entry.old, entry.replacement, 'error'))
    rejected = run(source, 'extract', '--' + old, '--format', 'json')
    assert rejected.returncode == 2
    assert (invalid_request_document(rejected) or {}).get('error') == RETIREMENTS[key].text  # BACK-2627 item 3
    assert RETIREMENTS[key].text in rejected.stderr  # the patched, error-stage row's wording
    assert run(source, 'extract', '--' + NAMES[old]).returncode == 0


NON_FUNCTION = {
    'reveal/docs/guides/NAV_GUIDE.md': 'Code navigation analysis does not apply to markdown files',
    'tests/fixtures/formats/sql/sample.sql': 'Code navigation analysis is unavailable for sql (structure-only)',
    'tests/fixtures/formats/hcl/sample.tf': 'Code navigation analysis is unavailable for hcl (structure-only)',
    'tests/fixtures/formats/powershell/sample.ps1':
        'Code navigation analysis is unavailable for powershell (structure-only)',
}


@pytest.mark.parametrize('path', list(NON_FUNCTION))
@pytest.mark.parametrize('new', CURRENT)
def test_non_function_resources_refuse_the_element_names(path, new):
    """The answer each name gives on a resource without functions: one refusal, the invalid-request document naming
    why (established by running each, 2026-12-14)."""
    response = run(path, ':1-5', '--' + new, '--format', 'json')
    assert response.returncode == 2
    document = invalid_request_document(response)  # BACK-2756
    assert document is not None and document['error'].startswith(NON_FUNCTION[path]), document
    assert NON_FUNCTION[path] in response.stderr


def test_actual_sdk_nav_names_and_request_isolation(source, tmp_path):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text

    async def scenario(session):
        for new in CURRENT:
            canonical = await session.call_tool('reveal_nav', {'path': source, 'element': 'extract', 'flag': new})
            assert not canonical.is_error and 'deprecated' not in _text(canonical)
        ranged = await session.call_tool('reveal_nav', {
            'path': source, 'element': 'extract', 'flag': 'callsites', 'flag_value': '3-3'})
        assert not ranged.is_error and 'transform' in _text(ranged) and 'len(' not in _text(ranged)
        assert not (await session.call_tool('reveal_nav', {
            'path': source, 'element': ':2-2', 'flag': 'outputs'})).is_error
        literal = await session.call_tool('reveal_nav', {
            'path': source, 'element': 'extract', 'flag': 'varflow', 'flag_value': '--writes'})
        # A value is never a spelling: no retirement note. It names a variable the element lacks, which is a
        # target that matches nothing (plan rule 9, BACK-2627 E1), so the request is an error naming it.
        assert literal.is_error and 'deprecated' not in _text(literal) and "'--writes'" in _text(literal)

    _run(tmp_path, scenario)


def test_actual_sdk_cut_stage_is_an_authored_error(source, tmp_path):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text
    code = '''
from reveal import mcp_server
from reveal.cli.invocation import RETIREMENTS, Retirement
row = RETIREMENTS['flag:--deps']
RETIREMENTS['flag:--deps'] = Retirement(row.old, row.replacement, 'error')
mcp_server.main()
'''

    async def scenario(session):
        old = await session.call_tool('reveal_nav', {'path': source, 'element': 'extract', 'flag': 'deps'})
        assert old.is_error and '--deps was removed; use --inputs.' in _text(old)  # the server runs this row at the error stage
        current = await session.call_tool('reveal_nav', {'path': source, 'element': 'extract', 'flag': 'inputs'})
        assert not current.is_error and 'deprecated' not in _text(current)

    _run(tmp_path, scenario, code)
