"""BACK-1408 residuals: a qualified path names no local, and `container[index] = v` reads the index.

C++ `std::max` / `FileAccess::READ` and Rust `std::cmp::Ordering::Less` / `Vec::new` listed their
segments as INPUTS; Go, Java, PHP and Kotlin recorded the index `k` of `cache[k] = v` as written and
hid the container.
"""
import pytest

from reveal.adapters.ast.nav_boundary import collect_boundary
from reveal.core import treesitter_parse as ts
from reveal.core.treesitter_compat import tree_root, ts_parse


def _inputs(language, src):
    data = src.encode('utf-8')
    root = tree_root(ts_parse(ts.get_parser(language), src))

    def get_text(node):
        return data[node.start_byte:node.end_byte].decode('utf-8')

    result = collect_boundary(root, 1, root.end_point.row + 1, get_text, language=language)
    return {d['var']: d for d in result['inputs']}


@pytest.mark.parametrize('language, src, absent', [
    ('cpp', 'int g(int p) { int a = std::max(p, FileAccess::READ); return a + ns::LIMIT; }',
     {'std', 'max', 'READ', 'LIMIT', 'FileAccess', 'ns'}),
    ('rust', 'fn g(p: i32) -> bool { let o = std::cmp::Ordering::Less; let v = Vec::new(); p == 1 && v.is_empty() }',
     {'std', 'cmp', 'Ordering', 'Less', 'Vec', 'new'}),
])
def test_qualified_path_segments_are_not_inputs(language, src, absent):
    inputs = _inputs(language, src)
    assert not absent & set(inputs)
    assert 'p' in inputs  # negative control: a real free read is still listed


@pytest.mark.parametrize('language, src, container, index', [
    ('go', 'package x\nfunc g(k string, v int) { cache[k] = v }\n', 'cache', 'k'),
    ('kotlin', 'fun g(k: String, v: Int) { cache[k] = v }\n', 'cache', 'k'),
    ('php', '<?php\nfunction g($k, $v) { $cache[$k] = $v; }\n', '$cache', '$k'),
    ('java', 'class F { void g(int[] a, int k, int v) { cache[k] = v; } }\n', 'cache', 'k'),
    ('rust', 'fn g(k: usize, v: i32) { cache[k] = v; }\n', 'cache', 'k'),
    ('cpp', 'void g(int k, int v) { cache[k] = v; }\n', 'cache', 'k'),
])
def test_subscript_target_container_written_index_only_read(language, src, container, index):
    inputs = _inputs(language, src)
    assert inputs[container]['first_write_line'] is not None, 'the mutated container was hidden'
    assert inputs[index]['first_write_line'] is None
