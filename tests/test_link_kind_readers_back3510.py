"""Every reader that asks whether a link names a file asks ``utils.links.link_kind`` (BACK-3510): ``--related``, L002 and V009 each had
a list of schemes of its own, so ``ftp:`` was a missing file to two of them and ``HTTPS:`` was no web page to L002.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.rules.links.L002 import L002
from reveal.rules.validation.V009 import V009

pytestmark = pytest.mark.cli

NOT_FILES = ['https://h/x.md', 'HTTPS://h/x.md', 'http://h/x.md', '//h/y.md', 'mailto:a@b.c', 'MAILTO:a@b.c', 'ftp://h/x.md', 'tel:12', 'vscode://file/x.md']
FILES = ['gone.md', '../gone.md', '/gone/x.md', 'C:/x/gone.md', '12:30.md']


def test_related_lists_files_only(tmp_path):
    page = tmp_path / 'a.md'
    page.write_text('---\nrelated:\n' + ''.join(f'  - "{url}"\n' for url in NOT_FILES + FILES) + '---\n# T\n', encoding='utf-8', newline='\n')
    result = run(page.as_posix(), '--related', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert [(row['path'], row['exists']) for row in json.loads(result.stdout)['structure']['related']] == [(url, False) for url in FILES]


def test_l002_asks_for_every_web_page(tmp_path, monkeypatch):
    """``//h/y`` has no scheme to ask with, so it is left out as before."""
    asked = []
    monkeypatch.setattr(L002, '_is_broken_link', lambda self, url: (asked.append(url), (True, 'http_error', 404))[1])
    links = [{'text': 't', 'url': url, 'line': number} for number, url in enumerate(NOT_FILES + FILES, 1)]
    found = L002().check((tmp_path / 'a.md').as_posix(), {'links': links}, '')
    assert sorted(asked) == ['HTTPS://h/x.md', 'http://h/x.md', 'https://h/x.md']
    assert sorted(detection.line for detection in found) == [1, 2, 3]


def test_l002_suggests_a_url_it_changed():
    assert L002()._get_url_variant_suggestions('HTTP://h.example/x') == ['Try HTTPS: https://h.example/x', 'Try with www: http://www.h.example/x']


def test_v009_checks_files_only():
    text = ''.join(f'[x]({url})\n' for url in [*NOT_FILES, '#anchor', *FILES])
    assert [link['target'] for link in V009()._extract_markdown_links(text)] == FILES
