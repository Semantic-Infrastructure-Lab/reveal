"""``--provenance`` reaches every JSON answer, path reads included (BACK-2976).

``reveal FILE|DIR --format json --provenance`` answered exit 0 with no ``execution`` block and no word that the flag did
nothing, where every noun had it: their printers bypassed ``print_json_result``, the one funnel for printed
JSON, and a file's block was buried in ``structure``, as if ``execution`` were a kind of element.
"""
import json

import pytest

from conftest import _run_reveal_in

PATH_READS = {
    'file': ['app.py'],
    'element': ['app.py', 'main'],
    'line range': ['app.py', ':1-2'],
    'element view': ['app.py', 'main', '--view', 'boundary'],
    'section': ['doc.md', 'Title'],
    'section outline': ['doc.md', 'Title', '--outline'],
    'outline': ['app.py', '--outline'],
    'directory': ['.'],
    'file list': ['.', '--files'],
    'grep': ['.', '--grep', 'main'],
}
NOUNS = {'noun': ['overview', '.'], 'check': ['check', 'app.py'], 'resource': ['json://data.json']}


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'doc.md').write_text('# Title\n\ntext\n\n## Part\n\nmore\n', encoding='utf-8')
    (tmp_path / 'data.json').write_text('{"a": 1}\n', encoding='utf-8')
    return tmp_path


def _answer(tree, *argv):
    result = _run_reveal_in(tree, *argv, '--format', 'json')
    assert result.returncode == 0, (argv, result.stderr)
    return json.loads(result.stdout)


@pytest.mark.parametrize('request_', [*PATH_READS.values(), *NOUNS.values()], ids=[*PATH_READS, *NOUNS])
def test_the_flag_adds_the_execution_block_and_nothing_else(tree, request_):
    plain = _answer(tree, *request_)
    assert 'execution' not in plain
    cited = _answer(tree, *request_, '--provenance')
    execution = cited.pop('execution')
    assert execution['reveal_version'] and '--provenance' in execution['command']
    assert execution['command'].startswith(f'reveal {request_[0]}')
    for entry in cited.get('files') or []:  # check's single-file entry repeats the block
        if isinstance(entry, dict):
            entry.pop('execution', None)
    assert cited == plain


def test_the_python_api_attaches_none(tree, monkeypatch):
    """Control: the block is the command line's; a library answer has no command to cite, even where a command in this
    process left the flag on."""
    from reveal import api
    from reveal.utils import json_utils
    monkeypatch.setattr(json_utils, '_provenance_enabled', True)
    monkeypatch.chdir(tree)
    for answer in (api.analyze('app.py'), api.element('app.py', 'main'), api.query('overview', '.')):
        assert 'execution' not in answer
