"""BACK-2927: claude:// cross-session search and file tracking list only degraded read receipts.

`meta.session_content.sources` held one receipt per scanned session (~3 MB for a no-match search over ~9k
sessions). The answer now counts every receipt by decision and lists only the degraded ones; `--detail full`
lists all. The proof check still validates both forms, so a dropped degraded receipt or a wrong count fails.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.claude import content as claude_content
from reveal.adapters.claude.handlers import sessions as handlers
from reveal.utils.jsonl_records import SOURCE_ABSENT


def _record(text):
    return json.dumps({'type': 'assistant', 'timestamp': '2026-12-10T12:00:00Z',
                       'message': {'role': 'assistant', 'content': text}})


def _store(tmp_path, *, damaged=True):
    project = tmp_path / 'proj'
    project.mkdir()
    for n in range(10):
        (project / f's{n}.jsonl').write_text(_record('the needle' if n == 3 else 'hay') + '\n', encoding='utf-8')
    if damaged:  # holds the term, so it is read, and one record is not JSON: a degraded read
        (project / 'bad.jsonl').write_text('{not json\n' + _record('needle again') + '\n', encoding='utf-8')
    return tmp_path


def test_default_lists_degraded_receipts_and_counts_every_decision(tmp_path):
    result = handlers.search_sessions(_store(tmp_path), {'search': 'needle'})
    proof = result['meta']['session_content']
    assert claude_content._content_proof_error(proof) is None
    assert proof['sources_listed'] == 'degraded'
    assert [s['source'].rsplit('/', 1)[-1] for s in proof['sources']] == ['bad.jsonl']
    assert proof['decisions'][SOURCE_ABSENT] == 9 and sum(proof['decisions'].values()) == 11
    assert proof['degraded_sessions'] == 1 and proof['usable_sessions'] == 11
    assert 'full' not in result


def test_full_detail_lists_every_receipt(tmp_path):
    result = handlers.search_sessions(_store(tmp_path), {'search': 'needle', 'full': True})
    proof = result['meta']['session_content']
    assert claude_content._content_proof_error(proof) is None
    assert proof['sources_listed'] == 'all' and len(proof['sources']) == 11
    assert result['full'] is True


@pytest.mark.parametrize('tamper', [
    lambda p: p.update(sources=[]),                                    # a degraded receipt dropped
    lambda p: p['decisions'].update({SOURCE_ABSENT: 8}),               # a count off by one
    lambda p: p.update(sources_listed='all'),                          # claims every receipt, lists one
    lambda p: p.update(degraded_sessions=0),                           # loss count hides the damage
])
def test_proof_check_still_catches_a_wrong_receipt_set(tmp_path, tamper):
    proof = handlers.search_sessions(_store(tmp_path), {'search': 'needle'})['meta']['session_content']
    tamper(proof)
    assert claude_content._content_proof_error(proof) is not None


def test_cli_levels(tmp_path):
    base = _store(tmp_path, damaged=False)
    plain = _run_reveal_direct('claude://sessions/', '--match', 'needle', '--base-path', base, '--format', 'json')
    full = _run_reveal_direct('claude://sessions/', '--match', 'needle', '--base-path', base, '--format', 'json',
                              '--detail', 'full')
    assert (plain.returncode, full.returncode) == (0, 0), plain.stderr + full.stderr
    assert json.loads(plain.stdout)['meta']['session_content']['sources'] == []
    assert len(json.loads(full.stdout)['meta']['session_content']['sources']) == 10
    for level in ('summary', 'raw'):
        refused = _run_reveal_direct('claude://sessions/', '--match', 'needle', '--base-path', base, '--detail', level)
        assert refused.returncode == 2 and f'detail={level}' in refused.stderr
