"""The documents that answer a list of files or requests on stdin say ``source`` and ``source_type`` ``stdin`` (BACK-3543 point 26);
the validation of a list said ``runtime``."""

import json

import pytest

from conftest import _run_reveal_in

LISTS = {
    'requests': ['--stdin'],
    'check': ['check', '--stdin'],
    'validation': ['--stdin', '--validate-schema', 'hugo'],
    'validation, unknown schema': ['--stdin', '--validate-schema', 'nosuch'],
    'validation, refused option': ['--stdin', '--validate-schema', 'hugo', '--links'],
    'validation, no file': ['--stdin', '--validate-schema', 'hugo'],
}


@pytest.mark.parametrize('name', LISTS)
def test_a_list_document_names_stdin(tmp_path, name):
    (tmp_path / 'a.md').write_text('---\ntitle: x\n---\n# x\n', encoding='utf-8')
    result = _run_reveal_in(tmp_path, *LISTS[name], '--format', 'json', stdin='' if name.endswith('no file') else 'a.md\n')
    document = json.loads(result.stdout)
    assert (document['source'], document['source_type']) == ('stdin', 'stdin')
