"""The supported-controls list never offers a control that is always refused (BACK-2977).

``reveal overview . --bogus`` printed ``supported controls: --limit, --no-git, ...`` and ``reveal overview . --no-git``
exits 2 ("overview no longer collects Git history"). A removed option stays declared so that every spelling of it
(flag, URI key, ``api.query`` keyword) is refused with its teaching text, but it is not a supported control: the list
leaves out every declaration whose help starts ``Removed:`` (``ParamSpec.removed``). Its text names the command that
answers, ``reveal git PATH --view history``, not the retired ``git://``.
"""
import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.base import get_adapter_class, list_supported_schemes
from reveal.utils.query_binding import unsupported_controls_message

pytestmark = [pytest.mark.unit]


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path


def _supported(stderr):
    return [name.strip() for name in stderr.partition('supported controls: ')[2].partition(';')[0].partition('.')[0]
            .split(',')]


def test_the_supported_list_leaves_out_the_removed_controls(project):
    run = _run_reveal_direct('overview', str(project), '--bogus')
    assert run.returncode == 2
    names = _supported(run.stderr)
    assert '--no-git' not in names and '--tests' not in names, names
    assert 'no_git' not in run.stderr
    assert {'--limit', '--imports', '--all', '--against', '--exclude'} <= set(names), names  # negative control


def test_the_message_function_agrees_for_both_declaring_nouns():
    for scheme in ('overview', 'architecture'):
        message = unsupported_controls_message(get_adapter_class(scheme).PARAM_SPECS, ['--bogus'])
        assert '--no-git' not in message and '--tests' not in message and '--limit' in message, (scheme, message)


def test_no_declared_noun_lists_a_removed_control():
    removed = {}
    for scheme in list_supported_schemes():
        specs = getattr(get_adapter_class(scheme), 'PARAM_SPECS', None) or ()
        removed[scheme] = [spec.name for spec in specs if spec.removed]
        listed = unsupported_controls_message(specs, ['--bogus']).partition('supported controls: ')[2]
        for name in removed[scheme]:
            assert f"--{name.replace('_', '-')}" not in listed.partition(';')[0], (scheme, name)
    assert {scheme: names for scheme, names in removed.items() if names} == {
        'overview': ['no_git', 'tests'], 'architecture': ['no_git', 'tests']}


def test_the_refusal_keeps_its_teaching_and_names_the_command_that_answers(project):
    run = _run_reveal_direct('overview', str(project), '--no-git')
    assert run.returncode == 2
    assert 'overview no longer collects Git history' in run.stderr
    assert 'reveal git PATH --view history' in run.stderr and 'git://' not in run.stderr, run.stderr


def test_the_api_keyword_names_the_same_command(project):
    with pytest.raises(ValueError, match=r'reveal git PATH --view history'):
        api.query('overview', str(project), no_git=True)


def test_the_other_removed_control_keeps_its_own_message(project):
    run = _run_reveal_direct('overview', str(project), '--tests', 'exclude')
    assert run.returncode == 2 and 'overview no longer ranks complexity or hotspots' in run.stderr
