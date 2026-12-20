"""A bare `use m::Item;` naming a `mod m;` declared in the same module is an edge to m's file (BACK-1235)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli
CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\n'


def _resolved(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    out = subprocess.run([sys.executable, '-m', 'reveal', 'imports', '.', '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=root, timeout=120)
    return {(f, i['module']): i['resolved'] for f, v in json.loads(out.stdout)['files'].items() for i in v}


def test_bare_use_of_a_declared_child_module_resolves_to_its_file(tmp_path):
    edges = _resolved(tmp_path, {
        'Cargo.toml': CARGO,
        'src/main.rs': 'mod helpers;\nfn main() {}\n',
        'src/helpers/mod.rs': 'mod clonable_mmap;\nuse clonable_mmap::ClonableMmap;\n',
        'src/helpers/clonable_mmap.rs': 'pub struct ClonableMmap;\n',
    })
    assert edges[('src/helpers/mod.rs', 'clonable_mmap::ClonableMmap')] == 'src/helpers/clonable_mmap.rs'


def test_the_crate_spelling_and_the_controls_are_unchanged(tmp_path):
    edges = _resolved(tmp_path, {
        'Cargo.toml': CARGO,
        'src/main.rs': 'mod helpers;\nfn main() {}\n',
        'src/helpers/mod.rs': ('mod clonable_mmap;\nuse crate::helpers::clonable_mmap::ClonableMmap;\n'
                               'use not_declared::Thing;\nuse std::collections::HashMap;\n'),
        'src/helpers/clonable_mmap.rs': 'pub struct ClonableMmap;\n',
    })
    assert edges[('src/helpers/mod.rs', 'crate::helpers::clonable_mmap::ClonableMmap')] == 'src/helpers/clonable_mmap.rs'
    assert edges[('src/helpers/mod.rs', 'not_declared::Thing')] is None
    assert edges[('src/helpers/mod.rs', 'std::collections::HashMap')] is None


def test_a_raw_identifier_module_resolves_through_its_bare_use(tmp_path):
    """`mod r#match; use r#match::Match;` (Meilisearch's milli) names module `match`."""
    edges = _resolved(tmp_path, {
        'Cargo.toml': CARGO,
        'src/main.rs': 'mod holder;\nfn main() {}\n',
        'src/holder/mod.rs': 'mod r#match;\nuse r#match::Match;\n',
        'src/holder/match.rs': 'pub struct Match;\n',
    })
    assert edges[('src/holder/mod.rs', 'r#match::Match')] == 'src/holder/match.rs'
