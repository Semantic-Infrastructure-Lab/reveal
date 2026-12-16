"""`reveal markdown DIR --view links --limit N` answers a cut link graph, exit 0 (BACK-3000).

The answer check compared the cut ``nodes`` list with the uncut file and edge counts and failed the answer (exit 3,
"missing consistent observations") after printing it. A cut list is checked against the count it was cut from.
"""
import json

from conftest import _run_reveal_direct as run


def _tree(tmp_path):
    (tmp_path / 'a.md').write_text('# A\n[b](b.md)\n[c](c.md)\n', encoding='utf-8')
    (tmp_path / 'b.md').write_text('# B\n[c](c.md)\n', encoding='utf-8')
    (tmp_path / 'c.md').write_text('# C\n', encoding='utf-8')
    return tmp_path


def test_a_cut_link_graph_answers(tmp_path):
    result = run('markdown', _tree(tmp_path), '--view', 'links', '--limit', '1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert len(answer['nodes']) == 1 and answer['total_edges'] == 3 and answer['total_files'] == 3
    cut = [entry for entry in answer['meta']['warnings'] if entry.get('type') == 'truncated' and entry['field'] == 'nodes']
    assert cut and cut[0]['total'] == 3


def test_the_uncut_graph_still_answers_whole(tmp_path):
    result = run('markdown', _tree(tmp_path), '--view', 'links', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)['nodes']) == 3


def test_a_cut_graph_text_answers(tmp_path):
    result = run('markdown', _tree(tmp_path), '--view', 'links', '--limit', '1')
    assert result.returncode == 0, result.stderr
    assert '3 files' in result.stdout
