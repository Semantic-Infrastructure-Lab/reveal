"""What is quoted in a text answer is a file's name, told by what made the value and never by how it is spelled (BACK-3315).

Text and grep print a name that could pass for something else in git's quoted form (``test_control_characters_in_names_back3315``).
A value of a file that is spelled like such a name is content: it was quoted too, in the same answer and in every later
answer of an MCP server, which kept the names of the requests before.
"""
import json
import subprocess
import sys

import pytest

from conftest import _run_reveal_in
from reveal.utils import shown_names

posix_names = pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses a control character in a file name')
pytestmark = [pytest.mark.cli, posix_names]

WORD = 'a\tb'  # the content, and the stem of the file's name


def write(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')


@pytest.fixture
def folder(tmp_path):
    """``named`` holds the file called ``a<TAB>b.py``; ``data`` holds files whose values are spelled like it."""
    write(tmp_path / 'named' / f'{WORD}.py', 'import os\ndef f(a=[]): pass\n')
    write(tmp_path / 'data' / 'd.json', json.dumps({'k': WORD, 'message': f'see {WORD}.py'}))
    write(tmp_path / 'data' / 't.csv', f'h,i\n{WORD},2\n')
    return tmp_path


def test_a_later_mcp_request_prints_content_as_the_file_has_it(folder, monkeypatch):
    from reveal import mcp_server
    monkeypatch.chdir(folder / 'data')
    for _ in range(2):
        document = mcp_server.reveal_run(['json', 'd.json'])
        assert '"k": "a\\tb"' in document and '"message": "see a\\tb.py"' in document, document
        assert 'h=a\tb, i=2' in mcp_server.reveal_run(['t.csv'])
        checked = mcp_server.reveal_check(str(folder / 'named'))
        assert r'a\tb.py"' in checked and 'a\tb.py' not in checked, checked


def test_no_name_is_noted_once_its_request_ended(folder, monkeypatch):
    """A check's indexes are stamped by a walk of the folder, when the request ends and when the next one begins."""
    from reveal import mcp_server
    from reveal.utils.request_cache import reset_request_caches
    monkeypatch.chdir(folder / 'data')
    for ask in (lambda: mcp_server.reveal_check(str(folder / 'named')), lambda: mcp_server.reveal_structure(str(folder / 'named')),
                lambda: mcp_server.reveal_run(['json', 'd.json']), reset_request_caches):
        ask()
        assert not shown_names._noted


def test_the_registered_tool_leaves_no_name_noted(folder, monkeypatch):
    """A tool called by a client notes the words of the call again, outside the request, for what it logs and raises."""
    import asyncio
    from reveal import mcp_server
    monkeypatch.chdir(folder / 'named')
    answer = asyncio.run(mcp_server.mcp.call_tool('reveal_structure', {'path': f'{WORD}.py'}))
    assert r'"a\tb.py"' in answer.content[0].text
    assert not shown_names._noted


def test_one_answer_quotes_the_name_and_not_the_content(tmp_path):
    write(tmp_path / f'{WORD}.csv', f'h,i\n{WORD},2\n')
    text = _run_reveal_in(tmp_path, f'{WORD}.csv').stdout
    assert r'"a\tb.csv"' in text and 'h=a\tb, i=2' in text, text
    write(tmp_path / f'{WORD}.json', json.dumps({WORD: WORD, 'message': f'see {WORD}.json', 'error': WORD}))
    text = _run_reveal_in(tmp_path, 'json', f'{WORD}.json').stdout
    assert r'"a\tb.json"' in text, text
    assert json.loads(text[text.index('{'):]) == {WORD: WORD, 'message': f'see {WORD}.json', 'error': WORD}


def test_a_commit_message_is_content(tmp_path):
    write(tmp_path / f'{WORD}.py', 'x = 1\n')
    git = ['git', '-C', str(tmp_path), '-c', 'user.name=a', '-c', 'user.email=a@example.com']
    for words in (['init', '-q'], ['add', '.'], ['commit', '-qm', f'add {WORD}.py']):
        subprocess.run([*git, *words], check=True, timeout=60)
    text = _run_reveal_in(tmp_path, 'git', f'{WORD}.py', '--view', 'history').stdout
    assert r'"a\tb.py"' in text and 'add a\tb.py' in text, text


def test_a_sentence_about_a_file_of_a_cached_index_is_quoted(tmp_path, monkeypatch):
    """The second request answers from the first one's index, so nothing but the rows brings the name to its warning."""
    from reveal import mcp_server
    write(tmp_path / 'bad\x1b.py', 'def f(:\n  x = = 2\ndef g():\n    needle()\n')
    write(tmp_path / 'ok.py', 'def needle(): pass\ndef h(): needle()\n')
    monkeypatch.chdir(tmp_path)
    for request in (['calls', '.', '--callers', 'needle'], ['imports', '.'], ['ast', '.']):
        for answer in (mcp_server.reveal_run(request), mcp_server.reveal_run(request)):
            assert r'"bad\033.py"' in answer and '\x1b' not in answer, ascii(answer)


def test_a_value_is_quoted_by_its_type():
    from reveal.utils.posix import to_posix
    name = to_posix(f'd/{WORD}.py')
    assert shown_names.shown_names({'file': name, 'text': f'd/{WORD}.py', name: 1, f'{WORD}.py': 2}) == {
        'file': r'"d/a\tb.py"', 'text': f'd/{WORD}.py', r'"d/a\tb.py"': 1, f'{WORD}.py': 2}


def test_a_row_of_an_earlier_request_brings_its_name_to_the_sentence():
    from reveal.utils.posix import to_posix
    name = to_posix('d/esc\x1b.py')
    shown_names.forget_names()
    entry = {'files': [name], 'message': 'could not read d/esc\x1b.py (esc\x1b)'}
    assert shown_names.shown_names({'meta': {'warnings': [entry]}})['meta']['warnings'] == [
        {'files': [r'"d/esc\033.py"'], 'message': r'could not read "d/esc\033.py" ("esc\033")'}]
