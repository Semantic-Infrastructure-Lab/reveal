"""A front matter validation that cannot run says so in ``error`` and in ``meta.errors``, for one file and for a list
(BACK-3493)."""

import json

import pytest

from conftest import _run_reveal_in

POST = '---\ntitle: x\n---\n# x\n'
NO_CHECK = 'name: Odd\nvalidation_rules:\n  - field: title\n'


@pytest.fixture
def posts(tmp_path):
    (tmp_path / 'a.md').write_text(POST, encoding='utf-8')
    (tmp_path / 'odd.yaml').write_text(NO_CHECK, encoding='utf-8')
    return tmp_path


def _document(posts, *args, stdin=None):
    result = _run_reveal_in(posts, *args, '--format', 'json', stdin=stdin)
    return result.returncode, json.loads(result.stdout)


@pytest.mark.parametrize('schema, said', [('nosuch', "Schema 'nosuch' not found"), ('odd.yaml', "needs both 'field' and 'check'")])
@pytest.mark.parametrize('listed', [False, True], ids=['file', 'list'])
def test_a_schema_that_cannot_run_is_an_invalid_request_in_meta(posts, listed, schema, said):
    args, stdin = (['--stdin'], 'a.md\n') if listed else (['a.md'], None)
    code, document = _document(posts, *args, '--validate-schema', schema, stdin=stdin)
    assert code == 2 and said in document['error']
    assert document['meta']['errors'] == [{'code': 'invalid_request', 'message': document['error']}]


def test_a_list_that_names_no_file_is_an_invalid_request_in_meta(posts):
    code, document = _document(posts, '--stdin', '--validate-schema', 'hugo', stdin='')
    assert (code, document['error']) == (1, 'No files selected for schema validation')
    assert document['meta']['errors'] == [{'code': 'invalid_request', 'message': document['error']}]


@pytest.mark.parametrize('listed', [False, True], ids=['file', 'list'])
def test_a_validation_that_ran_has_no_error(posts, listed):
    """The control."""
    args, stdin = (['--stdin'], 'a.md\n') if listed else (['a.md'], None)
    code, document = _document(posts, *args, '--validate-schema', 'hugo', stdin=stdin)
    assert (code, document['meta']['errors'], 'error' in document) == (0, [], False)
