"""Rust import (use statement) extraction using tree-sitter.

Previous implementation: 215 lines with tree-sitter + 2 regex patterns
Current implementation: 185 lines using pure tree-sitter AST extraction

Benefits:
- Eliminates all regex patterns (pub use prefix, scoped use parsing)
- Uses tree-sitter node types (scoped_identifier, use_as_clause, use_wildcard, scoped_use_list)
- More robust handling of complex Rust use syntax
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterator, List, Set, Optional, Tuple
from ...core import node_children as _children, node_prev_sibling as _prev_sibling
from ...core.node_taxonomy import edge_scope

logger = logging.getLogger(__name__)

from .packages import EMPTY_PACKAGES, PackageModel, PackageUnit
from .rust_modules import RustPackageTrees, build_crate_tree, resolve_in_module_trees
from .types import ImportStatement
from ...utils.request_cache import register_request_cache
from .base import ImportsDiskCache, LanguageExtractor, nearest_marker_dir, register_extractor

import tomllib

# Rust's own "stdlib" — always external, no Cargo.toml needed. `core`/`alloc`
# are the no_std subsets of `std`; all three are equally never a dependency
# or an in-tree crate.
_RUST_STD_CRATES = frozenset({'std', 'core', 'alloc'})

# Cross-invocation disk cache (BACK-626, extending BACK-625 to Rust): same
# independent-reparse gap as PythonExtractor had -- extract_imports() does not
# share TreeSitterAnalyzer.get_structure()'s structure cache (BACK-535).
_IMPORTS_CACHE = ImportsDiskCache("rust_imports")

# Traits imported only so their methods resolve (`use std::io::Read;` then
# `f.read_to_string(..)`, `use std::fmt::Write;` then `writeln!(s, ..)`): the
# trait's name never appears again, so a name-based check reads them as unused
# (BACK-1396). Without type information these are not judged (skip_unused).
# Names ending in `Ext` are extension traits by convention and are included.
# Outside std any capitalized name may be a trait, so none is judged (BACK-3108): rustc knows, we do not.
_METHOD_SYNTAX_TRAITS = frozenset({
    'Read', 'Write', 'BufRead', 'Seek', 'FromStr', 'Hash', 'Hasher', 'BuildHasher',
    'Borrow', 'BorrowMut', 'Any', 'Error', 'Future', 'Iterator', 'DoubleEndedIterator',
    'ExactSizeIterator', 'Extend', 'FromIterator', 'IntoIterator', 'Sum', 'Product',
    'IsTerminal', 'ToSocketAddrs', 'ToOwned', 'TryFrom', 'TryInto', 'Deref', 'DerefMut', 'AsFd', 'AsHandle',
    'AsRawFd', 'FromRawFd', 'IntoRawFd',
    'ParallelIterator', 'IndexedParallelIterator', 'IntoParallelIterator',
    'IntoParallelRefIterator', 'IntoParallelRefMutIterator', 'ParallelBridge',
    'ParallelExtend', 'ParallelSlice', 'ParallelSliceMut',
    'Itertools', 'Context', 'Rng', 'RngCore', 'SeedableRng', 'Digest', 'Instrument',
})


# BACK-2079: a closure is not a qualified scope on its own. Inside a fn the fn makes the
# `use` local; a closure outside every fn (a `static`/`const` initializer) leaves the scope
# unknown rather than module.
_UNQUALIFIED_SCOPE_KINDS = frozenset({'closure_expression'})


def _is_method_syntax_trait(name: str) -> bool:
    return name in _METHOD_SYNTAX_TRAITS or (len(name) > 3 and name.endswith('Ext'))


def _is_field(parent, field: str, node) -> bool:
    """True when `node` is `parent`'s child in the named grammar field."""
    child = parent.child_by_field_name(field)
    return (child is not None
            and child.start_byte == node.start_byte
            and child.end_byte == node.end_byte)


# A `name` child of these is a definition; every other child (an `impl`'s
# trait/type, a function's return type) is a use.
_NAMED_DEFINITION_KINDS = frozenset({
    'function_item', 'function_signature_item', 'struct_item', 'enum_item',
    'trait_item', 'type_item', 'union_item', 'mod_item',
})
# A `pattern` child of these binds a new name; the `type` child is a use.
_BINDING_KINDS = frozenset({'parameter', 'let_declaration'})


def _line_text(analyzer, line_number: int) -> str:
    """Full source line for a 1-indexed line number, or "" if out of range.

    BACK-432: I005/I001's noqa detection read ImportStatement.source_line,
    which every non-Python extractor left at its default "" — silently
    blind to duplicate-import detection and source-line-based suppression
    comments for Go/Rust/JS despite advertising support for them.
    """
    idx = line_number - 1
    if 0 <= idx < len(analyzer.lines):
        line: str = analyzer.lines[idx]
        return line.rstrip()
    return ""


_CRATE_ROOT_FILES = ('lib.rs', 'main.rs')


def _module_dir(module_file: Path) -> Path:
    """The directory that holds a module file's child modules: `a/mod.rs`, `src/lib.rs` and
    `src/main.rs` own their own directory, `a/b.rs` owns `a/b/`."""
    if module_file.name == 'mod.rs' or module_file.name in _CRATE_ROOT_FILES:
        return module_file.parent
    return module_file.with_suffix('')


def _in_module_dir(candidate: Path, owner: Path) -> bool:
    """True when `candidate` is a module below `owner` in the module tree. A `lib.rs` or
    `main.rs` is a crate root beside it, never a child."""
    if candidate == owner or candidate.name in _CRATE_ROOT_FILES:
        return False
    return candidate.is_relative_to(_module_dir(owner))


@register_extractor
class RustExtractor(LanguageExtractor):
    """Rust import extractor using pure tree-sitter parsing.

    Supports:
    - Simple use: use std::collections::HashMap
    - Nested use: use std::{fs, io}
    - Glob use: use std::collections::*
    - Aliased use: use std::io::Result as IoResult
    - Self/super/crate use: use self::module, use super::module
    - External crates: use serde::Serialize
    """

    extensions = {'.rs'}
    language_name = 'Rust'
    package_manifests = ('Cargo.toml',)

    def extract_imports(self, file_path: Path) -> List[ImportStatement]:
        """Extract all use declarations from Rust file using tree-sitter.

        Cached cross-invocation on disk (BACK-626), same pattern as
        PythonExtractor (BACK-625).

        Args:
            file_path: Path to .rs file

        Returns:
            List of ImportStatement objects
        """
        return _IMPORTS_CACHE.get_or_compute(
            file_path, lambda: self._extract_imports_uncached(file_path),
            owner=self,
        )

    def _extract_imports_uncached(self, file_path: Path) -> List[ImportStatement]:
        analyzer = self._get_tree_analyzer(file_path)
        if not analyzer:
            return []

        imports = []

        # Find all use_declaration nodes. A `use` is a declaration (dynamic False); its scope
        # is positional (edge_scope), not a load-order claim: a Rust `use` never runs.
        use_nodes = analyzer._find_nodes_by_type('use_declaration')
        for node in use_nodes:
            scope = edge_scope(node, unclassified_kinds=_UNQUALIFIED_SCOPE_KINDS)
            for statement in self._parse_use_declaration(node, file_path, analyzer):
                statement.scope = scope
                statement.dynamic = False
                imports.append(statement)

        return imports

    def extract_symbols(self, file_path: Path) -> Set[str]:
        """Extract symbols used in Rust file.

        Args:
            file_path: Path to source file

        Returns:
            Set of symbol names referenced in the file

        Used for detecting unused imports by comparing imported names
        with actually-used symbols.
        """
        analyzer = self._get_tree_analyzer(file_path)
        if not analyzer:
            return set()

        symbols = set()

        # Find identifier and type_identifier nodes
        # Note: Rust tree-sitter uses 'type_identifier' for type names (Result, HashMap, etc.)
        # and 'identifier' for variable/function names
        identifier_nodes = analyzer._find_nodes_by_type('identifier')
        type_identifier_nodes = analyzer._find_nodes_by_type('type_identifier')

        for node in identifier_nodes + type_identifier_nodes:
            name = analyzer._get_node_text(node)

            # Filter out definition contexts
            if self._is_usage_context(node):
                symbols.add(name)

            # Handle field expressions (foo.bar -> track 'foo')
            if (
                node.parent
                and node.parent.type == 'field_expression'
            ):
                root = self._get_root_identifier(node.parent, analyzer)
                if root:
                    symbols.add(root)

        return symbols

    def _parse_use_declaration(self, node, file_path: Path, analyzer) -> List[ImportStatement]:
        """Parse a Rust use_declaration node using tree-sitter AST.

        Tree-sitter provides structured nodes:
            use std::collections::HashMap;        # scoped_identifier
            use std::{fs, io};                    # scoped_use_list
            use std::io::Result as IoResult;     # use_as_clause
            use std::collections::*;              # use_wildcard
            use serde;  pub use reqwest;          # identifier: a crate (or item) named bare (BACK-2562)
        """
        line_number = node.start_point.row + 1

        # `pub use foo::Bar;` re-exports Bar as part of this module's public
        # API for OTHER files to consume — it's never "locally unused" by
        # design, unlike a private `use` that should be consumed in this
        # same file or else is genuinely dead. Without this, every re-export
        # barrel file (a common Rust pattern: `mod foo; pub use foo::{...};`)
        # falsely reported every re-exported name as unused (BACK-431
        # feature-breadth pass, found via real Meilisearch source,
        # search/mod.rs re-exporting its `federated` submodule's public API —
        # 15 false positives in one file).
        is_reexport = any(
            child.type == 'visibility_modifier' for child in _children(node)
        )

        # Find the main use clause (skip 'pub', 'use' keywords, ';')
        for child in _children(node):
            if child.type == 'scoped_identifier':
                # Simple use: use std::collections::HashMap
                use_path = analyzer._get_node_text(child)
                return [self._create_import(
                    file_path, line_number, use_path, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                )]

            elif child.type == 'scoped_use_list':
                # Nested use: use std::{fs, io}
                return self._parse_scoped_use_list(child, file_path, line_number, analyzer, is_reexport)

            elif child.type == 'use_list':
                # A group with no common path: use { std::fmt, serde::de };  (BACK-3109)
                return self._parse_use_list_items(child, '', file_path, line_number, analyzer, is_reexport)

            elif child.type == 'use_as_clause':
                # Aliased use: use std::io::Result as IoResult
                return self._parse_use_as_clause(child, file_path, line_number, analyzer, is_reexport)

            elif child.type == 'identifier':
                # One segment: use serde;  pub use reqwest_eventsource;
                use_path = analyzer._get_node_text(child)
                return [self._create_import(
                    file_path, line_number, use_path, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                )]

            elif child.type == 'use_wildcard':
                # Glob use: use std::collections::*
                use_path = analyzer._get_node_text(child)
                return [self._create_import(
                    file_path, line_number, use_path, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                )]

        return []

    def _parse_scoped_use_list(
        self, node, file_path: Path, line_number: int, analyzer, is_reexport: bool = False
    ) -> List[ImportStatement]:
        """Parse scoped_use_list node: std::{fs, io}

        BACK-XXX: `use crate::{a, b, c};` / `use super::{a, b};` / `use self::{a, b};`
        — a grouped-import directly off the `crate`/`super`/`self` path root with no
        intermediate segment — has tree-sitter-rust represent that root as a bare
        keyword node whose `.kind()` is literally `'crate'`/`'super'`/`'self'` (not
        `'identifier'` or `'scoped_identifier'`, which only cover `std::{..}`-style
        named-crate/module roots). The base-path scan below only matched
        identifier/scoped_identifier, so it silently found no `base_path`, returned
        an empty list, and the ENTIRE `use` statement's imports vanished with no
        error — confirmed on real code (Meilisearch `samples/rust`:
        `scheduler/enterprise_edition/network.rs:30`'s
        `use crate::{processing, Error, IndexScheduler, Result};` produced zero
        extracted imports, so `processing.rs` never counted this file as a dependent).
        """
        imports: List[ImportStatement] = []

        # Extract base path (before ::)
        base_path = None
        use_list_node = None

        for child in _children(node):
            if child.type in (
                'identifier', 'scoped_identifier', 'crate', 'super', 'self'
            ):
                base_path = analyzer._get_node_text(child)
            elif child.type == 'use_list':
                use_list_node = child

        if not use_list_node:
            return imports

        return self._parse_use_list_items(
            use_list_node, base_path or '', file_path, line_number, analyzer, is_reexport
        )

    def _parse_use_list_items(
        self, use_list_node, base_path: str, file_path: Path, line_number: int, analyzer,
        is_reexport: bool = False
    ) -> List[ImportStatement]:
        """Parse the items of a `use_list` node given the dotted `base_path` accumulated
        so far, recursing into any nested group.

        BACK-669 (ripgrep second-corpus loop, github.com/BurntSushi/ripgrep): a
        `use_list` item can itself be a nested `scoped_use_list` —
        `base::{sub::{x, y}, other::z}` — which is exactly the idiomatic Rust
        `pub use crate::{error::{Error, ErrorKind}, matcher::{...}};` re-export shape
        (near-ubiquitous in ripgrep's crate `lib.rs` files — every one of the 16
        importer files behind BACK-669's 44 missed edges used this shape). This loop
        previously only matched `identifier`/`use_as_clause`/`scoped_identifier` item
        kinds; a nested `scoped_use_list` item fell through unmatched and its entire
        subtree's imports vanished silently — the same "whole item disappears, no
        error" failure shape BACK-558 already fixed for the `crate`/`super`/`self`-as-
        list-root case, one grouping level deeper. Recursing (rather than
        special-casing exactly one extra level) closes it for arbitrarily deep
        nesting, not just two.

        ``base_path`` is empty for a group with no common path (``use {a::X, b};``, ``use ::{a};``).
        ``self`` names the base itself (``io::{self, Read}`` binds ``io``), and a glob or a bare
        ``{..}`` can be an item too (BACK-3109).
        """
        prefix = base_path and f'{base_path}::'
        imports: List[ImportStatement] = []

        for item in _children(use_list_node):
            if item.type == 'identifier':
                # Simple item: fs
                item_name = analyzer._get_node_text(item)
                full_path = f"{prefix}{item_name}"
                imports.append(self._create_import(
                    file_path, line_number, full_path, imported_name=item_name, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                ))
            elif item.type == 'use_as_clause':
                # Aliased item: io as MyIo
                imports.extend(self._parse_nested_use_as(
                    item, file_path, line_number, analyzer, base_path, is_reexport
                ))
            elif item.type == 'scoped_identifier':
                # Nested path: collections::HashMap
                item_path = analyzer._get_node_text(item)
                full_path = f"{prefix}{item_path}"
                imported_name = item_path.split('::')[-1]
                imports.append(self._create_import(
                    file_path, line_number, full_path, imported_name=imported_name, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                ))
            elif item.type == 'scoped_use_list':
                # Nested group: sub::{x, y} - recurse with the combined base path.
                nested_base = ''
                nested_list = None
                for nc in _children(item):
                    if nc.type in (
                        'identifier', 'scoped_identifier', 'crate', 'super', 'self'
                    ):
                        nested_base = analyzer._get_node_text(nc)
                    elif nc.type == 'use_list':
                        nested_list = nc
                if nested_list:
                    imports.extend(self._parse_use_list_items(
                        nested_list, f"{prefix}{nested_base}" if nested_base else base_path, file_path, line_number, analyzer,
                        is_reexport,
                    ))
            elif item.type == 'use_list':
                imports.extend(self._parse_use_list_items(
                    item, base_path, file_path, line_number, analyzer, is_reexport))
            elif item.type in ('self', 'use_wildcard'):
                full_path = base_path if item.type == 'self' else f"{prefix}{analyzer._get_node_text(item)}"
                imports.append(self._create_import(
                    file_path, line_number, full_path, skip_unused=is_reexport,
                    source_line=_line_text(analyzer, line_number),
                ))

        return imports

    def _parse_use_as_clause(
        self, node, file_path: Path, line_number: int, analyzer, is_reexport: bool = False
    ) -> List[ImportStatement]:
        """Parse use_as_clause node: std::io::Result as IoResult"""
        use_path = None
        alias = None

        for child in _children(node):
            if child.type == 'scoped_identifier':
                use_path = analyzer._get_node_text(child)
            elif child.type == 'identifier':
                if analyzer._get_node_text(_prev_sibling(child) or child) == 'as':
                    alias = analyzer._get_node_text(child)
                elif use_path is None:  # `use serde as s;`: the bare crate before `as` (BACK-2562)
                    use_path = analyzer._get_node_text(child)

        if not use_path:
            return []

        return [self._create_import(
            file_path, line_number, use_path, alias, skip_unused=is_reexport,
            source_line=_line_text(analyzer, line_number),
        )]

    def _parse_nested_use_as(
        self, node, file_path: Path, line_number: int, analyzer, base_path: str, is_reexport: bool = False
    ) -> List[ImportStatement]:
        """Parse use_as_clause within a scoped use list."""
        item_path = None
        alias = None

        # The item is the clause's first child: a bare `identifier` (`io as MyIo`) or a
        # `scoped_identifier` (`d::Thing as T`, BACK-1710); the alias is the identifier
        # after `as`.
        for child in _children(node):
            kind = child.type
            if kind in ('identifier', 'scoped_identifier', 'self') and item_path is None:
                item_path = analyzer._get_node_text(child)
            elif kind == 'identifier':
                alias = analyzer._get_node_text(child)

        if not item_path:
            return []

        full_path = f"{base_path}::{item_path}" if base_path else item_path
        if item_path == 'self':  # `io::{self as stdio}` renames the base
            full_path = base_path
            item_path = base_path
        return [self._create_import(
            file_path, line_number, full_path, alias, item_path.split('::')[-1], skip_unused=is_reexport,
            source_line=_line_text(analyzer, line_number),
        )]

    @staticmethod
    def _create_import(
        file_path: Path,
        line_number: int,
        use_path: str,
        alias: Optional[str] = None,
        imported_name: Optional[str] = None,
        skip_unused: bool = False,
        source_line: str = "",
    ) -> ImportStatement:
        """Create ImportStatement for a Rust use declaration.

        Args:
            file_path: Path to source file
            line_number: Line number of use statement
            use_path: Full use path (e.g., "std::collections::HashMap")
            alias: Optional alias from 'as' clause
            imported_name: For nested imports, the specific item imported
            skip_unused: True for `pub use` re-exports, never locally "unused"

        Returns:
            ImportStatement object
        """
        # Determine if relative (self::, super::, crate::)
        is_relative = use_path.startswith(('self::', 'super::', 'crate::'))

        # Determine import type
        if use_path.endswith('::*'):
            import_type = 'glob_use'
            module_name = use_path  # Keep ::* in module_name
            imported_names = ['*']
        else:
            module_name = use_path
            item = imported_name or use_path.split('::')[-1]
            import_type = 'aliased_use' if alias else 'rust_use'
            # `X as Y` binds Y, which is what the code uses (BACK-1396).
            imported_names = [f"{item} as {alias}" if alias else item]
            # `as _` binds nothing (trait methods only), and a method-syntax
            # trait's name never recurs -- neither can be judged by name.
            if alias == '_' or _is_method_syntax_trait(item) or (
                    item[:1].isupper() and use_path.split('::')[0] not in _RUST_STD_CRATES):
                skip_unused = True

        return ImportStatement(
            file_path=file_path,
            line_number=line_number,
            module_name=module_name,
            imported_names=imported_names,
            is_relative=is_relative,
            import_type=import_type,
            alias=alias,
            skip_unused=skip_unused,
            source_line=source_line,
        )

    def _is_usage_context(self, node) -> bool:
        """Check if identifier is in a usage context (not definition).

        Filters out:
        - Function/struct/enum/trait declarations
        - Parameter names
        - Field names in struct definitions
        - Variable bindings (let statements)
        - Use statement names
        """
        if not node.parent:
            return True

        # Walk up to check if inside use declaration
        current = node
        while current:
            if current.type == 'use_declaration':
                return False
            current = current.parent

        parent = node.parent
        parent_type: str = parent.type

        # Decided by grammar field, not parent kind: `fn f(x: Duration)` and
        # `impl Display for D` put the *type* directly under parameter/impl_item,
        # and a kind-based skip dropped it with the binding (BACK-1396; the same
        # class BACK-420 fixed for field_declaration, whose field name is a
        # separate field_identifier that extract_symbols never walks).
        if parent_type in _NAMED_DEFINITION_KINDS:
            return not _is_field(parent, 'name', node)
        if parent_type in _BINDING_KINDS:
            return not _is_field(parent, 'pattern', node)
        return parent_type != 'parameters'

    def _get_root_identifier(self, field_expr_node, analyzer):
        """Extract root identifier from field expression chain.

        Examples:
            io::Result -> 'io'
            std::collections::HashMap -> 'std'
        """
        # Walk up field expression chain to find root
        current = field_expr_node
        while current and current.type == 'field_expression':
            if _children(current):
                current = current.child(0)  # Get value (left side)
            else:
                break

        # Should now be an identifier
        if current and current.type == 'identifier':
            return analyzer._get_node_text(current)

        return None

    def package_units(self, manifests: List[Path], files: List[Path],
                      on_error: Callable[[OSError], None], *, root: Optional[Path] = None) -> List[PackageUnit]:
        """Each Cargo package: its library crate, its targets' root directories, its crate
        module trees (BACK-2560), and its path dependencies, workspace-inherited ones
        included (BACK-2549)."""
        return _cargo_units(manifests, files, on_error, extractor=self)

    def resolve_import_targets(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
        packages: Optional[PackageModel] = None,
    ) -> List[Path]:
        model = packages or EMPTY_PACKAGES
        directory = base_path.resolve()
        if model.owns(directory):
            return self._resolve_targets_in_package(stmt, base_path, directory, model)
        primary = self.resolve_import(stmt, base_path, search_paths=search_paths, packages=packages)
        return [primary] if primary is not None else []

    def resolve_import(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
        packages: Optional[PackageModel] = None,
    ) -> Optional[Path]:
        """Resolve Rust use statement to file path.

        Args:
            stmt: Import statement to resolve
            base_path: Directory of the file containing the import
            packages: The scan's package model (BACK-2559). Where it read the file's Cargo.toml,
                the manifest decides: ``crate::`` starts at the root of the target the file belongs
                to (a ``[[bin]]`` at ``crates/core/main.rs``, a ``tests/`` integration test), and a
                bare crate name that is the package's own library or one of its path dependencies
                resolves into that crate, its root file counting (BACK-2549). Elsewhere (no model,
                or a file outside every manifest it read) the ``src/`` convention below applies.

        Returns:
            Absolute path to the module file, or None if not resolvable

        Rust module resolution:
        - crate:: = project root (Cargo.toml location)
        - super:: = parent module
        - self:: = current module
        - External crates: std, external dependencies (skip for cycles)
        - Module file: either name.rs or name/mod.rs
        """
        model = packages or EMPTY_PACKAGES
        directory = base_path.resolve()
        if model.owns(directory):
            targets = self._resolve_targets_in_package(stmt, base_path, directory, model)
            return targets[0] if targets else None
        use_path = stmt.module_name

        # Skip external crates (don't start with crate/super/self)
        if not use_path.startswith(('crate::', 'super::', 'self::')):
            # External crate (std, serde, etc.) - skip
            return None

        # Find crate root (Cargo.toml location)
        crate_root = self._find_cargo_root(base_path)
        if not crate_root:
            return None

        # Determine src directory (usually src/, but could be custom)
        src_dir = crate_root / 'src'
        if not src_dir.exists():
            return None

        # Resolve based on prefix
        if use_path.startswith('crate::'):
            # Absolute from crate root
            return self._resolve_from_root(use_path[7:], src_dir)  # Remove 'crate::'
        elif use_path.startswith('super::'):
            # Relative to parent module.
            return self._resolve_super(use_path[7:], base_path)  # Remove 'super::'
        elif use_path.startswith('self::'):
            # Relative to current module
            return self._resolve_from_dir(use_path[6:], base_path)  # Remove 'self::'

        return None

    def _resolve_targets_in_package(self, stmt: ImportStatement, base_path: Path, directory: Path,
                                    model: PackageModel) -> List[Path]:
        """Resolution where the package model read the file's manifest.

        When the importing file belongs to a Cargo target's module tree (BACK-2560),
        walks that tree exclusively (supporting ``#[path]``, ``#[cfg]`` alternatives,
        inline ``mod x { }``, repeated ``super::super::``, and module-level re-exports).
        Falls back to the filesystem convention only for files outside every crate tree.
        """
        unit = model.unit_for(directory)
        if unit is not None:
            file_path = (
                stmt.file_path.resolve()
                if stmt.file_path.is_absolute()
                else (directory / Path(stmt.file_path).name).resolve()
            )
            tree_targets = resolve_in_module_trees(
                unit, file_path, stmt.line_number, stmt.module_name, model,
            )
            if tree_targets is not None:
                return tree_targets
        primary = self._resolve_in_package(stmt, base_path, directory, model)
        return [primary] if primary is not None else []

    def _resolve_in_package(self, stmt: ImportStatement, base_path: Path, directory: Path,
                            model: PackageModel) -> Optional[Path]:
        """Resolution where the package model read the file's manifest (see :meth:`resolve_import`)."""
        head, _, rest = stmt.module_name.lstrip(':').partition('::')
        if head in ('crate', 'super', 'self'):
            root = model.target_root_for(directory / Path(stmt.file_path).name)
            if root is None:
                return None
            if head == 'crate':
                return self._resolve_from_root(rest, root)
            if head == 'super':
                return self._resolve_super(rest, base_path)
            return self._resolve_from_dir(rest, base_path)
        unit = model.named_unit(directory, head)
        if unit is None or unit.library_root is None:
            return None
        # A crate root's child modules sit beside it; an item at the root resolves to the root file.
        parts = [part for part in rest.split('::') if part]
        return self._deepest_module_match(parts, unit.library_root.parent) or unit.library_root

    def unplaced_module_paths(self, stmt: ImportStatement) -> Tuple[Tuple[str, ...], ...]:
        """Where an unplaced ``use`` path's item sits (BACK-2573). The path spells the item into the
        module (``use write::write_to_db``), so the item is either a module itself (``use a::b`` then
        ``b::f()``: a/b.rs) or a member of the module before it (write.rs)."""
        parts = tuple(part for part in (stmt.module_name or '').split('::') if part and part != '*')
        return (parts, parts[:-1]) if len(parts) > 1 else (parts,) if parts else ()

    def is_structural_edge(self, from_file: Path, to_file: Path) -> bool:
        """A module and an ancestor or descendant module in its own tree (BACK-2129).

        `mod x;` plus `use crate::parent::Item` in the child is how a Rust module tree is
        written; the compiler resolves it with no load order, so it is not a cycle. Two
        modules that are not on one branch of the tree (siblings, cousins) stay ordinary
        edges, so a real `a` <-> `b` cycle is still found.
        """
        return _in_module_dir(to_file, from_file) or _in_module_dir(from_file, to_file)

    def _find_cargo_root(self, start_path: Path) -> Optional[Path]:
        """Find Cargo.toml file by walking up directory tree.

        Args:
            start_path: Directory to start search from

        Returns:
            Directory containing Cargo.toml, or None if not found
        """
        return nearest_marker_dir(start_path, 'Cargo.toml')

    def is_intra_project_import(
        self,
        stmt: ImportStatement,
        base_path: Path,
        search_paths: Optional[List[Path]] = None,
        project_namespaces: Optional[Set[str]] = None,
        packages: Optional[PackageModel] = None,
    ) -> Optional[bool]:
        """A `crate::`/`super::`/`self::` use path (``stmt.is_relative``) is
        unambiguously intra-project. Everything else (a bare crate name --
        ``use serde::Deserialize``, or a Rust 2018+ own-crate reference by
        name, e.g. an integration test's ``use mylib::Config``) needs
        Cargo.toml to tell apart (BACK-1189):

          1. ``std``/``core``/``alloc`` are always ``False`` -- no manifest
             needed.
          2. Otherwise find the nearest Cargo.toml (same walk
             :meth:`_find_cargo_root` already does for resolution) and
             check its ``[package].name`` (the crate's own name, referenced
             this way from its own integration tests) and its
             dependency tables. A ``path = "..."`` dependency is a sibling
             crate in the same tree (a workspace member), not external, so
             its name counts as local, not a real dependency name.
          3. Anything else (a `git`/version-only dependency this
             particular Cargo.toml doesn't list, e.g. inherited via
             ``[workspace.dependencies]`` + ``dep.workspace = true``) stays
             ``None`` -- honest under-classification, never a guess.
        """
        if stmt.is_relative:
            return True
        top_level = stmt.module_name.split('::')[0]
        if not top_level:
            return None
        if top_level in _RUST_STD_CRATES:
            return False
        crate_root = self._find_cargo_root(base_path)
        if crate_root is None:
            return None
        local_names, external_names = _rust_crate_inventory(crate_root)
        if top_level in local_names:
            return True
        if top_level in external_names:
            return False
        return None

    @staticmethod
    def _deepest_module_match(parts: List[str], base_dir: Path) -> Optional[Path]:
        """Find the DEEPEST existing module file matching a prefix of `parts`.

        BACK-XXX: A `use` path like `crate::search::facet::filter::index_filter::foo`
        names a real *file* only down to wherever the last actual module boundary is
        (here, `search/facet/filter/index_filter.rs`) — everything after that is an
        item name (function/struct/const), not a further directory. The previous
        implementation only ever consumed `parts[0]`, so any path with 2+ module
        segments before the item name silently resolved to the wrong (too-shallow)
        file or nothing at all — a confirmed silent false negative on real code
        (Meilisearch `samples/rust`: `search/facet/filter/tests.rs`'s
        `use crate::search::facet::filter::index_filter::serialize_index_filter_to_filter_string`
        was never counted as a dependent of `index_filter.rs`).

        Rust supports BOTH module-per-file (`a/b.rs`) and module-per-directory
        (`a/b/mod.rs`) at every level, so both forms are tried at every prefix depth,
        starting from the longest prefix (most specific) and shortening until a real
        file is found. This mirrors Go's package-directory fallback (BACK-553) and
        TS's index-vs-dir handling (BACK-556) — same shape of bug, different language.
        """
        for n in range(len(parts), 0, -1):
            prefix = parts[:n]
            module_file = base_dir.joinpath(*prefix).with_suffix('.rs')
            if module_file.exists():
                return module_file.resolve()
            mod_file = base_dir.joinpath(*prefix, 'mod.rs')
            if mod_file.exists():
                return mod_file.resolve()
        return None

    def _resolve_from_root(self, path: str, src_dir: Path) -> Optional[Path]:
        """Resolve use path from crate root (src/).

        Examples:
            'utils' -> src/utils.rs or src/utils/mod.rs
            'models::User' -> src/models.rs or src/models/mod.rs (User is item in file)
            'search::facet::filter::index_filter::foo' ->
                src/search/facet/filter/index_filter.rs (deepest real module file)
        """
        parts = path.split('::')
        if not parts:
            return None
        return self._deepest_module_match(parts, src_dir)

    def _resolve_from_dir(self, path: str, module_dir: Path) -> Optional[Path]:
        """Resolve use path from current module directory.

        Examples:
            'config' -> ./config.rs or ./config/mod.rs
            'a::b::Item' -> ./a/b.rs or ./a/b/mod.rs (deepest real module file)
        """
        parts = path.split('::')
        if not parts:
            return None
        return self._deepest_module_match(parts, module_dir)

    def _resolve_super(self, path: str, current_file_dir: Path) -> Optional[Path]:
        """Resolve `super::path` — relative to the PARENT module of the current file.

        Rust's two valid module-declaration styles give two different parent-module
        locations for a file at `<dir>/<name>.rs`:
        - 2018+-style ("mod-per-file"): `<dir>/<name>.rs` is a submodule of the module
          whose own file is `<dir>/<parent_name>.rs` (a *sibling* of `<dir>`, one level
          up) — e.g. `search/facet.rs` and `search/facet/x.rs` co-exist; `super::` from
          `x.rs` means "look in `search/facet` first" i.e. this file's own directory.
        - 2015-style ("mod-per-directory"): `<dir>/mod.rs` IS the parent module file,
          and siblings in the same `<dir>` (e.g. `<dir>/x.rs`) reach their parent via
          `<dir>` itself too.
        In both styles, the parent module's own namespace for resolving further `::`
        segments is `current_file_dir` (this file's own directory) UNLESS this file
        *is* a `mod.rs`, in which case its parent module's namespace is one directory
        further up (`current_file_dir.parent`).
        """
        parts = path.split('::')
        if not parts:
            return None
        extra_supers = 0
        while parts and parts[0] == 'super':
            extra_supers += 1
            parts = parts[1:]
        if not parts:
            return None
        anchor = current_file_dir
        for _ in range(extra_supers):
            if anchor == anchor.parent:
                return None
            anchor = anchor.parent
        bases = [anchor]
        if anchor != anchor.parent:
            bases.append(anchor.parent)
        for base in bases:
            result = self._deepest_module_match(parts, base)
            if result:
                return result
        return None


# ---------------------------------------------------------------------------
# BACK-1189: Cargo.toml-informed crate inventory for is_intra_project_import.
# Cached per crate root -- see the equivalent Python cache's comment
# (analyzers/imports/python.py) for why: a directory's worth of Cargo.toml
# parsing repeated across every unresolved `use` in a large crate is real,
# measured overhead, not a hypothetical one.
# ---------------------------------------------------------------------------

def _dependency_table_names(table: dict) -> Tuple[Set[str], Set[str]]:
    """Split one Cargo.toml dependency table (``[dependencies]``,
    ``[dev-dependencies]``, ``[build-dependencies]``) into (local, external)
    crate-identifier names. A ``path = "..."`` entry is a sibling crate in
    the same tree (a workspace member) -- local, not a real dependency --
    everything else (a bare version string, or a table with ``version``/
    ``git``/``workspace`` but no ``path``) is a real external dependency."""
    local: Set[str] = set()
    external: Set[str] = set()
    for name, spec in (table or {}).items():
        ident = name.replace('-', '_')
        if isinstance(spec, dict) and 'path' in spec:
            local.add(ident)
        else:
            external.add(ident)
    return local, external


def cargo_dependency_tables(manifest: dict) -> Iterator[dict]:
    """Every dependency table of a Cargo.toml, the ``[target.'cfg(windows)'.*]`` ones included."""
    platforms = manifest.get('target')
    for owner in (manifest, *(platforms.values() if isinstance(platforms, dict) else ())):
        for name in _CARGO_DEPENDENCY_TABLES:
            table = owner.get(name) if isinstance(owner, dict) else None
            if isinstance(table, dict):
                yield table


@lru_cache(maxsize=256)
def _rust_crate_inventory(crate_root: Path) -> Tuple[FrozenSet[str], FrozenSet[str]]:
    """(local crate-identifier names, external dependency names) for the
    crate rooted at *crate_root* -- the manifest inventory that upgrades
    ``is_intra_project_import``'s honest ``None`` for a bare crate-name use
    path into a real verdict (BACK-1189)."""
    local: Set[str] = set()
    external: Set[str] = set()
    try:
        with open(crate_root / 'Cargo.toml', 'rb') as f:
            data = tomllib.load(f)
    except (OSError, ValueError):
        return frozenset(), frozenset()

    package_name = ((data.get('package') or {}).get('name'))
    if package_name:
        # Own crate, referenced by name -- the common integration-test shape
        # (tests/*.rs uses `use mylib::Config;`, not `crate::Config`).
        local.add(package_name.replace('-', '_'))

    for table in cargo_dependency_tables(data):
        table_local, table_external = _dependency_table_names(table)
        local.update(table_local)
        external.update(table_external)

    return frozenset(local), frozenset(external)


# ---------------------------------------------------------------------------
# BACK-2549/2559: Cargo manifests as package units of the scan's package model. Cargo's own rules: a
# target's root file is its `path` or the conventional one (src/lib.rs; src/main.rs and src/bin/;
# tests/, examples/, benches/, each also as `<dir>/<name>/main.rs`; build.rs), auto-discovery can be
# switched off per kind, and a dependency is in-tree when it has a `path`, written in place or inherited
# from the workspace root's [workspace.dependencies] with `workspace = true`.
# ---------------------------------------------------------------------------

_CARGO_TARGET_TABLES = ('bin', 'test', 'example', 'bench')
_CARGO_AUTO_DIRS = (('autobins', ('src', 'bin')), ('autotests', ('tests',)),
                    ('autoexamples', ('examples',)), ('autobenches', ('benches',)))
_CARGO_DEPENDENCY_TABLES = ('dependencies', 'dev-dependencies', 'build-dependencies')


def _read_cargo(manifest: Path, on_error: Callable[[OSError], None]) -> Optional[dict]:
    """A parsed Cargo.toml; None when it cannot be read (reported) or is not TOML (Cargo rejects it too,
    so it declares nothing)."""
    try:
        with open(manifest, 'rb') as f:
            return tomllib.load(f)
    except OSError as error:
        on_error(error)
    except ValueError:  # TOMLDecodeError, or bytes that are not UTF-8
        pass
    return None


def _cargo_units(
    manifests: List[Path],
    files: List[Path],
    on_error: Callable[[OSError], None],
    extractor: Optional[RustExtractor] = None,
) -> List[PackageUnit]:
    docs = {m: doc for m in manifests if (doc := _read_cargo(m, on_error)) is not None}
    resolved_files = [f.resolve() for f in files]
    # `<dir>/<name>/main.rs` is its own target root; the scanned files say where such roots are
    main_dirs = {f.parent for f in resolved_files if f.name == 'main.rs'}
    units = []
    for manifest, doc in docs.items():
        package = doc.get('package')
        if isinstance(package, dict) and isinstance(package.get('name'), str):
            units.append(_cargo_unit(manifest, doc, package, docs, main_dirs, resolved_files, on_error, extractor))
    return units


def _cargo_edition_is_2015(package_dir: Path, package: dict, docs: Dict[Path, dict]) -> bool:
    edition = package.get('edition')
    if isinstance(edition, str):
        return edition == '2015'
    if isinstance(edition, dict) and edition.get('workspace') is True:
        for directory in (package_dir, *package_dir.parents):
            ws = docs.get(directory / 'Cargo.toml', {}).get('workspace')
            if isinstance(ws, dict):
                ws_pkg = ws.get('package')
                ws_edition = ws_pkg.get('edition') if isinstance(ws_pkg, dict) else None
                if isinstance(ws_edition, str):
                    return ws_edition == '2015'
                break
    return False


def _explicit_target_files(package_dir: Path, doc: dict) -> Set[Path]:
    roots: Set[Path] = set()
    for table in _CARGO_TARGET_TABLES:
        entries = doc.get(table)
        for entry in entries if isinstance(entries, list) else ():
            if isinstance(entry, dict) and isinstance(entry.get('path'), str):
                candidate = (package_dir / entry['path']).resolve()
                if candidate.is_file():
                    roots.add(candidate)
    return roots


def _auto_target_files(package_dir: Path, package: dict, resolved_files: List[Path]) -> Set[Path]:
    roots: Set[Path] = set()
    resolved_pkg_dir = package_dir.resolve()
    for flag, parts in _CARGO_AUTO_DIRS:
        if package.get(flag, True) is False:
            continue
        auto = resolved_pkg_dir.joinpath(*parts)
        roots.update(
            f for f in resolved_files
            if f.parent == auto or (f.name == 'main.rs' and f.parent.parent == auto)
        )
    return roots


def _cargo_crate_root_files(
    package_dir: Path,
    doc: dict,
    package: dict,
    library_root: Optional[Path],
    resolved_files: List[Path],
) -> Tuple[Path, ...]:
    """Every Cargo target's root ``.rs`` file (resolved, existing) for ``package_dir``."""
    roots = _explicit_target_files(package_dir, doc) | _auto_target_files(package_dir, package, resolved_files)
    if library_root is not None and library_root.is_file():
        roots.add(library_root)
    if package.get('autobins', True) is not False:
        default_main = (package_dir / 'src' / 'main.rs').resolve()
        if default_main.is_file():
            roots.add(default_main)
    build = package.get('build')
    build_file = (package_dir / build).resolve() if isinstance(build, str) else (
        (package_dir / 'build.rs').resolve() if build is not False else None
    )
    if build_file is not None and build_file.is_file():
        roots.add(build_file)
    return tuple(sorted(roots))


def _cargo_unit(
    manifest: Path,
    doc: dict,
    package: dict,
    docs: Dict[Path, dict],
    main_dirs: Set[Path],
    resolved_files: List[Path],
    on_error: Callable[[OSError], None],
    extractor: Optional[RustExtractor] = None,
) -> PackageUnit:
    package_dir = manifest.parent
    lib_table = doc.get('lib')
    lib: dict = lib_table if isinstance(lib_table, dict) else {}
    if isinstance(lib.get('path'), str):
        library_root: Optional[Path] = (package_dir / lib['path']).resolve()
    else:
        default = package_dir / 'src' / 'lib.rs'
        library_root = default if default.is_file() else None
    name = lib['name'] if isinstance(lib.get('name'), str) else package['name']
    module_index: object = None
    if extractor is not None:
        root_files = _cargo_crate_root_files(package_dir, doc, package, library_root, resolved_files)
        is_2015 = _cargo_edition_is_2015(package_dir, package, docs)
        trees = []
        for root_file in root_files:
            try:
                trees.append(build_crate_tree(root_file, is_2015, extractor._get_tree_analyzer,
                                              extractor._parse_use_declaration))
            except OSError as error:  # a `mod` file behind an unreadable directory (BACK-2946)
                on_error(error)
        module_index = RustPackageTrees(tuple(trees))
    return PackageUnit(manifest, name.replace('-', '_'), library_root,
                       _cargo_target_roots(package_dir, doc, package, library_root, main_dirs),
                       tuple(sorted(set(_cargo_local_dependencies(package_dir, doc, docs)))),
                       module_index=module_index)


def _cargo_target_roots(package_dir: Path, doc: dict, package: dict, library_root: Optional[Path],
                        main_dirs: Set[Path]) -> Tuple[Path, ...]:
    """The root-module directory of every target the manifest declares or Cargo discovers."""
    roots = {package_dir / 'src'}
    if library_root is not None:
        roots.add(library_root.parent)
    for table in _CARGO_TARGET_TABLES:
        entries = doc.get(table)
        for entry in entries if isinstance(entries, list) else ():
            if isinstance(entry, dict) and isinstance(entry.get('path'), str):
                roots.add((package_dir / entry['path']).resolve().parent)
    for flag, parts in _CARGO_AUTO_DIRS:
        if package.get(flag, True) is not False:
            auto = package_dir.joinpath(*parts)
            roots.add(auto)
            roots.update(d for d in main_dirs if d.parent == auto)
    build = package.get('build')
    if isinstance(build, str):
        roots.add((package_dir / build).resolve().parent)
    elif build is not False and (package_dir / 'build.rs').is_file():
        roots.add(package_dir)
    return tuple(sorted(roots))


def _cargo_local_dependencies(package_dir: Path, doc: dict, docs: Dict[Path, dict]) -> Iterator[Tuple[str, Path]]:
    """(name as code spells it, the dependency's manifest) for each path dependency, the target-specific
    tables included."""
    tables = [doc.get(name) for name in _CARGO_DEPENDENCY_TABLES]
    targets = doc.get('target')
    for platform in (targets.values() if isinstance(targets, dict) else ()):
        if isinstance(platform, dict):
            tables += [platform.get(name) for name in _CARGO_DEPENDENCY_TABLES]
    workspace = _cargo_workspace_dependencies(package_dir, docs)
    for table in tables:
        for key, spec in (table.items() if isinstance(table, dict) else ()):
            if not isinstance(spec, dict):
                continue
            base, path = package_dir, spec.get('path')
            if path is None and spec.get('workspace') is True and workspace is not None:
                inherited = workspace[1].get(key)
                base, path = workspace[0], inherited.get('path') if isinstance(inherited, dict) else None
            if isinstance(path, str):
                yield key.replace('-', '_'), (base / path / 'Cargo.toml').resolve()


def _cargo_workspace_dependencies(package_dir: Path, docs: Dict[Path, dict]) -> Optional[Tuple[Path, dict]]:
    """The nearest workspace root at or above the package (read among ``docs``) and its
    ``[workspace.dependencies]``."""
    for directory in (package_dir, *package_dir.parents):
        workspace = docs.get(directory / 'Cargo.toml', {}).get('workspace')
        if isinstance(workspace, dict):
            dependencies = workspace.get('dependencies')
            return directory, dependencies if isinstance(dependencies, dict) else {}
    return None


# Backward compatibility: Keep old function-based API
def extract_rust_imports(file_path: Path) -> List[ImportStatement]:
    """Extract all use declarations from Rust file.

    DEPRECATED: Use RustExtractor().extract_imports() instead.
    Kept for backward compatibility with existing code.
    """
    extractor = RustExtractor()
    return extractor.extract_imports(file_path)


__all__ = [
    'RustExtractor',
    'extract_rust_imports',  # deprecated
]


# Manifest inventory: reset at every host request so an edited manifest is re-read (BACK-1572).
register_request_cache(__name__, _rust_crate_inventory.cache_clear)
