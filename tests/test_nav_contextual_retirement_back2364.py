"""Contextual navigation corrections leave file and Markdown outlines live."""
from dataclasses import replace
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'work.py'
    path.write_text('def work(a):\n if a:\n  return 1\n return 2\n', encoding='utf-8')
    return path


FLOW = [('if_statement', 2), ('return_statement', 3), ('return_statement', 4)]
EXITS = [('RETURN', 3), ('RETURN', 4)]
# The current spelling of each view, with the answer it gives on `source`, established by running it.
CURRENT = {'flow': ('--view flow', 'flow', FLOW), 'if': ('--view flow --kind if', 'flow', FLOW[:1]),
           'loop': ('--view flow --kind loop', 'flow', []), 'try': ('--view flow --kind try', 'flow', []),
           'exits': ('--view exits', 'exits', EXITS)}


def _findings(answer):
    return [(f.get('type') or f.get('kind'), f.get('line_start', f.get('line'))) for f in answer['findings']]


@pytest.mark.parametrize('view', sorted(CURRENT))
def test_current_navigation_answers_its_view(source, view):
    spelling, flag, expected = CURRENT[view]
    run = _run_reveal_direct(source, 'work', *spelling.split(), '--format', 'json')
    assert run.returncode == 0, run.stderr
    answer = json.loads(run.stdout)
    assert (answer['meta']['flag'], _findings(answer)) == (flag, expected)
    assert [w for w in answer['meta']['warnings'] if w['type'] == 'retired_spelling'] == []


# An abbreviation (--outl, --ifm, --flowt) is an unknown option since BACK-2705 (tests/test_flag_abbreviation_back2705.py).
@pytest.mark.until_cut
@pytest.mark.parametrize('old,view,field', [
    ('--outline', 'flow', 'target:nav.outline'),
    ('--ifmap', 'if', 'flag:--ifmap'),
    ('--loopmap', 'loop', 'flag:--loopmap'),
    ('--catchmap', 'try', 'flag:--catchmap'),
    ('--returns', 'exits', 'flag:--returns'),
    ('--flowto', 'exits', 'flag:--flowto'),
])
def test_old_navigation_answers_canonically_and_corrects_once(source, old, view, field):
    old_run = _run_reveal_direct(source, 'work', old, '--format', 'json')
    new_run = _run_reveal_direct(source, 'work', *CURRENT[view][0].split(), '--format', 'json')
    old_answer, new_answer = json.loads(old_run.stdout), json.loads(new_run.stdout)
    assert old_run.returncode == new_run.returncode == 0
    assert old_answer['findings'] == new_answer['findings']
    assert old_answer['meta']['flag'] == new_answer['meta']['flag']
    warnings = old_answer['meta']['warnings']
    assert [w['field'] for w in warnings if w['type'] == 'retired_spelling'] == [field]
    assert old_run.stderr.count('deprecated') == 0  # the JSON carries the note (BACK-2659)
    if old == '--flowto':
        assert 'reachability verdict is retired' in [w for w in warnings if w['type'] == 'retired_spelling'][0]['message']
        assert 'BLOCKED' not in old_run.stdout


def test_outline_context_is_resolved_before_correction(source, tmp_path):
    doc = tmp_path / 'guide.md'
    doc.write_text('# Setup\n\n## Install\n\nUse it.\n', encoding='utf-8')
    for args in [(source, '--outline'), (doc, 'Setup', '--outline')]:
        run = _run_reveal_direct(*args)
        assert run.returncode == 0, run.stderr
        assert 'deprecated' not in run.stderr
    missing = _run_reveal_direct(source, 'absent', '--outline')
    assert missing.returncode == 2
    assert 'deprecated' not in missing.stderr


@pytest.mark.expects_refusal
def test_contextual_outline_error_stage_preserves_other_outline_domains(source, tmp_path, monkeypatch):
    from reveal.cli.invocation import RETIREMENTS
    key = 'target:nav.outline'
    monkeypatch.setitem(RETIREMENTS, key, replace(RETIREMENTS[key], stage='error'))
    rejected = _run_reveal_direct(source, 'work', '--outline')
    assert rejected.returncode == 2
    assert '--view flow' in rejected.stderr  # its replacement since BACK-2627
    assert rejected.stdout == ''
    assert _run_reveal_direct(source, '--outline').returncode == 0
    doc = tmp_path / 'guide.md'
    doc.write_text('# Setup\n\n## Install\n', encoding='utf-8')
    assert _run_reveal_direct(doc, 'Setup', '--outline').returncode == 0


def test_retirement_teaching_context_distinguishes_code_and_markdown():
    from scripts.check_retired_names import scan
    assert [key for _, key, _ in scan('reveal app.py work --outline')] == ['target:nav.outline']
    assert scan('reveal app.py --outline') == []
    assert scan('reveal guide.md Setup --outline') == []
    assert scan('reveal guide.markdown "Long Heading" --outline') == []
    assert scan('reveal app.py work --view flow --kind if --kind loop') == []
    assert [key for _, key, _ in scan('reveal app.py work --flow=if,loop')] == ['flag:--flow']  # BACK-2627


@pytest.mark.parametrize('command', [
    'reveal --format json app.py work --outline',
    'reveal app.py --format json work --outline',
    'reveal --outline "source folder/app.py" "MyClass.work" --format=json',
])
def test_teaching_uses_actual_global_option_and_positional_identity(command, source):
    from scripts.check_retired_names import scan
    if command == 'reveal app.py --format json work --outline':
        # The probe is argparse's, not the outline's: the same interleaving with the current view.
        runtime = _run_reveal_direct(source, '--format', 'json', 'work', '--view', 'flow')
        if runtime.returncode == 2:
            # Older argparse rejects interleaved optional positionals. The static
            # check deliberately declines examples this interpreter cannot parse.
            assert 'unrecognized arguments' in runtime.stderr
            assert scan(command) == []
            return
    assert [key for _, key, _ in scan(command)] == ['target:nav.outline']


@pytest.mark.parametrize('command', [
    'reveal --format json app.py --outline',
    'reveal --format json guide.md Setup --outline',
    'reveal guide.markdown --format=json "Long Heading" --outline',
    'reveal --outline "source folder/app.py" --format=json',
])
def test_teaching_global_option_order_preserves_live_outline_domains(command):
    from scripts.check_retired_names import scan
    assert scan(command) == []


def test_a_flow_prefix_is_an_unknown_option(source):
    """A prefix of --flow and --flowto is no option at all (BACK-2705), not an ambiguous abbreviation."""
    result = _run_reveal_direct(source, 'work', '--flo')
    assert result.returncode == 2
    assert 'unrecognized arguments: --flo' in result.stderr


def test_inline_file_line_binding_answers_the_flow_view(source):
    result = _run_reveal_direct(str(source) + ':2', '--view', 'flow', '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert (answer['meta']['flag'], _findings(answer)) == ('flow', FLOW)


@pytest.mark.until_cut
def test_inline_file_line_binding_receives_runtime_contextual_correction(source):
    result = _run_reveal_direct(str(source) + ':2', '--outline', '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer['meta']['flag'] == 'flow'
    assert [w['field'] for w in answer['meta']['warnings'] if w['type'] == 'retired_spelling'] == [
        'target:nav.outline']


def test_registered_mcp_contextual_error_names_replacement(source, tmp_path):
    pytest.importorskip('mcp')
    from test_mcp_expected_errors_back1992 import _run, _text
    code = '''
from dataclasses import replace
from reveal.cli.invocation import RETIREMENTS
from reveal import mcp_server
key = 'target:nav.outline'
RETIREMENTS[key] = replace(RETIREMENTS[key], stage='error')
mcp_server.main()
'''
    doc = tmp_path / 'guide.md'
    doc.write_text('# Setup\n\n## Install\n', encoding='utf-8')

    async def scenario(session):
        rejected = await session.call_tool('reveal_nav', {
            'path': str(source), 'element': 'work', 'flag': 'outline'})
        assert rejected.is_error
        assert '--view flow' in _text(rejected)  # its replacement since BACK-2627
        assert 'code-element --outline' in _text(rejected)
        live = await session.call_tool('reveal_nav', {
            'path': str(doc), 'element': 'Setup', 'flag': 'outline'})
        assert not live.is_error
        assert 'Install' in _text(live)

    _run(tmp_path, scenario, code)
