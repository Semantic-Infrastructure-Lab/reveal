"""``--links --format grep`` prints its rows and nothing else (BACK-3554): a heading and a blank line stood before each kind of
link, so a script that split the lines at ``:`` met lines that are no row. The lines of ``--format grep`` freeze at 1.0."""

import pytest

from conftest import _run_reveal_in

FILES = {
    'a.md': '# T\n[a](http://x.com/1) [b](gone.md) [c](#t)\n\n## U\n[d](mailto:a@b.c) ![i](p.png)\n',
    'a.html': '<html><body>\n<a href="http://x.com">f</a>\n<a href="/q">F</a>\n</body></html>\n',
}
# By kind, in the order the text lists them.
ROWS = {
    'a.md': ['a.md:2:http://x.com/1', 'a.md:2:gone.md', 'a.md:2:#t', 'a.md:5:p.png', 'a.md:5:mailto:a@b.c'],
    'a.html': ['a.html:2:http://x.com', 'a.html:3:/q'],
}


@pytest.fixture
def pages(tmp_path):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('name', FILES)
def test_grep_prints_one_row_per_link_and_nothing_else(pages, name):
    result = _run_reveal_in(pages, name, '--links', '--format', 'grep')
    assert (result.returncode, result.stdout.split('\n')) == (0, [*ROWS[name], ''])


@pytest.mark.parametrize('name', FILES)
def test_text_keeps_a_heading_for_each_kind(pages, name):
    """The control."""
    lines = _run_reveal_in(pages, name, '--links').stdout.splitlines()
    assert '  External (1):' in lines and any(line.startswith('  Internal (') for line in lines)
