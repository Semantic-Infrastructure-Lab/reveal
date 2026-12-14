"""BACK-2560: Rust crate module-tree import resolution.

Verifies that Rust ``crate::``/``self::``/``super::`` and workspace-crate paths
walk the crate's ``mod`` declaration tree rather than guessing from filesystem
conventions:

- ``#[path = "..."]`` modules (resolving to the declared file, not the parent)
- ``#[cfg]`` alternative ``#[path = "..."]`` modules (emitting edges to all alternatives)
- inline ``mod x { }`` modules (resolving to the declaring file; ``super::`` inside an inline mod)
- repeated ``super::super::`` (in both module-tree and fallback paths)
- module-level ``pub use`` and glob ``pub use`` re-exports (including cross-crate re-exports)
- cycle-safe re-export lookup and pickleability of ``PackageModel`` for worker pools.
"""

import json
import pickle
import textwrap
from pathlib import Path

from conftest import _run_reveal_in
from reveal.analyzers.imports.resolution import ProjectResolver
from reveal.analyzers.imports.rust import RustExtractor
from reveal.analyzers.imports.types import ImportStatement


def _write_files(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content).lstrip(), encoding='utf-8')
    return root


def _resolved_by_importer(root: Path) -> dict[str, set[str]]:
    result = _run_reveal_in(root, 'imports', '.', '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)['files']
    return {
        file: {stmt['resolved'] for stmt in stmts if stmt.get('resolved')}
        for file, stmts in data.items()
    }


def test_path_attr_resolves_to_declared_file_not_parent(tmp_path):
    """#[path = "test_index.rs"] mod tests; maps crate::index::tests::TempIndex -> test_index.rs, not index.rs."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'pub mod index;\npub mod consumer;\n',
        'src/index.rs': '#[cfg(test)]\n#[path = "test_index.rs"]\npub(crate) mod tests;\n',
        'src/test_index.rs': 'pub struct TempIndex;\n',
        'src/consumer.rs': 'use crate::index::tests::TempIndex;\n',
    })
    resolved = _resolved_by_importer(ws)
    assert resolved['src/consumer.rs'] == {'src/test_index.rs'}
    assert 'src/index.rs' not in resolved['src/consumer.rs']


def test_cfg_alternative_path_attrs_resolve_to_both_files(tmp_path):
    """Opposite #[cfg] #[path] declarations for the same mod name emit edges to both alternatives."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'pub mod index;\n',
        'src/index/mod.rs': (
            '#[cfg(feature = "pcre2")]\n'
            '#[path = "enabled.rs"]\n'
            'mod imp;\n'
            '#[cfg(not(feature = "pcre2"))]\n'
            '#[path = "disabled.rs"]\n'
            'mod imp;\n'
            'pub(crate) use self::imp::*;\n'
        ),
        'src/index/enabled.rs': 'pub struct Engine;\n',
        'src/index/disabled.rs': 'pub struct Engine;\n',
    })
    for target in ('src/index/enabled.rs', 'src/index/disabled.rs'):
        result = _run_reveal_in(ws, 'imports', '.', '--importers', target, '--format', 'json')
        assert result.returncode == 0, result.stderr
        importers = {row['file'] for row in json.loads(result.stdout)['importers']}
        assert importers == {'src/index/mod.rs'}, target


def test_inline_module_resolves_to_declaring_file(tmp_path):
    """crate::tests::TempDir into an inline `mod tests { }` in lib.rs resolves to lib.rs."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'pub mod dir;\n#[cfg(test)]\npub mod tests {\n    pub struct TempDir;\n}\n',
        'src/dir.rs': 'use crate::tests::TempDir;\n',
    })
    resolved = _resolved_by_importer(ws)
    assert resolved['src/dir.rs'] == {'src/lib.rs'}


def test_repeated_super_super_resolves_through_module_tree_and_fallback(tmp_path):
    """super::super::steps::Step from a/b/c/extract.rs resolves to a/b/steps.rs."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'pub mod update;\n',
        'src/update/mod.rs': 'pub mod new;\n',
        'src/update/new/mod.rs': 'pub mod steps;\npub mod indexer;\n',
        'src/update/new/steps.rs': 'pub struct IndexingStep;\n',
        'src/update/new/indexer/mod.rs': 'pub mod extract;\n',
        'src/update/new/indexer/extract.rs': 'use super::super::steps::IndexingStep;\n',
    })
    resolved = _resolved_by_importer(ws)
    assert resolved['src/update/new/indexer/extract.rs'] == {'src/update/new/steps.rs'}

    # Fallback without PackageModel also handles repeated super::super::
    extract = ws / 'src/update/new/indexer/extract.rs'
    stmt = ImportStatement(extract, 1, 'super::super::steps::IndexingStep', ['IndexingStep'], True, 'rust_use')
    assert RustExtractor().resolve_import(stmt, extract.parent) == (ws / 'src/update/new/steps.rs').resolve()


def test_module_reexports_and_glob_reexports_and_cross_crate_reexport(tmp_path):
    """pub use federated::proxy, pub use geo::*, and cross-crate pub use dep_b resolve to the real target."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': (
            '[workspace]\nmembers = ["crates/app", "crates/dep_a", "crates/dep_b"]\n'
        ),
        'crates/app/Cargo.toml': (
            '[package]\nname = "app"\nversion = "0.1.0"\nedition = "2021"\n'
            '[dependencies]\ndep_a = { path = "../dep_a" }\n'
        ),
        'crates/app/src/lib.rs': 'pub mod search;\npub mod extract;\npub mod routes;\n',
        'crates/app/src/search/mod.rs': 'mod federated;\npub use federated::{proxy};\n',
        'crates/app/src/search/federated/mod.rs': 'pub mod proxy;\n',
        'crates/app/src/search/federated/proxy.rs': 'pub struct ProxyParams;\n',
        'crates/app/src/extract/mod.rs': 'mod geo;\npub use geo::*;\n',
        'crates/app/src/extract/geo/mod.rs': 'pub mod cellulite;\n',
        'crates/app/src/extract/geo/cellulite.rs': 'pub struct GeoExtractor;\n',
        'crates/app/src/routes.rs': (
            'use crate::search::proxy::ProxyParams;\n'
            'use crate::extract::cellulite::GeoExtractor;\n'
            'use dep_a::dep_b::EventError;\n'
        ),
        'crates/dep_a/Cargo.toml': (
            '[package]\nname = "dep_a"\nversion = "0.1.0"\nedition = "2021"\n'
            '[dependencies]\ndep_b = { path = "../dep_b" }\n'
        ),
        'crates/dep_a/src/lib.rs': 'pub use dep_b;\n',
        'crates/dep_b/Cargo.toml': '[package]\nname = "dep_b"\nversion = "0.1.0"\nedition = "2021"\n',
        'crates/dep_b/src/lib.rs': 'pub struct EventError;\n',
    })
    resolved = _resolved_by_importer(ws)
    assert resolved['crates/app/src/routes.rs'] == {
        'crates/app/src/search/federated/proxy.rs',
        'crates/app/src/extract/geo/cellulite.rs',
        'crates/dep_b/src/lib.rs',
    }


def test_cyclic_reexports_do_not_infinite_loop(tmp_path):
    """Mutual pub use re-exports terminate cleanly without RecursionError."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': 'pub mod a;\npub mod b;\npub mod c;\n',
        'src/a.rs': 'pub use crate::b::*;\n',
        'src/b.rs': 'pub use crate::a::*;\n',
        'src/c.rs': 'use crate::a::missing::Thing;\n',
    })
    resolved = _resolved_by_importer(ws)
    assert resolved['src/c.rs'] == {'src/a.rs'}


def test_package_model_with_module_trees_is_pickleable(tmp_path):
    """PackageModel holding RustPackageTrees round-trips through pickle for pool workers."""
    ws = _write_files(tmp_path / 'ws', {
        'Cargo.toml': '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        'src/lib.rs': '#[path = "alt.rs"]\npub mod m;\n',
        'src/alt.rs': 'pub struct X;\n',
    })
    files = sorted(ws.rglob('*.rs'))
    model = ProjectResolver._build_package_model(files, on_error=lambda _e: None)
    restored = pickle.loads(pickle.dumps(model))
    unit = restored.unit_for((ws / 'src').resolve())
    assert unit is not None
    assert unit.module_index is not None
