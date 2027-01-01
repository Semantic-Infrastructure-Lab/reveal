"""The type of a value is one word on every outline: JSON's own, as ``reveal json`` says it (BACK-3560, BACK-3543 point 9).

``reveal json`` said ``number`` and ``array`` of values that the outlines of a ``.csv``, an ``.ini`` and an ``.xml`` file
called ``float`` and ``list``.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import EXTENSIONS, sample_name, write_samples
from reveal import api
from reveal.registry import _ANALYZER_REGISTRY
from reveal.utils.type_words import TYPE_WORDS

FILES = {
    't.csv': 'whole,part,flag,text,blank\n2,1.5,yes,abc,\n3,2.5e3,no,def,\n',
    't.ini': '[main]\nwhole = 42\npart = 1.5\npower = 2e3\nflag = off\nitems = a,b\ntext = word\nblank =\n',
    't.properties': 'part=1.5\nitems=a,b\nwhole=42\n',    # no section: read by the second reader of an .ini
    't.xml': '<root><whole>42</whole><part>1.5</part><flag>yes</flag><text>word</text><blank/></root>\n',
}
# A blank value and a column with no value have no JSON word.
NO_VALUE = {'empty', 'unknown'}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8', newline='\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def answer(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def words(name, structure):
    """Each value's name with the word the outline *structure* of file *name* gives for its type."""
    if name.endswith('.csv'):
        return {row['name']: row['type'] for row in structure['schema']}
    if name.endswith('.xml'):
        return {row['tag']: row.get('text_type') for row in structure['children']}
    return {row['name']: row['type'] for row in structure['sections'][0]['keys']}


EXPECTED = {
    't.csv': {'whole': 'integer', 'part': 'number', 'flag': 'boolean', 'text': 'string', 'blank': 'unknown'},
    't.ini': {'whole': 'integer', 'part': 'number', 'power': 'number', 'flag': 'boolean', 'items': 'array', 'text': 'string',
              'blank': 'empty'},
    't.properties': {'part': 'number', 'items': 'array', 'whole': 'integer'},
    't.xml': {'whole': 'integer', 'part': 'number', 'flag': 'boolean', 'text': 'string', 'blank': None},
}


@pytest.mark.parametrize('name', FILES)
def test_an_outline_names_the_type_of_a_value_with_a_json_word(folder, name):
    assert words(name, answer(name)['structure']) == EXPECTED[name]


@pytest.mark.parametrize('name', FILES)
def test_the_api_says_the_same_words(folder, name):
    assert words(name, api.analyze(name)['structure']) == EXPECTED[name]


@pytest.mark.parametrize('key,word', [('part', 'number'), ('items', 'array')])
def test_a_key_read_alone_has_the_word_of_its_outline_row(folder, key, word):
    assert answer('t.ini', f'main.{key}')['value_type'] == word


@pytest.mark.parametrize('key,word', [('whole', 'integer'), ('flag', 'boolean'), ('text', 'string')])
def test_the_words_that_were_json_words_do_not_move(folder, key, word):
    """Control: these were right on every outline."""
    assert {words(name, answer(name)['structure'])[key] for name in ('t.csv', 't.ini', 't.xml')} == {word}


# One value and its word, whatever file it is in (BACK-3570): 1 and 0 were ``boolean`` in an .ini and an .xml.
VALUES = {'1': 'integer', '0': 'integer', '-1': 'integer', '12': 'integer', '1.0': 'number', 'true': 'boolean', 'false': 'boolean', 'word': 'string'}


@pytest.mark.parametrize('text,word', VALUES.items())
def test_one_value_has_one_word_in_every_format(folder, text, word):
    (folder / 'v.csv').write_text(f'a,k\nx,{text}\n', encoding='utf-8')
    (folder / 'v.ini').write_text(f'[s]\nk = {text}\n', encoding='utf-8')
    (folder / 'v.properties').write_text(f'k={text}\n', encoding='utf-8')
    (folder / 'v.xml').write_text(f'<r>\n  <k>{text}</k>\n</r>\n', encoding='utf-8')
    (folder / 'v.json').write_text('{"k": %s}\n' % ('"word"' if text == 'word' else text), encoding='utf-8')
    said = {name: words(name, answer(name)['structure'])['k'] for name in ('v.csv', 'v.ini', 'v.properties', 'v.xml')}
    said['an .ini key read alone'] = answer('v.ini', 's.k')['value_type']
    said['v.json'] = answer('json', 'v.json/k')['value_type']
    assert said == dict.fromkeys(said, word)


@pytest.mark.parametrize('text,ini,xml', [('yes', 'boolean', 'boolean'), ('NO', 'boolean', 'boolean'), ('on', 'boolean', 'string'), ('off', 'boolean', 'string')])
def test_control_the_words_for_true_and_false_stay(folder, text, ini, xml):
    (folder / 'v.ini').write_text(f'[s]\nk = {text}\n', encoding='utf-8')
    (folder / 'v.xml').write_text(f'<r><k>{text}</k></r>\n', encoding='utf-8')
    assert [words(name, answer(name)['structure'])['k'] for name in ('v.ini', 'v.xml')] == [ini, xml]


def value_types(value):
    """Every type word an outline gives beside a value: a row with a value or sample values, and an XML text's."""
    if isinstance(value, dict):
        if 'text_type' in value:
            yield value['text_type']
        if 'type' in value and ({'value', 'sample_values'} & set(value)):
            yield value['type']
        for held in value.values():
            yield from value_types(held)
    elif isinstance(value, list):
        for held in value:
            yield from value_types(held)


def test_no_outline_of_any_extension_names_a_type_as_python_does(tmp_path, monkeypatch):
    """The rule, asked of every registered extension: the next format that names a value's type meets it."""
    write_samples(tmp_path)
    readers = {_ANALYZER_REGISTRY[f'.{kind}']: FILES[f't.{kind}'] for kind in ('csv', 'ini', 'xml')}
    typed = {ext: readers[reader] for ext, reader in _ANALYZER_REGISTRY.items() if reader in readers}
    for ext, text in typed.items():    # the shared samples hold no fraction and no list
        (tmp_path / sample_name(ext)).write_text(text.replace(',', '\t') if ext == '.tsv' else text, encoding='utf-8', newline='\n')
    monkeypatch.chdir(tmp_path)
    found = {ext: set(value_types(answer(sample_name(ext))['structure'])) for ext in EXTENSIONS}
    assert {ext: said for ext, said in found.items() if said - set(TYPE_WORDS) - NO_VALUE} == {}
    assert [ext for ext in typed if 'number' not in found[ext]] == []
