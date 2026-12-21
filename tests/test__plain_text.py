"""Plain-text read: a text file reveal has no analyzer for reads as lines (BACK-3027, Scott 2026-12-17).

``reveal notes.txt``, ``reveal LICENSE`` and ``reveal README.adoc`` exited 2 "No analyzer found". A decodable text file
named directly now shows its lines (a long one gets a hint), and a ``:N-M`` range and ``--grep`` work on it. A binary
file keeps the refusal, and a directory walk does not start counting text files: the read is chosen only for a named
file, never registered for an extension.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

from reveal.analyzers._plain_text import is_plain_text  # noqa: E402
from reveal.api import analyze  # noqa: E402
from reveal.registry import get_analyzer  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def files(tmp_path):
    (tmp_path / 'README.adoc').write_text('= Title\n:toc:\n\nSome text here.\nSecond para line.\n', encoding='utf-8')
    (tmp_path / 'LICENSE').write_text('MIT License\n\nCopyright\n', encoding='utf-8')
    (tmp_path / 'notes.txt').write_text('caf\u00e9 \u2014 ok\n', encoding='utf-8')
    (tmp_path / 'big.log').write_text(''.join(f'log line {n}\n' for n in range(1, 201)), encoding='utf-8')
    (tmp_path / 'blob.bin').write_bytes(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')
    (tmp_path / 'latin.dat').write_bytes('caf\xe9\n'.encode('latin-1'))
    return tmp_path


@pytest.mark.parametrize('name,first', [('README.adoc', '= Title'), ('LICENSE', 'MIT License'), ('notes.txt', 'caf\u00e9')])
def test_a_text_file_shows_its_lines(files, name, first):
    result = run((files / name).as_posix())
    assert result.returncode == 0, result.stderr
    assert f'1  {first}' in result.stdout


def test_a_long_text_file_gets_a_range_hint_not_a_syntax_tree_hint(files):
    result = run((files / 'big.log').as_posix())
    assert result.returncode == 0
    assert 'No structure available (200 lines)' in result.stdout
    assert ':1-50' in result.stdout and '--show-ast' not in result.stdout


def test_a_range_and_grep_read_the_text(files):
    target = (files / 'README.adoc').as_posix()
    ranged = run(target, ':4-5')
    assert ranged.returncode == 0 and 'Some text here.' in ranged.stdout and 'Title' not in ranged.stdout
    grepped = run(target, '--grep', 'para')
    assert grepped.returncode == 0 and '5: Second para line.' in grepped.stdout


def test_the_json_answer_has_no_structure(files):
    result = run((files / 'README.adoc').as_posix(), '--format', 'json')
    document = json.loads(result.stdout)
    assert result.returncode == 0 and document['structure'] == {}
    assert analyze((files / 'README.adoc').as_posix())['structure'] == {}


@pytest.mark.expects_refusal
@pytest.mark.parametrize('name', ['blob.bin', 'latin.dat'])
def test_a_file_that_is_not_utf8_text_is_still_refused(files, name):
    result = run((files / name).as_posix())
    assert result.returncode == 2
    assert 'No analyzer found' in result.stderr


def test_the_read_is_never_registered_so_walks_do_not_count_text_files(files):
    for name in ('README.adoc', 'LICENSE', 'notes.txt', 'big.log'):
        assert get_analyzer((files / name).as_posix()) is None
    result = run('metrics', files.as_posix(), '--format', 'json')
    assert 'plaintext' not in result.stdout


def test_the_sniff_tolerates_a_character_cut_at_its_window(tmp_path):
    path = tmp_path / 'edge.txt'
    path.write_bytes(b'a' * 8191 + '\u00e9'.encode('utf-8'))  # the 2-byte character straddles the 8 KB window
    assert is_plain_text(path.as_posix())


@pytest.mark.expects_refusal
def test_fallback_off_reads_only_with_an_explicit_analyzer(files):
    result = run((files / 'notes.txt').as_posix(), '--fallback', 'off')
    assert result.returncode == 2 and 'No analyzer found' in result.stderr
