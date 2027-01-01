"""The Python API's answers hold plain ``str``, and a view that decides on a path reads the name, not its quoted form (BACK-3315).

A path that text prints quoted is marked by its type inside reveal. The mark left with the answer: ``yaml.safe_dump`` of a
``reveal.query`` result raised ``RepresenterError``. And two hints looked for the file under its quoted name.
"""
import os
import subprocess
import sys

import pytest
import yaml

import reveal
from conftest import _run_reveal_in

pytestmark = [pytest.mark.cli, pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses a control character in a file name')]

NAME = 'esc\x1b.py'


@pytest.fixture
def folder(tmp_path, monkeypatch):
    package = tmp_path / 'pkg'
    package.mkdir()
    (package / '__init__.py').write_text('', encoding='utf-8')
    for name in (NAME, 'plain.py'):
        (package / name).write_text('import os\nlimit_x = 1\ndef f(a=[]):\n    try:\n        return a\n    except:\n        pass\n', encoding='utf-8')
    (tmp_path / 'bad\x1b.py').write_text('def f(:\n  x = = 2\n', encoding='utf-8')
    monkeypatch.chdir(package)
    return package


def marked(value, at='answer'):
    """Every string of *value* that is not exactly ``str``, by where it is."""
    if isinstance(value, dict):
        return [found for key, item in value.items() for found in marked(key, f'{at} key') + marked(item, f'{at}.{key}')]
    if isinstance(value, (list, tuple)):
        return [found for item in value for found in marked(item, f'{at}[]')]
    return [at] if isinstance(value, str) and type(value) is not str else []


ASKED = {
    'query a noun': lambda: reveal.query('ast', '.'),
    'query calls': lambda: reveal.query('calls', '.', callers='f'),
    'query imports': lambda: reveal.query('imports', '.'),
    'query a URI': lambda: reveal.query(f'help://capabilities/{NAME}'),
    'analyze a file': lambda: reveal.analyze(NAME),
    'analyze a folder': lambda: reveal.analyze('.'),
    'element': lambda: reveal.element(NAME, 'f'),
}


@pytest.mark.parametrize('ask', ASKED.values(), ids=list(ASKED))
def test_an_answer_holds_plain_strings(folder, ask):
    for _ in range(2):  # the second from what the first cached
        answer = ask()
        assert marked(answer) == []
        assert NAME in str(answer) or 'esc\\x1b.py' in repr(answer)
        assert yaml.safe_load(yaml.safe_dump(answer, allow_unicode=True)) == answer


def test_findings_hold_plain_strings(folder):
    """M102 names a module by its folders, in the finding's excerpt."""
    package = folder / 'sub\tfolder'
    package.mkdir()
    for name in ('__init__.py', 'c.py'):
        (package / name).write_text('def g():\n    return 1\n' if name == 'c.py' else '', encoding='utf-8')
    found = reveal.check('sub\tfolder/c.py', select=['M102'])
    assert [each.rule_code for each in found] == ['M102'] and 'sub\tfolder' in found[0].context
    assert marked(vars(found[0])) + marked(found[0].to_dict()) == []


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads every file')
def test_the_answer_a_failure_carries_holds_plain_strings(folder):
    from reveal.errors import AnalysisFailedError
    (folder / 'lost').mkdir()
    locked = folder / 'lost' / NAME
    locked.write_text('x = 1\n', encoding='utf-8')
    locked.chmod(0)
    try:
        with pytest.raises(AnalysisFailedError) as failed:
            reveal.query('ast', 'lost')
    finally:
        locked.chmod(0o600)
    assert NAME in str(failed.value.result) or 'esc\\x1b.py' in repr(failed.value.result)
    assert marked(failed.value.result) == []


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads every file')
def test_the_cause_of_a_file_that_was_not_read_is_a_plain_string(folder):
    """A second private mark, on the text of a failure, left with every answer that could not read a file, whatever its name."""
    locked = folder / 'locked.py'
    locked.write_text('x = 1\n', encoding='utf-8')
    locked.chmod(0)
    try:
        answer = reveal.query('ast', '.')
    finally:
        locked.chmod(0o600)
    assert 'PermissionError' in str(answer['meta']['warnings'])
    assert marked(answer) == [] and yaml.safe_dump(answer, allow_unicode=True)


def test_a_text_answer_after_the_api_still_quotes(folder):
    """What the API returned is a copy: the rows a cache keeps are marked as before."""
    from reveal import mcp_server
    for _ in range(2):
        reveal.query('calls', '.', callers='f')
        assert r'"esc\033.py"' in mcp_server.reveal_run(['ast', '.'])


def test_a_search_for_a_variable_says_it_is_in_the_file(folder):
    hints = [_run_reveal_in(folder, 'ast', name, '--where', 'name=limit_x').stdout for name in ('plain.py', NAME)]
    for text in hints:
        assert "Hint: 'limit_x' exists in this file but is not a named code element" in text, text


def test_the_next_steps_of_a_diff_with_git_name_the_local_file(folder):
    git = ['git', '-C', str(folder), '-c', 'user.name=a', '-c', 'user.email=a@example.com']
    for words in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'x']):
        subprocess.run([*git, *words], check=True, timeout=60)
    (folder / NAME).write_text('def f():\n    return 2\n', encoding='utf-8')
    text = _run_reveal_in(folder, 'diff', NAME, f'git://{NAME}@HEAD', '--breadcrumbs', 'on').stdout
    assert r'reveal check "esc\033.py" ' in text and r'reveal metrics "esc\033.py" ' in text, text
