"""npm, yarn and pnpm workspace members, and what a specifier names inside one through its package.json."""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# BACK-772: process-lifetime cache of workspace_root -> {package name: dir},
# same rationale as the tsconfig caches above -- avoid re-globbing/re-parsing
# every workspace member's package.json once per importing file.
_WORKSPACE_PACKAGES_CACHE: Dict[str, Dict[str, Path]] = {}


def clear_workspace_packages() -> None:
    _WORKSPACE_PACKAGES_CACHE.clear()


def _load_workspace_package_globs(workspace_root: Path) -> List[str]:
    """The workspace-member glob list declared at *workspace_root* — npm/yarn
    `package.json` `"workspaces"` (array, or `{"packages": [...]}`), else
    pnpm's `pnpm-workspace.yaml` `packages:`. Empty list if neither declares
    one (a single-package repo, not a monorepo)."""
    pkg = workspace_root / 'package.json'
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text(encoding='utf-8', errors='replace'))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            workspaces = data.get('workspaces')
            if isinstance(workspaces, list):
                return [g for g in workspaces if isinstance(g, str)]
            if isinstance(workspaces, dict):
                packages = workspaces.get('packages')
                if isinstance(packages, list):
                    return [g for g in packages if isinstance(g, str)]

    pnpm_file = workspace_root / 'pnpm-workspace.yaml'
    if pnpm_file.exists():
        import yaml
        try:
            data = yaml.safe_load(pnpm_file.read_text(encoding='utf-8', errors='replace'))
        except (OSError, yaml.YAMLError, ValueError) as e:
            # An unreadable or malformed pnpm-workspace.yaml just means workspace-glob
            # resolution degrades to none -- not a parse failure of any JS/TS source file.
            # ValueError: safe_load rejects an impossible scalar value (`d: 2001-02-30`).
            logger.warning("Ignoring %s, workspace packages not resolved: %s", pnpm_file, e)
            data = None
        if isinstance(data, dict):
            packages = data.get('packages')
            if isinstance(packages, list):
                return [g for g in packages if isinstance(g, str)]
    return []


def _find_workspace_packages(workspace_root: Path) -> Dict[str, Path]:
    """BACK-772: map every workspace-member package's declared `name` to its
    directory, so a bare specifier (`@myorg/utils`, `@myorg/utils/helpers`)
    can be resolved to an in-tree package even with no `node_modules`
    installed (same buildless-monorepo problem BACK-694/698 solved for
    tsconfig `paths` -- this is the sibling gap for packages that resolve via
    their own `package.json` `exports` map instead of a tsconfig alias).

    Negated glob entries (`"!packages/excluded-*"`, real npm/pnpm workspace
    syntax) exclude matching directories from the result.
    """
    workspace_root = workspace_root.resolve()  # a relative root moves with the cwd (BACK-1571)
    key = str(workspace_root)
    if key in _WORKSPACE_PACKAGES_CACHE:
        return _WORKSPACE_PACKAGES_CACHE[key]

    globs = _load_workspace_package_globs(workspace_root)
    result: Dict[str, Path] = {}
    if not globs:
        _WORKSPACE_PACKAGES_CACHE[key] = result
        return result

    includes = [g for g in globs if not g.startswith('!')]
    excludes = [g[1:] for g in globs if g.startswith('!')]
    excluded_dirs: Set[Path] = set()
    for pattern in excludes:
        excluded_dirs.update(workspace_root.glob(pattern))

    for pattern in includes:
        for candidate in workspace_root.glob(pattern):
            if not candidate.is_dir() or candidate in excluded_dirs:
                continue
            pkg_json = candidate / 'package.json'
            if not pkg_json.is_file():
                continue
            try:
                data = json.loads(pkg_json.read_text(encoding='utf-8', errors='replace'))
            except (OSError, ValueError):
                continue
            name = data.get('name') if isinstance(data, dict) else None
            if isinstance(name, str):
                result[name] = candidate

    _WORKSPACE_PACKAGES_CACHE[key] = result
    return result


def _match_workspace_package(module_path: str, packages: Dict[str, Path]) -> Optional[Tuple[Path, str]]:
    """(package directory, exports subpath) for module_path against the
    known workspace package names, or None if no package name is a prefix.
    Longest matching name wins (mirrors npm's own longest-specifier-match,
    relevant when one workspace package's name is itself a prefix of
    another's, e.g. `@myorg/core` and `@myorg/core-utils`)."""
    if module_path in packages:
        return packages[module_path], '.'
    best_name = None
    for name in packages:
        if module_path.startswith(name + '/') and (best_name is None or len(name) > len(best_name)):
            best_name = name
    if best_name is None:
        return None
    return packages[best_name], '.' + module_path[len(best_name):]


def _resolve_export_condition(value: Any, prefer_require: bool) -> Optional[str]:
    """Descend a package.json `exports` conditional-export value (string,
    nested condition object, or fallback array) to a single target path
    string, or None. Condition preference order approximates Node's own
    resolution: the statement's own call style (`require`/`import`) first,
    then `node`, then `default` -- `types`-only branches (declaration files,
    never a real runtime module) are skipped unless nothing else matches."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            resolved = _resolve_export_condition(item, prefer_require)
            if resolved:
                return resolved
        return None
    if isinstance(value, dict):
        order = ['require', 'node', 'default'] if prefer_require else ['import', 'node', 'default']
        for cond in order:
            if cond in value:
                resolved = _resolve_export_condition(value[cond], prefer_require)
                if resolved:
                    return resolved
        for cond, cond_value in value.items():
            if cond in order or cond == 'types':
                continue
            resolved = _resolve_export_condition(cond_value, prefer_require)
            if resolved:
                return resolved
    return None


def _resolve_exports_subpath(exports: Any, subpath: str, prefer_require: bool) -> Optional[str]:
    """Target path string for `subpath` ('.' or './name') through a
    package's `exports` field, or None if unresolvable. Handles all three
    real shapes: a bare string (root export only), a subpath map (keys are
    '.'/'./*'), and a flat condition map (conditional root export, no
    subpaths at all)."""
    if isinstance(exports, str):
        return exports if subpath == '.' else None
    if not isinstance(exports, dict):
        return None

    is_subpath_map = any(k == '.' or k.startswith('./') for k in exports)
    if not is_subpath_map:
        return _resolve_export_condition(exports, prefer_require) if subpath == '.' else None

    if subpath in exports:
        return _resolve_export_condition(exports[subpath], prefer_require)

    best_key = None
    best_prefix_len = -1
    for key in exports:
        if '*' not in key:
            continue
        prefix, _, suffix = key.partition('*')
        if (subpath.startswith(prefix) and subpath.endswith(suffix)
                and len(subpath) >= len(prefix) + len(suffix)):
            if len(prefix) > best_prefix_len:
                best_prefix_len = len(prefix)
                best_key = (key, prefix, suffix)
    if not best_key:
        return None
    key, prefix, suffix = best_key
    matched = subpath[len(prefix): len(subpath) - len(suffix)] if suffix else subpath[len(prefix):]
    target = _resolve_export_condition(exports[key], prefer_require)
    return target.replace('*', matched) if target and '*' in target else target


def exported_by_workspace(module_path: str, base_path: Path) -> bool:
    """Whether a sibling workspace package's ``exports`` map declares *module_path*. Its target may be
    a build product (``./dist/..``), so a target absent from the source tree is no missing module (BACK-3108)."""
    for directory in (base_path, *base_path.parents):
        match = _match_workspace_package(module_path, _find_workspace_packages(directory))
        if match is None:
            continue
        try:
            data = json.loads((match[0] / 'package.json').read_text(encoding='utf-8', errors='replace'))
        except (OSError, ValueError):
            return False
        exports = data.get('exports') if isinstance(data, dict) else None
        if isinstance(exports, dict) and any(key.startswith('.') for key in exports):
            exports = dict.fromkeys(exports, 'declared')  # under whatever condition, `types` alone included
        return bool(_resolve_exports_subpath(exports, match[1], False))
    return False
