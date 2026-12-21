"""A blank option value exits 2 naming the option (found by the release sweep, BACK-2934; the rule is BACK-2882's).

``reveal markdown . --sort "$FIELD"`` with FIELD unset answered as if no sort were asked for. Eight options still did.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]

CASES = [('ast', 'src', '--sort'), ('json', 'j.json/a', '--sort'), ('markdown', '.', '--sort'),
         ('markdown', '.', '--columns'), ('patches', 'tests', '--target'),
         ('ast', 'src', '--kind'), ('imports', 'src', '--root')]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for name, text in {'src/a.py': 'def f():\n    pass\n', 'j.json': '{"a": [{"b": 2}, {"b": 1}]}\n',
                       'd.md': '---\nstatus: x\n---\n# T\n',
                       'tests/test_a.py': "from unittest.mock import patch\n\n\n@patch('a.g')\ndef test_f(m):\n    pass\n"}.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('noun,target,flag', CASES)
@pytest.mark.parametrize('blank', ['', ' '])
def test_a_blank_value_is_refused(tree, noun, target, flag, blank):
    result = run(noun, target, f'{flag}={blank}')
    assert result.returncode == 2, result.stdout
    assert f'{flag[2:]} needs a value: {flag}' in result.stderr


def test_the_lint_fields_list_too(tree):
    result = run('markdown', '.', '--view', 'lint', '--lint-fields=')
    assert result.returncode == 2 and 'lint-fields needs a value' in result.stderr


@pytest.mark.parametrize('args', [
    ('ast', 'src', '--sort=-lines'), ('json', 'j.json/a', '--sort=b'), ('markdown', '.', '--sort=status'),
    ('markdown', '.', '--columns=status'), ('patches', 'tests', '--target=a'), ('patches', 'tests'),
    ('markdown', '.', '--view', 'lint', '--lint-fields=status'),
])
def test_control_a_real_value_is_read(tree, args):
    assert run(*args).returncode == 0
