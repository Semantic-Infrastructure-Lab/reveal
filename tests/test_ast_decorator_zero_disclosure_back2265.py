"""A zero-result decorator= query says when the scan held languages that never extract decorators (BACK-2265).

Some annotations never reach an analyzer's `decorators` field, so `decorator=` found nothing and printed a plain
`Results: 0`, the same answer a language that has none gets. The zero carries a warning naming those languages.
JavaScript, C++ and Dart left the list when their extraction landed (BACK-1087); GDScript's `@abstract` is still on it.
"""

import pytest

from reveal.adapters.ast.adapter import AstAdapter

FILES = {
    'k.py': '@property\ndef prop(): pass\n',
    'a.js': '@dec\nclass A { @m() foo() {} }\n',
    'a.cpp': '[[nodiscard]] int f() { return 1; }\n',
    'a.dart': 'class A { @override void g() {} }\n',
    'a.go': 'func F() {}\n',
    'a.gd': '@abstract\nfunc f():\n\tpass\n',
}


@pytest.fixture(scope='module')
def root(tmp_path_factory):
    directory = tmp_path_factory.mktemp('back2265')
    for name, text in FILES.items():
        (directory / name).write_text(text, encoding='utf-8')
    return directory


def _result(path, query):
    return AstAdapter(str(path), query).get_structure()


def _decorator_warnings(result):
    return [w for w in result['meta']['warnings'] if w.get('type') == 'decorator_not_extracted']


def test_zero_over_languages_without_extraction_names_them(root):
    result = _result(root, 'decorator=nonexistent')
    assert result['total_results'] == 0
    (warning,) = _decorator_warnings(result)
    assert 'gdscript' in warning['message']
    for language in ('javascript', 'cpp', 'dart', 'python'):
        assert language not in warning['message']
    assert 'go' not in warning['message'].replace('gdscript', '')


def test_the_regex_form_warns_too(root):
    assert _decorator_warnings(_result(root, 'decorator~=^nothing$'))


@pytest.mark.parametrize('name', ['k.py', 'a.js', 'a.cpp', 'a.dart'])
def test_a_scan_with_only_extracting_languages_is_a_genuine_zero(root, name):
    # Control: these extract decorators, so a miss there is a real zero.
    assert _decorator_warnings(_result(root / name, 'decorator=nonexistent')) == []


def test_a_hit_carries_no_warning(root):
    result = _result(root, 'decorator=property')
    assert result['total_results'] == 1
    assert _decorator_warnings(result) == []


def test_other_filters_carry_no_decorator_warning(root):
    assert _decorator_warnings(_result(root, 'name=nonexistent')) == []
