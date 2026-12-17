"""A retired URI query key teaches the same replacement in either key spelling (BACK-2743).

COMMAND_MODEL 'Key spelling': the hyphenated key is canonical and the underscore one its alias. After the cut,
``metrics://D?respect_gitignore=true`` and ``surface://D?source_only=true`` named their replacements, while the
canonical ``?respect-gitignore=`` and ``?source-only=`` got "unsupported control" with none. Both exit 2 either way.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit, pytest.mark.expects_refusal]


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'm.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path.as_posix()


@pytest.mark.parametrize('noun,key,teaches', [
    ('metrics', 'respect{}gitignore=true', '--respect-gitignore on'),
    ('surface', 'source{}only=true', '--tests exclude'),
])
def test_both_spellings_teach_the_replacement(tree, noun, key, teaches):
    for separator in ('-', '_'):
        result = run(f'{noun}://{tree}?{key.format(separator)}')
        said = result.stdout + result.stderr
        assert result.returncode == 2, said
        assert teaches in said and 'unsupported control' not in said, said
