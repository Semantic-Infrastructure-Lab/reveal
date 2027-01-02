"""BACK-2791: no calls answer puts a string in the envelope's reserved `query` field.

OUTPUT_CONTRACT defines `query` as a dict of applied filters, and 1.0 freezes the envelope (D16).
Calls answers used it for a view discriminator ('callees', 'rank_callers', ...), which `type`
already carries (`calls_callees`, `calls_ranking`, ...). Each view must still name itself
through `type`, and its text rendering must not change.
"""

import pytest

from reveal import api

SOURCE = {
    'pkg/__init__.py': '',
    'pkg/core.py': 'def helper():\n    return 1\n\n\ndef unused():\n    return 2\n',
    'pkg/app.py': 'from .core import helper\n\n\ndef main():\n    return helper()\n',
}

VIEWS = [
    ('callers', {'callers': 'helper'}, 'calls_callers'),
    ('callees', {'callees': 'main'}, 'calls_callees'),
    ('callee walk', {'callees': 'main', 'depth': 2}, 'calls_callees'),
    ('ranking', {'sort': '-callers'}, 'calls_ranking'),
]


@pytest.fixture
def project(tmp_path):
    for rel, text in SOURCE.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('label,controls,result_type', VIEWS, ids=[v[0] for v in VIEWS])
def test_calls_views_keep_query_a_dict_and_name_themselves_by_type(project, label, controls, result_type):
    answer = api.query('calls', str(project), **controls)
    assert answer['type'] == result_type
    assert not isinstance(answer.get('query'), str), f"{label}: query is {answer.get('query')!r}"
