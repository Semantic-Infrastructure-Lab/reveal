"""BACK-2149 S3: each metrics `hotspots[]` entry carries the path-only provenance tag.

The tag is ``provenance_for_display_path`` over the entry's file relative to the scan target: ``'test'``,
``'vendor'``, ``'minified'`` or ``'first_party'``, spelled as ``--view provenance`` spells it (BACK-1776; it
was ``None`` for first party, the retired hotspots noun's spelling). It must not depend on
how the target is spelled: the project below sits under an ancestor directory named ``tests``, which a
classification of the spelled path instead of the path under the scan root would tag ``'test'``.
"""
import json
import os

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

# One long function per file makes each a ranked hotspot (score 5); the content does not decide the tag.
HOTSPOT = {
    '.py': 'def long0():\n' + ''.join(f'    v{i} = {i}\n' for i in range(130)) + '    return v0\n',
    '.js': 'function long0() {\n' + ''.join(f'  var v{i} = {i};\n' for i in range(130)) + '  return v0;\n}\n',
}
FILES = {
    'src/core.py': 'first_party',
    'tests/test_core.py': 'test',
    'vendor/lib.py': 'vendor',
    'static/app.min.js': 'minified',
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'tests' / 'proj'
    for rel in FILES:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(HOTSPOT[path.suffix], encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return root


def _tags(*argv):
    result = run(*argv, '--format', 'json', '--respect-gitignore', 'off')
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    return {entry['file']: entry['provenance'] for entry in doc['hotspots']}


def test_every_hotspot_entry_carries_its_path_only_tag(project):
    assert _tags('metrics', 'tests/proj', '--view', 'hotspots', '--limit', '0') == FILES


SPELLINGS = ['relative-from-root', 'inside', 'dot-slash', 'absolute']


def _spelled_target(project, monkeypatch, spelling):
    if spelling == 'inside':
        monkeypatch.chdir(project)
    return {'relative-from-root': 'tests/proj', 'inside': '.', 'dot-slash': './tests/proj',
            'absolute': str(project)}[spelling]


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_the_tag_does_not_depend_on_how_the_target_is_spelled(project, monkeypatch, spelling):
    target = _spelled_target(project, monkeypatch, spelling)
    assert _tags('metrics', target, '--view', 'hotspots', '--limit', '0') == FILES


@pytest.mark.until_cut
@pytest.mark.parametrize('spelling', SPELLINGS)
def test_the_tag_does_not_depend_on_how_the_uri_target_is_spelled(project, monkeypatch, spelling):
    target = _spelled_target(project, monkeypatch, spelling)
    if spelling == 'absolute':
        target = project.as_posix()
    assert _tags(f'metrics://{target}?hotspots=true&top=0') == FILES


def test_a_single_file_target_is_tagged_from_its_own_name(project):
    """The display path of a file target is its name, so an ancestor `tests/` does not make it a test."""
    assert _tags('metrics', os.path.join('tests', 'proj', 'src', 'core.py'), '--view', 'hotspots') == {'core.py': 'first_party'}
    assert _tags('metrics', os.path.join('tests', 'proj', 'tests', 'test_core.py'), '--view', 'hotspots') == {
        'test_core.py': 'test'}


def _view(*argv):
    result = run('metrics', 'tests/proj', *argv, '--format', 'json', '--respect-gitignore', 'off')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_page_and_the_view_keep_their_own_shapes(project):
    """Only hotspots[] entries gain the tag: files[] rows and the provenance view are unchanged."""
    rows = _view()['files']
    assert len(rows) == len(FILES) and all('provenance' not in row for row in rows)
    assert {row['file']: row['provenance'] for row in _view('--view', 'provenance')['files']}['src/core.py'] == 'first_party'


@pytest.mark.until_cut
def test_the_hotspots_flag_page_keeps_untagged_file_rows(project):
    doc = _view('--hotspots')
    assert doc['hotspots'] and doc['files'] and all('provenance' not in row for row in doc['files'])


def test_text_appends_the_tag_to_tagged_files_only(project):
    out = run('metrics', 'tests/proj', '--view', 'hotspots', '--limit', '0', '--respect-gitignore', 'off').stdout
    lines = {line.split('. ', 1)[1] for line in out.splitlines() if line[:1].isdigit() and '. ' in line}
    assert lines == {'src/core.py', 'tests/test_core.py  [test]', 'vendor/lib.py  [vendor]',
                     'static/app.min.js  [minified]'}
