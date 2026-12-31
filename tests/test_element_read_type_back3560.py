"""An element read's ``type`` says what the answer is, ``code_element``, in every format (BACK-3560): ``reveal t.ini SECTION.KEY`` put
the type of the key's value there, so the answer to one request was a ``boolean`` or an ``integer``."""

import json

import pytest

from conftest import _run_reveal_in
from outline_samples import EXTENSIONS, sample_name, write_samples

SETTINGS = '[server]\nport = 8080\nratio = 0.5\nhost = local\ndebug = yes\nhosts = a, b\n'
# The key-value formats, each with the value at s.k.
KEYED = {'a.toml': '[s]\nk = 8080\n', 'a.yaml': 's:\n  k: 8080\n', 'a.json': '{"s": {"k": 8080}}\n',
         'a.ini': '[s]\nk = 8080\n', 'a.cfg': '[s]\nk = 8080\n'}


def _read(root, *request):
    result = _run_reveal_in(root, *request, '--format', 'json')
    return result.returncode, json.loads(result.stdout)


@pytest.mark.parametrize('key, value, word', [
    ('port', '8080', 'integer'), ('ratio', '0.5', 'number'), ('host', 'local', 'string'), ('debug', 'yes', 'boolean'),
    ('hosts', 'a, b', 'array')])
def test_an_ini_key_says_its_value_type_beside_the_answers_type(tmp_path, key, value, word):
    (tmp_path / 't.ini').write_text(SETTINGS, encoding='utf-8')
    code, answer = _read(tmp_path, 't.ini', f'server.{key}')
    assert (code, answer['type'], answer['value_type'], answer['value']) == (0, 'code_element', word, value)


@pytest.mark.parametrize('name', KEYED)
def test_a_key_of_every_key_value_format_is_an_element(tmp_path, name):
    (tmp_path / name).write_text(KEYED[name], encoding='utf-8')
    code, answer = _read(tmp_path, name, 's.k')
    assert (code, answer['type'], answer['name']) == (0, 'code_element', 's.k')


def test_every_element_an_outline_offers_is_read_as_an_element(tmp_path):
    """The rule, over a sample of every format reveal reads."""
    write_samples(tmp_path)
    read, wrong = 0, {}
    for ext in EXTENSIONS:
        name = sample_name(ext)
        _, outline = _read(tmp_path, name)
        for names in (outline['meta'].get('extractable') or {}).get('elements', {}).values():
            for element in names[:2]:
                code, answer = _read(tmp_path, name, element)
                read += 1
                if code == 0 and answer['type'] != 'code_element':
                    wrong[name, element] = answer['type']
    assert wrong == {} and read > 40, read
