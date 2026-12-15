"""BACK-2963 (Scott 2026-12-15): --head, --tail and --range on reveal:// retire, naming --max-items N, its one cap.

reveal:// has no subcommand, so a --limit would be a new ``?limit=`` spelling that D20 retires; --max-items already cuts
each list and says so. Until the cut each slice flag answers as before with its note; at the cut it is refused, exit 2,
naming --max-items, before anything runs. --max-items itself is not retiring, and --head on a file read is untouched.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

SLICES = [('--head', '1'), ('--tail', '1'), ('--range', '1-1')]


@pytest.mark.until_cut
@pytest.mark.parametrize('flag,value', SLICES)
def test_a_slice_flag_answers_with_its_note_until_the_cut(flag, value):
    result = run('reveal://', flag, value, '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert len(answer['analyzers']) == 1 and len(answer['rules']) == 1
    notes = [w['message'] for w in answer['meta']['warnings'] if 'deprecated' in w.get('message', '')]
    assert notes == [f'reveal:// {flag} is deprecated and works until 1.0; use --max-items N'
                     + notes[0].partition('use --max-items N')[2]], notes


@pytest.mark.expects_refusal
@pytest.mark.parametrize('flag,value', SLICES)
def test_at_the_cut_a_slice_flag_is_refused_naming_max_items(flag, value):
    result = run('reveal://', flag, value)
    assert result.returncode == 2, (result.returncode, result.stdout[:200])
    assert f'reveal:// {flag}' in result.stderr and '--max-items N' in result.stderr, result.stderr
    assert 'Analyzers' not in result.stdout, 'refused before anything runs'


def test_max_items_is_the_cap_and_is_not_retiring():
    result = run('reveal://', '--max-items', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert [len(answer[key]) for key in ('analyzers', 'adapters', 'rules')] == [1, 1, 1]
    assert not [w for w in answer['meta']['warnings'] if 'deprecated' in w.get('message', '')]
    assert {w['field'] for w in answer['meta']['warnings'] if w.get('type') == 'truncated'} == {
        'analyzers', 'adapters', 'rules'}


def test_head_on_a_file_read_is_not_this_row(tmp_path):
    target = tmp_path / 'a.py'
    target.write_text('x = 1\ny = 2\n', encoding='utf-8')
    result = run(str(target), '--head', '1')
    assert result.returncode == 0, result.stderr
    assert 'deprecated' not in result.stderr
