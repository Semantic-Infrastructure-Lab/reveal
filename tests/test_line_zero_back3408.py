"""Lines are numbered from 1: an address with a line 0 exits 2, as a reversed range does (BACK-3408).

``:5-0`` read the element at line 5 and ``:0`` the file's first lines, both exit 0.
"""
import json

import pytest

import reveal
from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

FILES = {
    'a.py': 'import os\n\n\ndef first():\n    return 1\n\n\ndef second():\n    return 2\n',
    'a.md': '# T\n\ntext\n\n## U\n\nmore\n',
    'a.txt': 'one\ntwo\nthree\nfour\nfive\n',
    'a.csv': 'a,b\n1,2\n3,4\n5,6\n7,8\n',
    'a.yaml': 'a: 1\nb: 2\nc: 3\nd: 4\ne: 5\n',
}


@pytest.fixture
def folder(tmp_path):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8', newline='\n')
    return tmp_path


@pytest.mark.parametrize('name', FILES)
@pytest.mark.parametrize('address', [':0', ':5-0', ':0-0', ':0-3', ':00'])
def test_an_address_with_a_line_0_exits_2(folder, name, address):
    path = (folder / name).as_posix()
    text = run(path, address)
    assert (text.returncode, text.stdout) == (2, ''), text.stdout
    assert address in text.stderr and 'from 1' in text.stderr
    document = json.loads(run(path, address, '--format', 'json').stdout)
    assert address in document['error'] and document['meta']['errors'][0]['code'] == 'invalid_request'


@pytest.mark.parametrize('options', [('--scope',), ('--around', '2'), ('--view', 'boundary'), ('--view', 'flow')])
@pytest.mark.parametrize('address', [':0', ':5-0'])
def test_an_element_view_refuses_it_too(folder, options, address):
    result = run((folder / 'a.py').as_posix(), address, *options)
    assert (result.returncode, result.stdout) == (2, ''), result.stdout
    assert 'from 1' in result.stderr


def test_the_python_api_raises(folder):
    with pytest.raises(ValueError, match='from 1'):
        reveal.element(str(folder / 'a.py'), ':0')


def test_a_bare_0_is_a_name(folder):
    (folder / 'b.md').write_text('# T\n\n## 0\n\nzero\n', encoding='utf-8')
    assert 'zero' in run((folder / 'b.md').as_posix(), '0').stdout
    missing = run((folder / 'a.py').as_posix(), '0')
    assert (missing.returncode, missing.stdout) == (2, '')


@pytest.mark.parametrize('address, expected', [(':5', 'return 1'), (':4-5', 'def first'), ('5', 'return 1'), (':1', 'import os'), (':10-10', None)])
def test_other_addresses_answer_as_before(folder, address, expected):
    result = run((folder / 'a.py').as_posix(), address)
    assert result.returncode == (0 if expected else 2)
    assert expected is None or expected in result.stdout


def test_a_reversed_range_is_refused_as_before(folder):
    result = run((folder / 'a.py').as_posix(), ':5-3')
    assert result.returncode == 2 and 'Invalid line range 5-3' in result.stderr
