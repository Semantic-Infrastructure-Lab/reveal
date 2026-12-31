"""L001 reads what a link names from utils.links.link_kind: a link that names no file is never a broken file (BACK-3510)."""
import json
import subprocess
import sys

import pytest

NOT_FILES = ['tel:+123', 'sms:123', 'javascript:void', 'data:text/plain,hi', 'vscode://file/x', 'MAILTO:a@b.c', 'HTTP://x.y', '//cdn.test/x']


def _l001(folder, text):
    (folder / 'a.md').write_text(text, encoding='utf-8')
    done = subprocess.run([sys.executable, '-m', 'reveal', 'check', 'a.md', '--select', 'L001', '--format', 'json'], cwd=folder,
                          capture_output=True, text=True, encoding='utf-8', timeout=60)
    return [row['line'] for entry in json.loads(done.stdout)['files'] for row in entry['detections']]


@pytest.mark.parametrize('url', NOT_FILES)
def test_a_link_that_names_no_file_is_not_broken(tmp_path, url):
    assert _l001(tmp_path, f'# Top\n\n[a]({url})\n') == []
    assert _l001(tmp_path, f'# Top\n\n[a][r]\n\n[r]: {url}\n') == []  # a reference definition, L001's own reader


@pytest.mark.parametrize('url', ['gone.md', '#nope', 'C:/x/y.md', '12:30.md'])
def test_a_link_to_a_missing_file_or_anchor_still_is(tmp_path, url):
    assert _l001(tmp_path, f'# Top\n\n[a]({url})\n') == [3]
