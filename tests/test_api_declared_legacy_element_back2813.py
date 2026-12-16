"""``api.query(URI, ELEMENT)`` on a declared noun answers what ``reveal URI ELEMENT --format json`` answers (BACK-2813).

A positional element that a noun answers (a ``target:NOUN.element`` row) is joined onto the URI by
the CLI's declared route (``legacy_element_resource``: ``help:// quick`` is ``help://quick``, ``diff://A:B NAME`` is
``diff://A:B/NAME``) and answered there, with its walk exclusion, decline, failure mapping and envelope. The API called
the adapter's ``get_element`` itself instead: a second computation of the answer (D21), which lacked the CLI's
``source``/``source_type`` (and diff's ``contract_version``), raised a plain ValueError where the CLI exits 2 on an
element miss, and answered a diff pair the CLI refuses (a file left with a directory right: the child is read as a
file, ruling A2 on BACK-2812).

The diff cases (exclude, the env decline, the file and directory pairs) are in the BACK-2812/2813/2817 diff test
files. The control: reveal:// is not a declared noun, its CLI reads the element through get_element, and both
transports keep answering it that way.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.diff.resolution import DiffTargetNotFoundError

pytestmark = [pytest.mark.component]


def _cli(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """a.py and b.py (files whose f differs) and dB/skip.py (a directory holding h)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('def f():\n    return 2\n', encoding='utf-8')
    (tmp_path / 'dB').mkdir()
    (tmp_path / 'dB' / 'skip.py').write_text('def h(x, y):\n    return 3\n', encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('request_', [('diff://a.py:dB/h',)])
def test_diff_file_left_directory_right_element_is_refused_alike(pair, request_):
    """The accepted cost of ruling A2: with a file left, ``dB/h`` names a file, which is not there (CLI exit 2)."""
    code, cli = _cli(*request_)
    assert code == 2 and cli['error'] == 'File not found: dB/h', cli
    with pytest.raises(DiffTargetNotFoundError, match='^File not found: dB/h$'):
        api.query(*request_)


# --- control: green before and after ---------------------------------------------------------------------------------
