"""``imports FILE --importers`` says "at least N" when a directory it could not read might hold more (BACK-2952).

The warning above the count said the analysis was incomplete, and the count line said ``Importers of lib.py: 1`` as if it
were the whole answer (the retired ``depends://`` text said "observed"). Text only: the JSON ``count`` is the number of
importers found, and ``analysis_incomplete`` already says it is a floor. Precedent: BACK-2649 ("at least N").
"""
import os
import stat

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'lib.py').write_text('X = 1\n', encoding='utf-8')
    (tmp_path / 'ok').mkdir()
    (tmp_path / 'ok' / 'a.py').write_text('import lib\n', encoding='utf-8')
    (tmp_path / 'locked').mkdir()
    (tmp_path / 'locked' / 'b.py').write_text('import lib\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    yield tmp_path
    os.chmod(tmp_path / 'locked', stat.S_IRWXU)  # so the tmp tree can be removed


@pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), reason='needs an unreadable directory')
def test_the_count_is_a_floor_when_a_directory_could_not_be_read(project):
    os.chmod(project / 'locked', 0)
    result = _run_reveal_direct('imports', 'lib.py', '--importers')
    assert result.returncode == 3
    assert 'Importers of lib.py: at least 1' in result.stdout, result.stdout


def test_a_complete_scan_prints_the_plain_count(project):
    result = _run_reveal_direct('imports', 'lib.py', '--importers')
    assert result.returncode == 0
    assert 'Importers of lib.py: 2' in result.stdout, result.stdout
    assert 'at least' not in result.stdout
