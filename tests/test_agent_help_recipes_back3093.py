"""BACK-3093: the shell recipes in AGENT_HELP that gate on a result do gate on it.

The pre-commit hook grepped the report for text reveal never prints, so it passed a hardcoded key.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parents[1] / 'reveal' / 'docs' / 'AGENT_HELP.md'
pytestmark = pytest.mark.skipif(os.name == 'nt' or not shutil.which('bash'), reason='runs bash recipes')


def recipe(heading):
    """The first bash block under *heading*."""
    section = GUIDE.read_text(encoding='utf-8').split(f'\n### {heading}\n', 1)[1]
    return re.search(r'```bash\n(.*?)```', section, re.S).group(1)


def run(script, cwd):
    shim = f'reveal() {{ "{sys.executable}" -m reveal "$@"; }}\n'
    return subprocess.run(['bash', '-c', shim + script], cwd=cwd, capture_output=True, text=True, encoding='utf-8')


@pytest.mark.parametrize('source,exit_code', [
    ('API_KEY = "sk-live-9f8a7b6c5d4e3f2a1b0c"\n', 1),
    ('def f():\n    return 1\n', 0),
])
def test_the_pre_commit_hook_blocks_a_hardcoded_key(tmp_path, source, exit_code):
    (tmp_path / 'app.py').write_text(source, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    subprocess.run(['git', 'add', 'app.py'], cwd=tmp_path, check=True)
    done = run(recipe('Pattern 4: Pre-commit Hook Integration'), tmp_path)
    assert done.returncode == exit_code, done.stdout + done.stderr


def test_the_link_cleanup_loop_names_the_broken_link(tmp_path):
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'setup.md').write_text('[old](./old_api.md)\n', encoding='utf-8')
    loop = recipe('Example 4: "Documentation link cleanup"').split('# 2. Fix links')[0]
    done = run(loop, tmp_path)
    assert 'old_api.md' in done.stdout and '1 broken' in done.stdout, done.stdout + done.stderr
