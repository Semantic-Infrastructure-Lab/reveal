"""The JSON of a file outline has one shape, whatever the file is (BACK-3499).

``type`` was a parser's name (``python``, ``dynamichaskell``, ``terraform``), ``analyzer.language`` was null for every
built-in, and the formats whose analyzer builds an enveloped result printed a second ``contract_version``, ``type``,
``source`` and ``meta`` under ``structure``: a warning or a confidence in that ``meta`` was said nowhere else.
The rules are asked of every registered extension, on each way to the document.
"""
import json
import tempfile

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import EXTENSIONS, LOST_SHEET, sample_name, write_archive, write_samples
from reveal import api
from reveal.introspection import resolve_language

ENVELOPE = {'contract_version', 'type', 'source', 'source_type', 'meta', 'error'}
OPEN_NGINX = 'http {\n  server {\n    listen 80;\n    location / {\n      root /a;\n    }\n'
BROKEN = {'open.conf': OPEN_NGINX, 'half.tf': 'resource "a" "b" {\n', 'half.jsonl': '{"a": 1}\nnope\n', 'bad.xml': '<root></bad>',
          'bad.csv': 'column\n' + 'x' * 131073, 'bad.ipynb': '{"cells": [}', 'bad.docx': 'not zip'}


@pytest.fixture(scope='module')
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp('outlines')
    root.joinpath('missing.txt').write_text('\n'.join(write_samples(root)), encoding='utf-8')
    for name, text in BROKEN.items():
        (root / name).write_text(text, encoding='utf-8', newline='\n')
    write_archive(root / 'lost.xlsx', LOST_SHEET)
    return root


@pytest.fixture(autouse=True)
def in_folder(folder, monkeypatch):
    monkeypatch.chdir(folder)


def outline(name, *options):
    return json.loads(run(name, *options, '--format', 'json').stdout)


def paths_of(value, key, at=''):
    """Where *key* stands in *value*, at any depth."""
    if isinstance(value, dict):
        return ([f'{at}.{key}'] if key in value else []) + [
            found for name, held in value.items() for found in paths_of(held, key, f'{at}.{name}')]
    if isinstance(value, list):
        return [found for index, held in enumerate(value) for found in paths_of(held, key, f'{at}[{index}]')]
    return []


def shape_faults(document):
    """What is wrong with *document* as a file outline, apart from its type."""
    analyzer = document.get('analyzer') or {}
    word = analyzer.get('language')
    faults = []
    if set(analyzer) != {'type', 'language'}:
        faults.append(f'analyzer keys {sorted(analyzer)}')
    # A format reveal has no language page for (docx) is named by its extension.
    if not word or (resolve_language(word)[2] and f'.{word}' not in EXTENSIONS):
        faults.append(f'analyzer.language {word!r}')
    if paths_of(document, 'contract_version') != ['.contract_version']:
        faults.append('a second contract_version')
    faults += [f'structure.{key}' for key in sorted(ENVELOPE & set(document['structure']))]
    if tempfile.gettempdir() in json.dumps(document):
        faults.append('a temp path')
    return faults


def test_every_registered_extension_has_a_sample(folder):
    assert len(EXTENSIONS) > 70
    assert (folder / 'missing.txt').read_text(encoding='utf-8') == ''


@pytest.mark.parametrize('ext', EXTENSIONS)
def test_a_file_outline_is_a_file_structure_that_names_its_language(ext):
    document = outline(sample_name(ext))
    assert document['type'] == 'file_structure'
    assert shape_faults(document) == []


@pytest.mark.parametrize('ext', EXTENSIONS)
def test_the_python_api_gives_the_same_document(ext):
    name = sample_name(ext)
    document = json.loads(json.dumps(api.analyze(name), default=str))
    assert document['type'] == 'file_structure' and shape_faults(document) == []
    assert document == outline(name)


def test_a_list_holds_the_same_documents(monkeypatch):
    import io
    names = [sample_name(ext) for ext in EXTENSIONS]
    monkeypatch.setattr('sys.stdin', io.StringIO('\n'.join(names)))
    entries = json.loads(run('--stdin', '--format', 'json').stdout)['results']
    assert [entry['request'] for entry in entries] == names
    faults = {entry['request']: [entry['data']['type'], *shape_faults(entry['data'])] for entry in entries}
    assert faults == {name: ['file_structure'] for name in names}


@pytest.mark.parametrize('ext, word', [('.tf', 'hcl'), ('.hcl', 'hcl'), ('.proto', 'proto'), ('.tsx', 'tsx'), ('.ts', 'typescript'),
                                       ('.hs', 'haskell'), ('.m', 'objc'), ('.csv', 'csv'), ('.xml', 'xml'), ('.docx', 'docx')])
def test_the_word_for_a_language(ext, word):
    if ext not in EXTENSIONS:
        pytest.skip(f'the installed language pack reads no {ext}')
    assert outline(sample_name(ext))['analyzer']['language'] == word


def test_the_analyzer_that_read_the_file_names_the_language_not_its_extension(folder):
    """A ``.h`` that holds C++ and a ``.conf`` that is nginx's: the extension alone says C and INI."""
    (folder / 'k.h').write_text('class K { public: void m() {} };\n', encoding='utf-8')
    (folder / 'web.conf').write_text('server {\n  listen 80;\n}\n', encoding='utf-8')
    assert outline('k.h')['analyzer']['language'] == 'cpp'
    assert outline('web.conf')['analyzer']['language'] == 'nginx'


@pytest.mark.parametrize('name, types, confidence, parse_mode', [
    ('open.conf', ['unbalanced_braces'], 0.5, 'regex'),
    ('lost.xlsx', ['sheet_parse_failed', 'analysis_incomplete'], 0.0, None),
    ('half.tf', [], 0.5, 'tree_sitter_partial'),
    ('half.jsonl', [], 0.5, None),
    ('sample.toml', [], 1.0, 'tree_sitter_full'),
])
def test_what_the_analyzer_said_of_its_own_reading_is_in_meta(name, types, confidence, parse_mode):
    meta = outline(name)['meta']
    assert [warning['type'] for warning in meta['warnings']] == types
    assert (meta.get('confidence'), meta.get('parse_mode')) == (confidence, parse_mode)
    assert meta['errors'] == []


def test_a_cut_is_said_once_beside_the_analyzers_own_warning(folder):
    (folder / 'two.conf').write_text('server {\n  listen 80;\n}\n' * 2 + OPEN_NGINX, encoding='utf-8')
    meta = outline('two.conf', '--head', '1')['meta']
    assert sorted(warning['type'] for warning in meta['warnings']) == ['truncated', 'unbalanced_braces']


@pytest.mark.parametrize('name', ['bad.xml', 'bad.csv', 'bad.ipynb', 'bad.docx'])
def test_a_failed_parse_is_said_at_the_top_only(name):
    document = outline(name)
    assert document['type'] == 'file_structure' and shape_faults(document) == []
    assert isinstance(document['error'], str) and paths_of(document, 'error') == ['.error']


@pytest.mark.parametrize('ext', ['.py', '.go', '.toml', '.xlsx'])
def test_a_typed_outline_has_one_type(ext):
    assert outline(sample_name(ext), '--typed')['type'] == 'typed_structure'


def test_a_plugin_that_names_no_language_is_named_by_its_format(folder, monkeypatch):
    from reveal.base import FileAnalyzer
    from reveal.registry import _ANALYZER_REGISTRY

    class WidgetAnalyzer(FileAnalyzer):
        type_name = 'Widget File'

        def get_structure(self, **_):
            return {'widgets': [{'name': 'A', 'line': 1}], 'type': 'its own key', 'meta': {'confidence': 0.2, 'errors': [{'message': 'lost'}]}}

    monkeypatch.setitem(_ANALYZER_REGISTRY, '.wid', WidgetAnalyzer)
    (folder / 'a.wid').write_text('x\n', encoding='utf-8')
    document = outline('a.wid')
    assert document['analyzer'] == {'type': 'explicit', 'language': 'wid'}
    assert document['meta']['confidence'] == 0.2 and document['meta']['errors'] == [{'message': 'lost'}]
    assert document['structure']['type'] == 'its own key' and 'meta' not in document['structure']
