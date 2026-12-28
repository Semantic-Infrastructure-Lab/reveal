"""The names ENV_ADAPTER_GUIDE.md gives as masked are masked, and those it gives as printed are printed (BACK-3305)."""
import re
from pathlib import Path

import pytest

import reveal
from reveal.utils.secrets import has_secret_value, hides_value

GUIDE = Path(reveal.__file__).parent / 'docs' / 'adapters' / 'ENV_ADAPTER_GUIDE.md'


def examples(heading):
    """The code spans of the last column of the table whose first header is *heading*."""
    rows = GUIDE.read_text(encoding='utf-8').split(f'| {heading} |', 1)[1].split('\n\n', 1)[0].splitlines()[2:]
    return [span for row in rows for span in re.findall(r'`([^`]+)`', row.rstrip(' |').rsplit(' | ', 1)[1])]


@pytest.mark.parametrize('heading, count, masked', [
    ('A name is masked when it', 20, True), ('A name is printed when it', 8, False)])
def test_the_guides_names_are_what_the_code_does(heading, count, masked):
    names = examples(heading)
    assert len(names) >= count  # the table was found and read
    assert [name for name in names if hides_value(name) is not masked] == []


def test_the_guides_values_are_masked_under_a_plain_name():
    pairs = [text.partition('=')[::2] for text in examples('Whatever its name, a value is masked when it')]
    assert len(pairs) >= 5
    assert [name for name, value in pairs if not has_secret_value(value.replace('...', 'a1b2c3d4e5'))] == []
    assert hides_value('X') is hides_value('CI_LOGIN') is False
