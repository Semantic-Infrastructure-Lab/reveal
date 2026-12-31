"""What the full help and the CI guides print about jq, gates and artifacts is what the commands do (BACK-3248).

``--stdin --format json`` became one document, and two printed pipelines went on reading ``.structure`` at its top: null,
so ``[]?`` printed nothing with exit 0. The guides said a gate fails on any finding; ``check`` fails on a high one.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct
from reveal.cli.parser import _build_adapter_examples, _build_jq_examples

GUIDES = Path(reveal.__file__).parent / 'docs'
ROOT = GUIDES.parent.parent
PIPELINES = re.findall(r"^  (.*?--format=json) \| (jq .*)$", _build_jq_examples(), re.M)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """Files under the names the printed lines use: one long and deep function beside a short one, and two logs."""
    long_and_deep = ('def big(rows):\n    for a in rows:\n        for b in a:\n            while b:\n                if b:\n'
                     + '                    b += 1\n' * 110 + '\n\ndef small():\n    return 1\n')
    (tmp_path / 'src').mkdir()
    for name in ('app.py', 'src/app.py'):
        (tmp_path / name).write_text(long_and_deep, encoding='utf-8')
    for name, kinds in (('conversation.jsonl', ('user', 'assistant')), ('log.jsonl', ('error', 'info'))):
        (tmp_path / name).write_text(''.join(json.dumps({'type': kinds[i % 2], 'n': i}) + '\n' for i in range(160)),
                                     encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _reveal(line, stdin=''):
    """The JSON the reveal stage of a printed line answers, run as a process that reads *stdin*."""
    argv = line.split('reveal ', 1)[1].split()
    done = subprocess.run([sys.executable, '-m', 'reveal', *argv], input=stdin, capture_output=True, text=True,
                          encoding='utf-8', timeout=120, env={**os.environ, 'PYTHONPATH': str(ROOT)})
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.skipif(shutil.which('jq') is None, reason='jq is not installed')
@pytest.mark.parametrize('reads, jq', PIPELINES, ids=range(1, len(PIPELINES) + 1))
def test_a_printed_jq_line_selects_the_rows_it_is_for(tree, reads, jq):
    batch = reads.startswith('find')
    listed = 'src/app.py\n' if 'find src' in reads else 'app.py\nsrc/app.py\n'
    document = _reveal(reads, listed if batch else '')
    raw = jq.startswith('jq -r ')
    program = re.fullmatch(r"jq (?:-r )?'(.*)'", jq).group(1)
    done = subprocess.run(['jq', *(['-r'] if raw else ['-c']), program], input=document, capture_output=True, text=True,
                          encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    rows = done.stdout.splitlines()
    if raw:
        assert rows == ['src/app.py:1 big [115 lines]', 'src/app.py:118 small [2 lines]']
    elif 'records' in jq:
        word = 'user' if 'user' in jq else 'error'
        assert rows and {json.loads(row)['name'].split()[0] for row in rows} == {word}
    else:
        assert [json.loads(row)['name'] for row in rows] == ['big'] * (2 if batch else 1)


def test_the_two_batch_lines_are_among_them():
    """The control on the pattern above: every printed jq line is run, the two that read a list included."""
    assert len(PIPELINES) == _build_jq_examples().count('| jq ') == 8
    assert sum(reads.startswith('find') for reads, _ in PIPELINES) == 2


def test_the_file_options_the_full_help_lists_are_read(tree):
    options = re.findall(r'--[\w-]+', re.search(r'Code files: (.*?)\(', _build_adapter_examples()).group(1))
    assert options
    refused = {option: _run_reveal_direct('app.py', option).returncode for option in options}
    assert {option: code for option, code in refused.items() if code} == {}


MEDIUM = 'def f():\n    try:\n        g()\n    except Exception:\n        pass\n'
HIGH = 'def f():\n    try:\n        g()\n    except:\n        pass\n'
CHECK_SELECT = ('--select', 'B')


def test_check_gates_on_high_alone_and_says_what_gates_more(tmp_path):
    """What the sentences below must say."""
    (tmp_path / 'medium.py').write_text(MEDIUM, encoding='utf-8')
    (tmp_path / 'high.py').write_text(HIGH, encoding='utf-8')

    def code(name, *options):
        return _run_reveal_direct('check', str(tmp_path / name), *CHECK_SELECT, *options).returncode

    assert (code('medium.py'), code('medium.py', '--fail-on', 'low'), code('high.py')) == (0, 1, 1)
    counted = _run_reveal_direct('check', str(tmp_path / 'medium.py'), *CHECK_SELECT, '--format', 'json')
    assert json.loads(counted.stdout)['summary']['total_issues'] == 1, 'SUBCOMMANDS_GUIDE gates on it with jq -e'


def _section(text, start, end):
    assert start in text, start
    return text.partition(start)[2].partition(end)[0]


@pytest.mark.parametrize('guide, start, end', [
    ('guides/CI_RECIPES.md', '### PR Quality Gate', '```yaml'),
    ('guides/CI_RECIPES.md', 'run: reveal check --changed', '```'),
    ('guides/CI_RECIPES.md', '### Changed-Files Quality Gate', '```yaml'),
    ('guides/CI_RECIPES.md', '| reveal check --stdin\n', '```'),
    ('guides/CI_RECIPES.md', '# Quality check', '\n'),
    ('guides/CI_RECIPES.md', '| 1 | ', '\n'),
    ('guides/CI_RECIPES.md', '\n`check` and `health` ', '.'),
    ('guides/SUBCOMMANDS_GUIDE.md', '| `0` | Complete', '| `2` |'),
    ('guides/SUBCOMMANDS_GUIDE.md', "uses `check`'s exit table:", '`2`'),
    ('guides/SUBCOMMANDS_GUIDE.md', '# Fail on a', 'reveal check'),
    ('AGENT_HELP.md', '`check` exits 3 (exit codes:', ')'),
    ('AGENT_HELP.md', "Exit codes are `check`'s:", '`2`'),
    ('AGENT_HELP.md', '| `reveal check` (also `--changed RANGE`, `--stdin`)', 'request rejected'),
], ids=range(1, 14))
def test_a_guide_says_that_check_gates_on_high(guide, start, end):
    assert 'high' in _section((GUIDES / guide).read_text(encoding='utf-8'), start, end)


def test_a_json_artifact_is_written_beside_a_json_answer(tmp_path):
    (tmp_path / 'high.py').write_text(HIGH, encoding='utf-8')
    artifact = tmp_path / 'out.json'
    answer = _run_reveal_direct('check', str(tmp_path / 'high.py'), *CHECK_SELECT, '--format', 'json', '--output',
                                f'json={artifact}')
    assert json.loads(artifact.read_text(encoding='utf-8')) == json.loads(answer.stdout)
    assert 'is not written' not in (GUIDES / 'guides/SUBCOMMANDS_GUIDE.md').read_text(encoding='utf-8')
