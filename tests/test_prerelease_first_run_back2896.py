"""What a new user meets first, found in the 0.136.0 pre-release run (BACK-2896 to BACK-2899, BACK-2675)."""

import json
import subprocess
import sys

import pytest

from reveal.adapters.diff.adapter import DiffAdapter
from reveal.adapters.pack import _get_file_structure
from reveal.errors import RequestValidationError


def _reveal(cwd, *args):
    return subprocess.run([sys.executable, '-m', 'reveal', *args], cwd=cwd, capture_output=True,
                          text=True, encoding='utf-8', timeout=120)


@pytest.fixture
def project(tmp_path):
    pkg = tmp_path / 'pkg'
    pkg.mkdir()
    (pkg / 'a.py').write_text('from pkg import b\n\ndef main():\n    return b.helper()\n', encoding='utf-8')
    (pkg / 'b.py').write_text('def helper():\n    return 1\n', encoding='utf-8')
    return tmp_path


# BACK-2896: calls without a mode names the current flags, not the retired keys.

def test_calls_without_a_mode_names_its_flags(project):
    result = _reveal(project, 'calls', 'pkg')
    assert result.returncode == 2
    assert '--callers NAME' in result.stderr and '--callees NAME' in result.stderr
    assert 'reveal calls pkg --callers' in result.stderr
    for retired in ('target=', 'uncalled', 'modules', 'root=', 'rank=', 'calls://'):
        assert retired not in result.stderr


# BACK-2897: a diff with one side is a usage error (exit 2), and an empty side is not the current directory.

@pytest.mark.parametrize('pair', ['pkg/a.py', 'pkg/a.py:', ':pkg/a.py'])
def test_diff_with_one_side_is_refused(pair):
    with pytest.raises(RequestValidationError, match='requires two sides'):
        DiffAdapter(pair)


@pytest.mark.parametrize('args', [('diff', 'pkg/a.py'), ('diff', 'pkg/a.py:'), ('diff://pkg/a.py',)])
def test_diff_with_one_side_exits_2(project, args):
    result = _reveal(project, *args)
    assert result.returncode == 2, result.stderr
    assert 'reveal diff LEFT RIGHT' in result.stderr


def test_diff_with_one_side_answers_the_invalid_request_document(project):
    result = _reveal(project, 'diff', 'pkg/a.py', '--format', 'json')
    assert result.returncode == 2
    assert [e['code'] for e in json.loads(result.stdout)['meta']['errors']] == ['invalid_request']


def test_diff_with_an_empty_scheme_resource_still_has_two_sides():
    """env:// with no variable is a side; only an empty string is not."""
    adapter = DiffAdapter('env://:env://PATH')
    assert (adapter.left_uri, adapter.right_uri) == ('env://', 'env://PATH')


# BACK-2898: stats:// and classify:// answer from metrics unchanged ("the same answer"), so their options are metrics'
# options and note metrics' replacements; the scheme note alone dropped them.

@pytest.mark.until_cut
@pytest.mark.parametrize('uri, kept', [
    ('stats://pkg?min_lines=3', "--where 'lines>=N'"),
    ('stats://pkg?hotspots=true&top=2', '--view hotspots'),
    ('stats://pkg?no_churn', '--churn off'),
    ('classify://pkg?min_lines=3', "--where 'lines>=N'"),
])
def test_retired_scheme_note_keeps_the_options(project, uri, kept):
    result = _reveal(project, uri)
    notes = [line for line in result.stderr.splitlines() if line.startswith('note:')]
    assert any(kept in line for line in notes), notes
    assert any(line.startswith(f"note: {uri.split('://')[0]}:// is deprecated") for line in notes), notes


@pytest.mark.until_cut
def test_retired_scheme_note_without_options_is_unchanged(project):
    result = _reveal(project, 'stats://pkg')
    assert [line for line in result.stderr.splitlines() if line.startswith('note:')] == [
        'note: stats:// is deprecated and works until 1.0; use reveal metrics <path> (the same figures; exits 3 on a partial scan).']


# BACK-2675: pack's structure tier reads markdown and HTML.

@pytest.mark.parametrize('name, text, expected', [
    ('guide.md', '# Guide\n\n## Install\nsee [x](a.py)\n', 'Install'),
    ('page.html', '<html><head><title>T</title></head><body><h1>Hi</h1></body></html>\n', 'T'),
])
def test_pack_structure_reads_markdown_and_html(tmp_path, name, text, expected):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    structure = _get_file_structure(str(path))
    assert structure and 'structure analysis failed' not in structure
    assert expected in structure


def test_pack_content_has_no_failed_markdown_file(project):
    (project / 'auth.md').write_text('# Auth\n\n## Login\nsee [x](pkg/a.py)\n', encoding='utf-8')
    result = _reveal(project, 'pack', '.', '--content', '--focus', 'auth', '--format', 'json')
    assert result.returncode == 0, result.stderr
    content = {row['file']: row for row in json.loads(result.stdout)['content']}
    assert content['auth.md']['content_type'] == 'structure'
    assert 'Login' in content['auth.md']['content']
    assert 'Structure analysis failed' not in result.stderr


# BACK-2899: a help guide starts with its text, not an HTML comment.

@pytest.mark.parametrize('topic', ['git', 'calls', 'markdown', 'benchmarks'])
def test_help_guide_starts_with_its_text(project, topic):
    result = _reveal(project, 'help', topic)
    assert result.returncode == 0
    assert '<!--' not in result.stdout
    assert result.stdout.lstrip().startswith('#')
