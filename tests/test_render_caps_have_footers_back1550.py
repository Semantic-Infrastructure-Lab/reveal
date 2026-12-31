"""BACK-1550: a text list cut below what the result holds says how many it left out."""
from pathlib import Path

from reveal.rendering.adapters.overview import OverviewRenderer
from reveal.adapters.git.renderer import GitRenderer
from reveal.utils.query_control import omitted_line

BASE = Path('/p')


def _out(capsys):
    return capsys.readouterr().out


def test_omitted_line():
    assert omitted_line(10, 10) == '' and omitted_line(3, 5) == ''
    assert omitted_line(10, 5) == '  ... and 5 more (--format json lists all)'
    assert omitted_line(10, 5, '    ').startswith('    ... and 5 more')


def test_overview_discloses_graph_bounds(tmp_path, capsys):
    from reveal.adapters.overview import OverviewAdapter
    for index in range(6):
        folder = tmp_path / f'part{index}'
        folder.mkdir()
        (folder / 'entry.py').write_text('from .leaf import VALUE\n', encoding='utf-8')
        (folder / 'leaf.py').write_text('VALUE=1\n', encoding='utf-8')
    result = OverviewAdapter(str(tmp_path), 'top=2').get_structure()
    body = OverviewRenderer.render_structure(result)
    assert body.count('Most imported files  (showing 2 of 6 observed)') == 1
    assert body.count('Active entrypoint candidates  (showing 2 of 6 observed)') == 1
    assert body.count('Major components  (showing 2 of 6 observed)') == 1
    full = OverviewAdapter(str(tmp_path), 'top=20').get_structure()
    assert 'showing 6 of 6 observed' in OverviewRenderer.render_structure(full)
    assert not _out(capsys)


def test_git_blame_key_hunks(capsys):
    hunks = [{'lines': {'start': i * 10, 'count': 10 - i},
              'commit_info': {'hash': f'h{i}', 'date': '2026-10-07', 'author': 'a', 'message': 'm'}}
             for i in range(8)]
    GitRenderer._render_key_hunks(hunks)
    assert '... and 3 more' in _out(capsys)
    GitRenderer._render_key_hunks(hunks[:5])
    assert 'more' not in _out(capsys)
