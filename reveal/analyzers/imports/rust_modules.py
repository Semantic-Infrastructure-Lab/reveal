"""Rust crate module-tree builder and path resolver (BACK-2560).

Builds each Cargo target's module tree from its ``mod`` declarations (``mod_item``
nodes with ``#[path = "..."]`` attributes and inline ``mod x { }`` bodies) during
the scan's package-model phase, then resolves ``crate::``/``self::``/``super::``
and workspace-crate ``use`` paths by walking that tree rather than guessing from
filesystem conventions.
"""

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ...core import node_children as _children, node_prev_sibling as _prev_sibling
from .packages import PackageModel, PackageUnit
from .types import ImportStatement

ModulePath = Tuple[str, ...]
_RawModDecl = Tuple[ModulePath, str, Optional[str], bool, int, int, Optional[Path]]
_WalkResult = Tuple[str, PackageUnit, 'RustCrateTree', ModulePath, bool, int]


@dataclass(frozen=True)
class RustCrateTree:
    """One Cargo target's module tree rooted at ``root`` (resolved)."""
    root: Path
    is_edition_2015: bool
    # module_path -> files holding its items (1 normally; 2+ for #[cfg] alternatives;
    # parent file for an inline `mod x { }`).
    modules: Tuple[Tuple[ModulePath, Tuple[Path, ...]], ...]
    # resolved file -> module_path(s) it is the file of (not its inline modules).
    owned: Tuple[Tuple[Path, Tuple[ModulePath, ...]], ...]
    # (resolved file, start_line, end_line, inline_module_path), 1-based inclusive.
    inline_spans: Tuple[Tuple[Path, int, int, ModulePath], ...]
    # module_path -> ((bound_name, use_path), ...) for top-level `use` re-exports.
    reexports: Tuple[Tuple[ModulePath, Tuple[Tuple[str, str], ...]], ...]
    # module_path -> (glob_prefix, ...) for top-level `use foo::*;` re-exports.
    glob_reexports: Tuple[Tuple[ModulePath, Tuple[str, ...]], ...]

    @cached_property
    def module_map(self) -> Dict[ModulePath, Tuple[Path, ...]]:
        return dict(self.modules)

    @cached_property
    def owned_map(self) -> Dict[Path, Tuple[ModulePath, ...]]:
        return dict(self.owned)

    @cached_property
    def reexport_map(self) -> Dict[ModulePath, Dict[str, str]]:
        out: Dict[ModulePath, Dict[str, str]] = {}
        for mod, pairs in self.reexports:
            mapping: Dict[str, str] = {}
            for name, path in pairs:
                mapping.setdefault(name, path)
            out[mod] = mapping
        return out

    @cached_property
    def glob_map(self) -> Dict[ModulePath, Tuple[str, ...]]:
        return dict(self.glob_reexports)

    @cached_property
    def spans_by_file(self) -> Dict[Path, Tuple[Tuple[int, int, ModulePath], ...]]:
        grouped: Dict[Path, List[Tuple[int, int, ModulePath]]] = {}
        for file_path, start, end, mod in self.inline_spans:
            grouped.setdefault(file_path, []).append((start, end, mod))
        # Narrowest (innermost) span first so the first enclosing hit wins.
        return {
            f: tuple(sorted(spans, key=lambda s: (s[1] - s[0], -len(s[2]))))
            for f, spans in grouped.items()
        }

    def module_for_statement(self, file_path: Path, line_number: int) -> Tuple[ModulePath, ...]:
        """Module path(s) owning ``line_number`` in ``file_path``.

        If ``line_number`` falls inside an inline ``mod x { ... }`` declared in
        ``file_path``, returns that innermost inline module path (for every
        crate-tree module owning ``file_path``); otherwise returns the file's own
        owned module path(s).
        """
        base_mods = self.owned_map.get(file_path, ())
        if not base_mods:
            return ()
        spans = self.spans_by_file.get(file_path)
        if spans and line_number > 0:
            for start, end, mod in spans:
                if start <= line_number <= end:
                    return (mod,)
        return base_mods


@dataclass(frozen=True)
class RustPackageTrees:
    """All crate module trees belonging to one Cargo ``PackageUnit``."""
    trees: Tuple[RustCrateTree, ...] = ()

    @cached_property
    def by_root(self) -> Dict[Path, RustCrateTree]:
        return {tree.root: tree for tree in self.trees}

    @cached_property
    def homes(self) -> Dict[Path, Tuple[RustCrateTree, ...]]:
        grouped: Dict[Path, List[RustCrateTree]] = {}
        for tree in self.trees:
            for file_path in tree.owned_map:
                grouped.setdefault(file_path, []).append(tree)
        return {f: tuple(ts) for f, ts in grouped.items()}


def _string_literal_value(raw: str) -> Optional[str]:
    """Unquote a Rust string literal (normal ``"..."`` or raw ``r#"..."#``)."""
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return raw[1:-1]
    if raw.startswith('r') and '"' in raw:
        first = raw.index('"')
        last = raw.rindex('"')
        if last > first:
            return raw[first + 1:last]
    return None


def _path_attr_in_item(attr_item, analyzer) -> Optional[str]:
    """Extract the string value from one ``#[path = "..."]`` ``attribute_item``, if present."""
    for child in _children(attr_item):
        if child.type != 'attribute':
            continue
        attr_children = _children(child)
        if not attr_children or attr_children[0].type != 'identifier':
            continue
        if analyzer._get_node_text(attr_children[0]) != 'path':
            continue
        for ac in attr_children[1:]:
            if ac.type == 'string_literal':
                return _string_literal_value(analyzer._get_node_text(ac))
    return None


def _extract_path_attr(mod_node, analyzer) -> Optional[str]:
    """Return the string value of a ``#[path = "..."]`` attribute on ``mod_node``.

    Supports both newer tree-sitter-rust grammars (``1.29+``, where ``attribute_item``
    nodes sit inside an ``attributes`` child of ``mod_item``) and older grammars
    (``1.25``, where ``attribute_item`` nodes are preceding siblings of ``mod_item``).
    """
    for child in _children(mod_node):
        if child.type == 'attribute_item':
            value = _path_attr_in_item(child, analyzer)
            if value is not None:
                return value
        elif child.type == 'attributes':
            for attr_child in _children(child):
                if attr_child.type == 'attribute_item':
                    value = _path_attr_in_item(attr_child, analyzer)
                    if value is not None:
                        return value
    sibling = _prev_sibling(mod_node)
    while sibling is not None and sibling.type in ('attribute_item', 'line_comment', 'block_comment'):
        if sibling.type == 'attribute_item':
            value = _path_attr_in_item(sibling, analyzer)
            if value is not None:
                return value
        sibling = _prev_sibling(sibling)
    return None


def _strip_raw_ident(name: str) -> str:
    return name[2:] if name.startswith('r#') else name


def _record_use_reexports(
    use_node,
    file_path: Path,
    analyzer,
    parse_use: Callable[[object, Path, object], List[ImportStatement]],
    inline: ModulePath,
    reexports: Dict[ModulePath, List[Tuple[str, str]]],
    globs: Dict[ModulePath, List[str]],
) -> None:
    """Record module-level ``use`` bindings and glob prefixes for ``inline``."""
    for stmt in parse_use(use_node, file_path, analyzer):
        mod_name = stmt.module_name
        if not mod_name:
            continue
        if stmt.import_type == 'glob_use' and mod_name.endswith('::*'):
            globs.setdefault(inline, []).append(mod_name[:-3])
        else:
            bound = stmt.alias or mod_name.rsplit('::', 1)[-1]
            if bound and bound != '_':
                reexports.setdefault(inline, []).append((bound, mod_name))


def _collect_file_items(
    file_path: Path,
    base_dir: Path,
    get_tree_analyzer: Callable[[Path], Any],
    parse_use: Callable[[Any, Path, Any], List[ImportStatement]],
) -> Tuple[List[_RawModDecl], Dict[ModulePath, List[Tuple[str, str]]], Dict[ModulePath, List[str]]]:
    """Parse ``file_path`` via Reveal's shared tree-sitter seam and extract:
    - module-level ``mod_item`` declarations (including inside inline ``mod { }``)
    - module-level ``use`` re-export bindings and glob prefixes per inline suffix.
    """
    analyzer = get_tree_analyzer(file_path)
    tree = getattr(analyzer, 'tree', None) if analyzer is not None else None
    if tree is None:
        return [], {}, {}

    decls: List[_RawModDecl] = []
    reexports: Dict[ModulePath, List[Tuple[str, str]]] = {}
    globs: Dict[ModulePath, List[str]] = {}

    def _walk_container(container, inline: ModulePath, cur_dir: Optional[Path]) -> None:
        for child in _children(container):
            kind = child.type
            if kind == 'mod_item':
                _record_mod_item(child, inline, cur_dir)
            elif kind == 'use_declaration':
                _record_use_reexports(child, file_path, analyzer, parse_use, inline, reexports, globs)

    def _record_mod_item(node, inline: ModulePath, cur_dir: Optional[Path]) -> None:
        name_node = node.child_by_field_name('name')
        if name_node is None:
            return
        name = _strip_raw_ident(analyzer._get_node_text(name_node))
        if not name:
            return
        attr = _extract_path_attr(node, analyzer)
        body = node.child_by_field_name('body')
        if body is None:
            decls.append((inline, name, attr, False, 0, 0, cur_dir))
            return
        decls.append((inline, name, attr, True, node.start_point.row + 1, node.end_point.row + 1, cur_dir))
        parent_dir = (file_path.parent if not inline else (cur_dir or base_dir)) if attr is not None else (cur_dir or base_dir)
        next_dir = parent_dir / (attr if attr is not None else name)
        _walk_container(body, inline + (name,), next_dir)

    _walk_container(tree.root_node, (), None)
    return decls, reexports, globs


def _resolve_mod_file(
    file_path: Path,
    directory: Path,
    inline: ModulePath,
    name: str,
    attr: Optional[str],
    custom_dir: Optional[Path],
) -> Optional[Path]:
    """Resolve an external ``mod name;`` declaration to its existing file, or None."""
    if attr is not None and not inline:
        base = file_path.parent
    elif custom_dir is not None:
        base = custom_dir
    else:
        base = directory.joinpath(*inline)
    candidates = [base / attr] if attr is not None else [base / f'{name}.rs', base / name / 'mod.rs']
    return next((c.resolve() for c in candidates if c.is_file()), None)


def _register_mod_decl(
    file_path: Path,
    directory: Path,
    path: ModulePath,
    decl: _RawModDecl,
    modules: Dict[ModulePath, List[Path]],
    owned: Dict[Path, List[ModulePath]],
    inline_spans: List[Tuple[Path, int, int, ModulePath]],
    pending: List[Tuple[Path, ModulePath]],
    visited: Set[Tuple[Path, ModulePath]],
) -> None:
    """Register one ``mod_item`` declaration into the in-progress crate tree."""
    inline, name, attr, has_body, start_line, end_line, custom_dir = decl
    module = path + inline + (name,)
    child = file_path if has_body else _resolve_mod_file(file_path, directory, inline, name, attr, custom_dir)
    if has_body:
        inline_spans.append((file_path, start_line, end_line, module))
    if child is None or child in modules.get(module, ()):
        return
    modules.setdefault(module, []).append(child)
    if has_body:
        return
    if module not in owned.setdefault(child, []):
        owned[child].append(module)
    if (child, module) not in visited:
        visited.add((child, module))
        pending.append((child, module))


def build_crate_tree(
    root: Path,
    is_edition_2015: bool,
    get_tree_analyzer: Callable[[Path], Any],
    parse_use: Callable[[Any, Path, Any], List[ImportStatement]],
) -> RustCrateTree:
    """Build rustc's module tree starting from one crate root file."""
    resolved_root = root.resolve()
    modules: Dict[ModulePath, List[Path]] = {(): [resolved_root]}
    owned: Dict[Path, List[ModulePath]] = {resolved_root: [()]}
    inline_spans: List[Tuple[Path, int, int, ModulePath]] = []
    reexports: Dict[ModulePath, List[Tuple[str, str]]] = {}
    globs: Dict[ModulePath, List[str]] = {}
    pending: List[Tuple[Path, ModulePath]] = [(resolved_root, ())]
    visited: Set[Tuple[Path, ModulePath]] = {(resolved_root, ())}

    while pending:
        file_path, path = pending.pop()
        directory = (
            file_path.parent
            if file_path == resolved_root or file_path.name == 'mod.rs'
            else file_path.with_suffix('')
        )
        decls, file_reexports, file_globs = _collect_file_items(
            file_path, directory, get_tree_analyzer, parse_use,
        )
        for suffix, pairs in file_reexports.items():
            reexports.setdefault(path + suffix, []).extend(pairs)
        for suffix, prefixes in file_globs.items():
            globs.setdefault(path + suffix, []).extend(prefixes)
        for decl in decls:
            _register_mod_decl(
                file_path, directory, path, decl,
                modules, owned, inline_spans, pending, visited,
            )

    return RustCrateTree(
        root=resolved_root,
        is_edition_2015=is_edition_2015,
        modules=tuple((m, tuple(fs)) for m, fs in sorted(modules.items())),
        owned=tuple((f, tuple(ms)) for f, ms in sorted(owned.items())),
        inline_spans=tuple(inline_spans),
        reexports=tuple((m, tuple(ps)) for m, ps in sorted(reexports.items())),
        glob_reexports=tuple((m, tuple(gs)) for m, gs in sorted(globs.items())),
    )


def _library_tree(unit: PackageUnit) -> Optional[RustCrateTree]:
    pkg_trees = unit.module_index
    if not isinstance(pkg_trees, RustPackageTrees) or unit.library_root is None:
        return None
    return pkg_trees.by_root.get(unit.library_root)


def _child_module(
    unit: PackageUnit,
    tree: RustCrateTree,
    module: ModulePath,
    name: str,
    model: PackageModel,
    active: Set[Tuple[Path, ModulePath, str]],
) -> Optional[Tuple[PackageUnit, RustCrateTree, ModulePath]]:
    """Resolve one module-path segment ``name`` inside ``(unit, tree, module)``."""
    direct = module + (name,)
    if direct in tree.module_map:
        return unit, tree, direct

    key = (tree.root, module, name)
    if key in active:
        return None
    active.add(key)
    try:
        bound = tree.reexport_map.get(module)
        if bound and name in bound:
            walked = _walk_path(unit, tree, module, bound[name], model, active)
            if walked is not None and walked[4]:
                return walked[1], walked[2], walked[3]
        for glob_prefix in tree.glob_map.get(module, ()):
            walked = _walk_path(unit, tree, module, glob_prefix, model, active)
            if walked is not None and walked[4]:
                found = _child_module(walked[1], walked[2], walked[3], name, model, active)
                if found is not None:
                    return found
        return None
    finally:
        active.discard(key)


def _resolve_anchor(
    unit: PackageUnit,
    tree: RustCrateTree,
    module: ModulePath,
    head: str,
    rest: List[str],
    absolute: bool,
    model: PackageModel,
    active: Set[Tuple[Path, ModulePath, str]],
) -> Optional[Tuple[str, PackageUnit, RustCrateTree, ModulePath, List[str]]]:
    """Resolve the starting anchor ``(kind, unit, tree, module, remaining_segments)``."""
    if head in ('crate', 'self', 'super') and not absolute:
        if head == 'crate':
            return 'anchored', unit, tree, (), rest
        if head == 'self':
            return 'anchored', unit, tree, module, rest
        return ('anchored', unit, tree, module[:-1], rest) if module else None
    dep = model.named_unit(unit.manifest.parent, head)
    if dep is not None and dep.library_root is not None:
        dep_tree = _library_tree(dep)
        return ('extern', dep, dep_tree, (), rest) if dep_tree is not None else None
    if not absolute and tree.is_edition_2015:
        return 'anchored', unit, tree, (), [head, *rest]
    if not absolute:
        bare = _child_module(unit, tree, module, head, model, active)
        if bare is not None:
            return 'bare', bare[0], bare[1], bare[2], rest
    return None


def _walk_path(
    unit: PackageUnit,
    tree: RustCrateTree,
    module: ModulePath,
    raw_path: str,
    model: PackageModel,
    active: Set[Tuple[Path, ModulePath, str]],
) -> Optional[_WalkResult]:
    """Walk ``raw_path`` from ``(unit, tree, module)`` through the crate module tree.

    Returns ``(kind, target_unit, target_tree, target_module, complete, below_anchor)``
    or ``None`` when the path does not name a module in this workspace.
    """
    cleaned = raw_path[:-3] if raw_path.endswith('::*') else raw_path
    absolute = cleaned.startswith('::')
    parts = [_strip_raw_ident(p) for p in cleaned.lstrip(':').split('::') if p]  # `r#match` names module `match`
    if not parts:
        return None
    anchor = _resolve_anchor(unit, tree, module, parts[0], parts[1:], absolute, model, active)
    if anchor is None:
        return None
    kind, cur_unit, cur_tree, current, rest = anchor

    below = 0
    for segment in rest:
        if segment in ('super', 'self') and kind == 'anchored' and below == 0:
            if segment == 'super':
                if not current:
                    return None
                current = current[:-1]
            continue
        found = _child_module(cur_unit, cur_tree, current, segment, model, active)
        if found is None:
            return kind, cur_unit, cur_tree, current, False, below
        cur_unit, cur_tree, current = found
        below += 1

    return kind, cur_unit, cur_tree, current, True, below


def resolve_in_module_trees(
    unit: PackageUnit,
    file_path: Path,
    line_number: int,
    use_path: str,
    model: PackageModel,
) -> Optional[List[Path]]:
    """Resolve ``use_path`` from ``file_path`` using ``unit``'s crate module trees.

    Returns ``None`` if ``file_path`` is not owned by any crate tree in ``unit``
    (allowing the caller's fallback convention to apply). Returns a (possibly empty)
    list of resolved target ``Path``s when ``file_path`` IS owned by at least one
    crate tree — no filesystem guessing is performed for owned files.
    """
    pkg_trees = unit.module_index
    if not isinstance(pkg_trees, RustPackageTrees):
        return None
    owning_trees = pkg_trees.homes.get(file_path)
    if not owning_trees:
        return None

    targets: List[Path] = []
    seen: Set[Path] = set()
    active: Set[Tuple[Path, ModulePath, str]] = set()
    for tree in owning_trees:
        for mod in tree.module_for_statement(file_path, line_number):
            walked = _walk_path(unit, tree, mod, use_path, model, active)
            if walked is None:
                continue
            kind, _t_unit, t_tree, t_mod, _complete, below = walked
            # A bare head naming a `mod head;` declared in this module is a use of that module's file
            # (2018 uniform paths), as `self::head::` is (BACK-1235); only an anchor with nothing below
            # it (`crate::Item`, `self::Item`) names no file of its own.
            if kind == 'anchored' and below == 0:
                continue
            for target in t_tree.module_map.get(t_mod, ()):
                if target not in seen:
                    seen.add(target)
                    targets.append(target)
    return targets
