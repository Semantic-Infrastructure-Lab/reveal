"""A link of another scheme is ``other`` in Markdown and never broken, ``//host/x`` is external, and HTML says ``email`` (BACK-3510).

``tel:``, ``ftp:`` and ``//cdn`` links were ``internal`` files that did not exist; HTML called an address ``mailto``.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.routing.uri import _parse_text_links

pytestmark = pytest.mark.cli

# url -> (kind in Markdown, kind in HTML)
KINDS = {
    'tel:+123': ('other', 'tel'),
    'ftp://h/x': ('other', 'relative'),
    'javascript:void': ('other', 'relative'),
    'vscode://file/x': ('other', 'relative'),
    '//cdn.example.com/x.js': ('external', 'external'),
    'https://example.com/a': ('external', 'external'),
    'HTTPS://example.com/b': ('external', 'external'),
    'mailto:a@example.com': ('email', 'email'),
    'MAILTO:b@example.com': ('email', 'email'),
    'nope.md': ('internal', 'relative'),
    '#t': ('internal', 'anchor'),
    '/abs/nope.md': ('internal', 'internal'),
    'note.py:12': ('internal', 'relative'),    # a file and a line: no scheme has a dot here
    'C:/x/nope.md': ('internal', 'relative'),  # a drive, not a scheme
}


@pytest.fixture
def pages(tmp_path):
    markdown, html = tmp_path / 'a.md', tmp_path / 'a.html'
    markdown.write_text('# T\n\n' + ''.join(f'[x]({url})\n' for url in KINDS), encoding='utf-8', newline='\n')
    html.write_text('<html><body>\n' + ''.join(f'<a href="{url}">x</a>\n' for url in KINDS) + '</body></html>\n', encoding='utf-8', newline='\n')
    return markdown, html


def links(path, *options):
    result = run(path.as_posix(), '--links', *options, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['structure'].get('links', [])


def test_each_url_has_its_kind_in_markdown_and_html(pages):
    for column, page in enumerate(pages):
        assert {link['url']: link['type'] for link in links(page)} == {url: kinds[column] for url, kinds in KINDS.items()}


def test_text_read_from_a_uri_has_markdowns_kinds():
    text = ''.join(f'[x]({url})\n' for url in KINDS)
    assert {link['url']: link['type'] for link in _parse_text_links(text)} == {url: kinds[0] for url, kinds in KINDS.items()}


def test_only_a_file_or_an_anchor_can_be_broken(pages):
    markdown, html = pages
    files = {'nope.md', '/abs/nope.md', 'note.py:12', 'C:/x/nope.md'}
    assert {link['url'] for link in links(markdown, '--broken-only')} == files
    assert {link['url'] for link in links(markdown) if 'broken' in link} == files | {'#t'}
    assert 'nope.md' in {link['url'] for link in links(html, '--broken-only')} <= files


@pytest.mark.parametrize('kind', ['internal', 'external', 'email', 'other'])
def test_link_type_takes_every_kind_of_markdown(pages, kind):
    assert {link['url'] for link in links(pages[0], '--link-type', kind)} == {url for url, kinds in KINDS.items() if kinds[0] == kind}


def test_link_type_email_lists_the_addresses_of_a_page(pages):
    assert {link['url'] for link in links(pages[1], '--link-type', 'email')} == {'mailto:a@example.com', 'MAILTO:b@example.com'}


def test_an_external_link_without_a_scheme_has_its_domain(pages):
    found = links(pages[0], '--domain', 'cdn.example.com')
    assert [(link['url'], link['domain']) for link in found] == [('//cdn.example.com/x.js', 'cdn.example.com')]
    address = links(pages[0], '--link-type', 'email')
    assert [link['email'] for link in address] == ['a@example.com', 'b@example.com']


def test_text_groups_the_links_by_kind(pages):
    markdown = run(pages[0].as_posix(), '--links').stdout
    assert 'Other (4):' in markdown and '(tel:+123) [BROKEN]' not in markdown and '(nope.md) [BROKEN]' in markdown
    assert 'Email (2):' in run(pages[1].as_posix(), '--links').stdout
