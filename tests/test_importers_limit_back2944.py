"""BACK-2944: ``--limit`` caps the rows of an importers answer, as ``depends://?top=`` did (COMMAND_MODEL "Caps")."""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path):
    """``hub.py`` has 25 importers; 24 other modules have one importer each."""
    (tmp_path / 'pyproject.toml').write_text('', encoding='utf-8')
    (tmp_path / 'hub.py').write_text('X = 1\n', encoding='utf-8')
    for i in range(25):
        (tmp_path / f'u{i:02}.py').write_text('from hub import X\n', encoding='utf-8')
    for i in range(24):
        (tmp_path / f'top{i:02}.py').write_text(f'import u{i:02}\n', encoding='utf-8')
    return tmp_path


def _json(*args):
    return json.loads(_run_reveal_direct('imports', *args, '--format', 'json').stdout)


def _cuts(document):
    return [w for w in document['meta']['warnings'] if w['type'] == 'truncated']


def test_one_files_importers_are_capped_and_the_total_is_kept(project):
    full = _json(str(project / 'hub.py'), '--importers')
    capped = _json(str(project / 'hub.py'), '--importers', '--limit', '2')
    assert capped['importers'] == full['importers'][:2]
    assert capped['count'] == full['count'] == 25
    assert capped['count_under_path'] == full['count_under_path']
    assert len(_cuts(capped)) == 1 and not _cuts(full)
    assert '25' in _run_reveal_direct('imports', str(project / 'hub.py'), '--importers', '--limit', '2').stdout


def test_the_directory_summary_is_capped_and_the_total_is_kept(project):
    full = _json(str(project), '--importers')
    capped = _json(str(project), '--importers', '--limit', '2')
    assert capped['entries'] == full['entries'][:2]
    assert capped['total'] == full['total'] == 25
    assert len(_cuts(capped)) == 1


@pytest.mark.parametrize('limit', ['0', '100'])
def test_a_limit_that_cuts_nothing_shows_every_module_in_text(project, limit):
    """Text shows 20 modules by default; a requested cap replaces that display default."""
    text = _run_reveal_direct('imports', str(project), '--importers', '--limit', limit).stdout
    assert 'more modules' not in text and 'u23.py' in text


def test_without_a_limit_text_still_shows_twenty_modules(project):
    assert '5 more modules' in _run_reveal_direct('imports', str(project), '--importers').stdout


def test_a_capped_empty_list_still_reads_as_none_found(project):
    text = _run_reveal_direct('imports', str(project / 'top00.py'), '--importers', '--limit', '2').stdout
    assert 'No importers found.' in text
