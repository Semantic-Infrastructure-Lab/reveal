"""BACK-3109: `use { a::X, b::Y };` names a path per item; the whole statement used to read as nothing."""
import sys
from pathlib import Path

import pytest

from reveal import api
from reveal.analyzers.imports.rust import RustExtractor

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

CASES = [
    ('use {a::X, b};', ['a::X', 'b']),
    ('use ::{a::X, b::{C, D as E}};', ['a::X', 'b::C', 'b::D']),
    ('use {c::{self, D}, crate::e::F as G, h::*};', ['c', 'c::D', 'crate::e::F', 'h::*']),
    ('use {{a::X}, {b::{{Y}}}};', ['a::X', 'b::Y']),
    ('use a::{b::*, self as z, {c}};', ['a', 'a::b::*', 'a::c']),
    ('pub use {super::m::N};', ['super::m::N']),
    ('use std::io::{self, Read};', ['std::io', 'std::io::Read']),
]


@pytest.mark.parametrize('source, paths', CASES)
def test_reveal_reads_every_path(tmp_path, source, paths):
    path = tmp_path / 'a.rs'
    path.write_text(source + '\n', encoding='utf-8')
    assert sorted(s.module_name for s in RustExtractor().extract_imports(path)) == sorted(paths)


@pytest.mark.parametrize('source, paths', CASES)
def test_the_oracle_reads_them_too(source, paths):
    import recall_oracles
    _declarations, uses = recall_oracles.rust_file_items(source)
    found = [p.removeprefix('::') for _module, body, _top in uses for p in recall_oracles.rust_use_paths(body)]
    assert sorted(found) == sorted(paths)


def test_grouped_self_binds_the_module_name(tmp_path):
    path = tmp_path / 'a.rs'
    path.write_text('use std::{io::{self, Read}, fmt};\nfn f() -> io::Result<()> { Ok(()) }\n', encoding='utf-8')
    unused = api.query('imports', str(path), unused=True)['unused']
    assert [row['name'] if 'name' in row else row['module'] for row in unused] == ['std::fmt']


def test_a_grouped_use_is_an_edge(tmp_path):
    for name, text in {
        'Cargo.toml': '[package]\nname = "app"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'mod a;\nmod b;\nmod c;\n',
        'src/a.rs': 'use {\n    crate::b::B,\n    super::c::{self, C},\n};\n',
        'src/b.rs': 'pub struct B;\n', 'src/c.rs': 'pub struct C;\n',
    }.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding='utf-8')
    rows = {r['file']: r['fan_in'] for r in api.query('imports', str(tmp_path), sort='-fan-in')['entries']}
    assert (rows['src/b.rs'], rows['src/c.rs']) == (1, 1)
