"""Since the 1.0 cut every refused spelling says it was removed, never that it "is deprecated" (BACK-3008).

"Deprecated" tells a reader the spelling still works. At the error stage it exits 2, so the refusal says what
happened: the spelling was removed, use the replacement. A note-stage deprecation (one added after 1.0) still
answers and says it works until 2.0.
"""
import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.invocation import RETIREMENTS, Retirement


def test_every_error_stage_row_says_removed():
    wrong = sorted(key for key, row in RETIREMENTS.items() if row.stage == 'error' and 'deprecated' in row.text)
    assert wrong == []
    assert all(' was removed; use ' in row.text for row in RETIREMENTS.values() if row.stage == 'error')


def test_note_stage_row_still_answers_until_2_0():
    assert Retirement('--old', '--new', stage='note').text == '--old is deprecated and works until 2.0; use --new.'


@pytest.mark.expects_refusal
@pytest.mark.parametrize('argv', [
    ('metrics', '.', '--head', '3'),
    ('calls', '.', '--top', '5'),
    ('--explain-file', 'x.py'),
    ('ast://.?complexity>10',),
])
def test_refusals_on_the_cli_say_removed(tmp_path, argv):
    (tmp_path / 'x.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    argv = tuple(str(tmp_path) if word == '.' else word for word in argv)
    result = run(*argv)
    assert result.returncode == 2
    assert 'deprecated' not in result.stderr
    assert 'was removed; use' in result.stderr
