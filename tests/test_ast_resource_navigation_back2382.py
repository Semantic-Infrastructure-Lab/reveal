"""Overview emits executable AST navigation for target paths a URI would escape (space, #, %, ?): a quoted subcommand word."""
import json
import shlex

import pytest

from conftest import _run_reveal_direct as run


@pytest.mark.parametrize('name', ['project space #雪%', 'project?space'])
def test_overview_ast_hint_quotes_the_path_and_preserves_scope(tmp_path, name):
    from filename_fixture import require_filename
    root = tmp_path / name
    require_filename(root)
    root.mkdir()
    for function in ('keep', 'omit'):
        (root / (function + '.py')).write_text(f'def {function}():\n    return 1\n', encoding='utf-8')
    overview = run('overview', str(root), '--limit', '0', '--exclude', 'omit.py', '--format', 'json')
    assert overview.returncode == 0, (overview.stdout, overview.stderr)
    answer = json.loads(overview.stdout)
    steps = [shlex.split(step['command']) for step in answer['drill_down']
             if step['question'] == 'Function complexity ranking']
    assert len(steps) == 1
    command, = steps
    assert command[1:6] == ['ast', root.as_posix(), '--kind', 'function', '--sort=-complexity']
    assert 'cannot represent' not in answer['reading_note']
    response = run(*command[1:], '--format', 'json')
    assert response.returncode == 0, (response.stdout, response.stderr)
    body = json.loads(response.stdout)
    assert body['type'] == 'ast_query'
    assert {row['name'] for row in body['results']} == {'keep'}
