"""``claude --max-items N`` cuts each answer's row list in the text, not only ``results`` (BACK-2670).

``reveal claude://session/S --view timeline --max-items 2`` printed all 1,473 rows with "--max-items has no effect";
so did messages, errors, prompts, context, exchanges and the session list. Each answer's row list is now declared
(no default cut, so the text without the flag is unchanged) and ``--max-items`` cuts it with a "raise --max-items" note.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


def _session(base: Path) -> str:
    project = base / 'demo-session'
    project.mkdir(parents=True)
    lines = []
    for n in range(6):
        lines.append({'type': 'user', 'timestamp': f'2026-01-01T00:0{n}:00Z', 'uuid': f'u{n}',
                      'message': {'role': 'user', 'content': f'question {n}'}})
        lines.append({'type': 'assistant', 'timestamp': f'2026-01-01T00:0{n}:30Z', 'uuid': f'a{n}',
                      'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': f'answer {n}'}]}})
    (project / 'demo-session.jsonl').write_text('\n'.join(json.dumps(line) for line in lines) + '\n', encoding='utf-8')
    return 'demo-session'


@pytest.mark.parametrize('view,field', [('messages', 'messages'), ('timeline', 'timeline')])
def test_max_items_cuts_the_view_rows(tmp_path, view, field):
    name = _session(tmp_path)
    argv = (f'claude://session/{name}', '--view', view, '--base-path', tmp_path.as_posix())
    full = run(*argv)
    cut = run(*argv, '--max-items', '2')
    assert full.returncode == cut.returncode == 0, cut.stderr
    assert f'Truncated {field}: showing 2 of' in cut.stdout and 'raise --max-items' in cut.stdout
    assert 'has no effect' not in cut.stdout + cut.stderr
    assert len(cut.stdout.splitlines()) < len(full.stdout.splitlines())
    assert 'Truncated' not in full.stdout  # no default cut: the text without the flag is unchanged
    document = json.loads(run(*argv, '--max-items', '2', '--format', 'json').stdout)
    assert len(document[field]) > 2  # JSON keeps every row
