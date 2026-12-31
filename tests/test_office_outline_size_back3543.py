"""``--outline`` prints a row's ``size`` as its lines, so a picture's bytes are left out of the row text prints (BACK-3543 point 23)."""
import pytest

from conftest import _run_reveal_direct as run
from test_outline_office_rows_back3543 import PARTS, write_archive

pytestmark = pytest.mark.cli


@pytest.mark.parametrize('name, picture', [('a.pptx', 'b.jpg (JPG, 3.0 B)'), ('a.odp', 'a.png (PNG, 1.0 B)')])
def test_a_pictures_bytes_are_not_called_lines(tmp_path, monkeypatch, name, picture):
    monkeypatch.chdir(tmp_path)
    write_archive(tmp_path / name, PARTS[name])
    listed = [line for line in run(name, '--outline').stdout.splitlines() if picture in line]
    assert listed == [f'{picture} ({name}:1)']
