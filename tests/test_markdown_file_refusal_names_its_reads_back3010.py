"""A markdown FILE refused a control names its own reads, not the code-element controls (BACK-3010).

``reveal README.md --view links --limit 2`` said "supported controls: --view, --kind, --in-loops, --state ... Use --varflow
NAME": a markdown file has none of those. It reads --section, --links, --code and --frontmatter, and the link graph is
the markdown noun's (``reveal markdown DIR --view links``).
"""
from conftest import _run_reveal_direct


def _readme(tmp_path, monkeypatch):
    (tmp_path / 'README.md').write_text('# T\n\n[a](b.md)\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def test_a_markdown_file_names_its_own_reads(tmp_path, monkeypatch):
    _readme(tmp_path, monkeypatch)
    result = _run_reveal_direct('README.md', '--view', 'links', '--limit', '2')
    assert result.returncode == 2
    assert "unsupported control '--limit'" in result.stderr
    for read in ('--section', '--links', '--frontmatter', 'reveal markdown'):
        assert read in result.stderr, result.stderr
    for code_only in ('--varflow', '--in-loops', '--transitive'):
        assert code_only not in result.stderr, result.stderr


def test_a_code_file_still_names_the_element_controls(tmp_path, monkeypatch):
    (tmp_path / 'm.py').write_text('def f():\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct('m.py', 'f', '--view', 'links', '--limit', '2')
    assert result.returncode == 2
    assert '--varflow' in result.stderr, result.stderr
