"""BACK-1614: json --sort over values that don't compare says so, instead of returning source order as if sorted.
Numbers and text are sorted one after the other since BACK-3445, with a code of its own (sort_mixed, BACK-3517);
values with no order stay in source order."""

import json


from conftest import _run_reveal_in
from reveal.adapters.json.adapter import JsonAdapter


def test_incomparable_sort_is_disclosed(tmp_path):
    data = tmp_path / 'mixed.json'
    data.write_text(json.dumps([{'a': 1}, {'a': 'x'}, {'a': 3}]), encoding='utf-8')
    result = JsonAdapter(str(data), 'sort=a').get_structure()
    assert [v['a'] for v in result['value']] == [1, 3, 'x']  # numbers, then text (BACK-3445)
    warning, = result['meta']['warnings']  # meta.warnings since BACK-2297
    assert warning['type'] == 'sort_mixed' and "'a' holds numbers and text" in warning['message']
    # The output seam prints it after the render, like an unknown sort field (BACK-2297).
    run = _run_reveal_in(tmp_path, 'json://mixed.json', '--sort', 'a')
    assert "⚠ 'a' holds numbers and text" in run.stdout


def test_a_sort_over_objects_keeps_source_order_and_says_so(tmp_path):
    data = tmp_path / 'objects.json'
    data.write_text(json.dumps([{'a': {'x': 1}}, {'a': None}, {'a': {'b': 1}}]), encoding='utf-8')
    result = JsonAdapter(str(data), 'sort=a').get_structure()
    assert [v['a'] for v in result['value']] == [{'x': 1}, None, {'b': 1}]
    warning, = result['meta']['warnings']
    assert warning['type'] == 'sort_failed' and "Not sorted by 'a'" in warning['message']


def test_comparable_sort_has_no_warning(tmp_path):
    data = tmp_path / 'nums.json'
    data.write_text(json.dumps([{'a': 3}, {'a': 1}]), encoding='utf-8')
    result = JsonAdapter(str(data), 'sort=a').get_structure()
    assert [v['a'] for v in result['value']] == [1, 3]
    assert 'warnings' not in result and result['meta'] == {'warnings': [], 'errors': []}
