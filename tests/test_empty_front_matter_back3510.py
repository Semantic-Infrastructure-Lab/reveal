"""BACK-3510, BACK-3543 point 14 (Scott 2026-12-30): a front matter block with no fields is ``empty_frontmatter``.

``markdown --view lint`` called it ``malformed_yaml``, though its YAML is fine, beside ``no_frontmatter`` for a file with no
block. ``--validate-schema`` (rule F002) already calls the same block empty, so the two are compared on each spelling of it.
"""
import json

import pytest

from conftest import _run_reveal_direct

EMPTY = {
    'nothing': '---\n---\n# A\n',
    'blank-lines': '---\n\n\n---\n# A\n',
    'comment': '---\n# title: later\n---\n# A\n',
    'null': '---\nnull\n---\n# A\n',
    'no-keys': '---\n{}\n---\n# A\n',
}
OTHERS = {
    'none': ('# A\n', 'no_frontmatter'),
    'not-yaml': ('---\ntitle: "open\n---\n# A\n', 'malformed_yaml'),
    'a-list': ('---\n- a\n---\n# A\n', 'malformed_yaml'),
    'never-closed': ('---\ntitle: A\n\n# A\n', 'malformed_yaml'),
    'good': ('---\ntitle: A\n---\n# A\n', None),
}


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def write(text):
        (tmp_path / 'page.md').write_text(text, encoding='utf-8')
        return 'page.md'
    return write


def _issues(*words):
    run = _run_reveal_direct('markdown', '.', '--view', 'lint', *words, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)['issues']


@pytest.mark.parametrize('spelling', sorted(EMPTY))
def test_a_block_with_no_fields_is_empty_front_matter(page, spelling):
    row = {'file': page(EMPTY[spelling]), 'issue': 'empty_frontmatter', 'detail': None}
    assert _issues() == [row]
    assert _issues('--lint-fields', 'title') == [row], 'one issue for one file, as a file with no block has'


@pytest.mark.parametrize('spelling', sorted(EMPTY))
def test_validate_schema_calls_the_same_block_empty(page, spelling):
    run = _run_reveal_direct(page(EMPTY[spelling]), '--validate-schema', 'hugo')
    assert 'F002 Front matter is empty' in run.stdout, run.stdout + run.stderr


@pytest.mark.parametrize('case', sorted(OTHERS))
def test_sibling_the_other_words_keep_their_meaning(page, case):
    text, issue = OTHERS[case]
    page(text)
    assert [row['issue'] for row in _issues()] == ([issue] if issue else [])


def test_text_and_grep_say_the_word(page):
    page(EMPTY['nothing'])
    assert '  page.md  [empty frontmatter]\n' in _run_reveal_direct('markdown', '.', '--view', 'lint').stdout
    assert _run_reveal_direct('markdown', '.', '--view', 'lint', '--format', 'grep').stdout == 'page.md\tempty_frontmatter\n'


def test_the_schema_page_lists_every_word():
    run = _run_reveal_direct('help://schemas/markdown')
    line = next(line for line in run.stdout.split('\n') if line.strip().startswith('markdown_frontmatter_lint'))
    assert all(word in line for word in ('no_frontmatter', 'empty_frontmatter', 'malformed_yaml', 'missing_fields')), line
