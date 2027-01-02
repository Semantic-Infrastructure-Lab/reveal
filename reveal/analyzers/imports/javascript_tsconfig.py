"""tsconfig.json as tsc reads it: the nearest config, its ``extends`` and ``references``, and where a bare specifier
looks (``paths``, ``baseUrl``)."""

import json
import re
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

# BACK-694: process-lifetime caches for tsconfig.json discovery/parsing.
# Keyed by directory (find) / tsconfig path (parsed aliases) so a project
# with thousands of files pays the walk-up + JSONC-parse cost once, not
# once per importing file.
_TSCONFIG_FIND_CACHE: Dict[str, Optional[Path]] = {}


class TsconfigAliases(NamedTuple):
    """Where one tsconfig looks a bare specifier up."""
    paths_base: Optional[Path]      # the folder the `paths` targets start from
    paths: Dict[str, List[str]]
    base_url: Optional[Path]        # the `baseUrl` a config declares; None when none does, though `paths` has a base
    read: Tuple[Path, ...]          # every config that was looked at for these, there or not


_TSCONFIG_ALIAS_CACHE: Dict[str, TsconfigAliases] = {}

_JSONC_TOKEN_RE = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
_TRAILING_COMMA_RE = re.compile(r',(\s*[}\]])')


def _strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments from tsconfig.json's JSONC dialect, and
    drop trailing commas -- both are valid in tsconfig.json but not in
    strict JSON, and tsc/most editors accept them. String literals are
    matched and passed through verbatim so a comment marker inside a string
    is never mistaken for a real comment."""
    cleaned = []
    pos = 0
    for m in _JSONC_TOKEN_RE.finditer(text):
        cleaned.append(text[pos:m.start()])
        token = m.group(0)
        if token.startswith('"'):
            cleaned.append(token)
        # else: comment -- drop it
        pos = m.end()
    cleaned.append(text[pos:])
    return _TRAILING_COMMA_RE.sub(r'\1', ''.join(cleaned))


def _load_tsconfig_raw(path: Path) -> dict:
    """Parse one tsconfig.json's own compilerOptions (no `extends` chase)."""
    try:
        raw = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return {}
    try:
        data = json.loads(_strip_jsonc(raw))
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _find_tsconfig(start_dir: Path, stop_at: Optional[Path]) -> Optional[Path]:
    """Walk up from start_dir looking for tsconfig.json, never crossing
    above stop_at (the scan root passed in as search_paths[0] -- walking
    past it risks picking up an unrelated tsconfig.json from an enclosing
    directory outside the scanned project)."""
    current = start_dir.resolve()
    boundary = stop_at.resolve() if stop_at else None
    # Keyed resolved: a relative 'src' names a different directory after a chdir (BACK-1571).
    key = f"{current}|{boundary}"
    if key in _TSCONFIG_FIND_CACHE:
        return _TSCONFIG_FIND_CACHE[key]
    result = None
    while True:
        candidate = current / 'tsconfig.json'
        if candidate.is_file():
            result = candidate
            break
        if boundary is not None and current == boundary:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    _TSCONFIG_FIND_CACHE[key] = result
    return result


def _extends_candidates(tsconfig_path: Path, data: dict) -> List[Path]:
    """The configs `extends` may continue with, in order, there or not.

    Only relative/absolute-path `extends` entries are chased (`"./base"`,
    `"../shared/tsconfig.json"`) -- a package-name extends (e.g.
    `"@tsconfig/node18/tsconfig.json"`) would need node_modules resolution,
    out of scope for reveal's buildless design (same boundary this file's
    other resolvers already draw). TS 5.0+'s array form (`"extends":
    ["./a.json", "./b.json"]`, later entries overriding earlier) is only
    partially honored: the first resolvable relative entry is chased, not
    every entry merged -- the dominant real-world shape is a single string
    extends, and multi-base merging would need a materially different data
    structure than this single-chain walk for marginal additional recall.
    A path with no `.json` suffix gets one appended (TS's own convention).
    """
    ext = data.get('extends')
    if ext is None:
        return []
    found: List[Path] = []
    entries = ext if isinstance(ext, list) else [ext]
    for entry in entries:
        if not isinstance(entry, str) or not (entry.startswith('.') or entry.startswith('/')):
            continue
        cand_str = str(tsconfig_path.parent / entry)
        if not cand_str.endswith('.json'):
            cand_str += '.json'
        found.append(Path(cand_str))
    return found


def _next_extends_path(tsconfig_path: Path, data: dict) -> Optional[Path]:
    """The next tsconfig in an `extends` chain (the first of ``_extends_candidates`` that exists), or None."""
    return next((cand.resolve() for cand in _extends_candidates(tsconfig_path, data) if cand.is_file()), None)


def _load_tsconfig_chain(tsconfig_path: Path) -> List[Tuple[Path, dict]]:
    """[(path, raw_data), ...] for tsconfig_path and every ancestor reached
    by walking `extends`, nearest (tsconfig_path itself) first. Cycle-safe:
    stops the moment a path repeats rather than looping forever on a
    self-referencing or mutually-extending pair."""
    chain: List[Tuple[Path, dict]] = []
    seen: Set[Path] = set()
    current: Optional[Path] = tsconfig_path
    while current is not None and current not in seen:
        seen.add(current)
        data = _load_tsconfig_raw(current)
        chain.append((current, data))
        current = _next_extends_path(current, data)
    return chain


def _referenced_tsconfig_paths(tsconfig_path: Path, data: dict) -> List[Path]:
    """Sibling tsconfigs named by this config's TS project `references`
    (BACK-773) -- a *different* linkage than `extends`: it declares a build
    dependency, not config inheritance, but real-world monorepos (e.g. Nest)
    exploit it to keep a dev-facing tsconfig.json (no `paths`) pointing at a
    build-scoped tsconfig.build.json that holds the real path map. Each
    `references[].path` entry may name a directory (implying its
    tsconfig.json) or a file directly; one that is neither is returned as
    the file it would be, for the caller to skip, same tolerance as `extends`."""
    refs = data.get('references')
    if not isinstance(refs, list):
        return []
    out = []
    for entry in refs:
        if not isinstance(entry, dict):
            continue
        ref = entry.get('path')
        if not isinstance(ref, str):
            continue
        cand = tsconfig_path.parent / ref
        if cand.is_dir():
            cand = cand / 'tsconfig.json'
        else:
            cand_str = str(cand)
            if not cand_str.endswith('.json'):
                cand_str += '.json'
            cand = Path(cand_str)
        out.append(cand.resolve())
    return out


def _looked_at(chain: List[Tuple[Path, dict]]) -> List[Path]:
    """Every config an `extends` chain read or would have read had it been there."""
    return [path for config, data in chain for path in (config, *_extends_candidates(config, data))]


def _chain_aliases(
    chain: List[Tuple[Path, dict]],
) -> Tuple[Dict[str, List[str]], Optional[Path], Optional[Path]]:
    """(paths, the config that declares them, baseUrl) of an `extends` chain. Each key comes from the
    nearest config that has it, wherever the other one is (BACK-705, BACK-3082)."""
    paths: Dict[str, List[str]] = {}
    owner: Optional[Path] = None
    base_url: Optional[Path] = None
    for cfg_path, data in chain:
        options = data.get('compilerOptions')
        options = options if isinstance(options, dict) else {}
        declared, raw_base = options.get('paths'), options.get('baseUrl')
        if owner is None and isinstance(declared, dict) and declared:
            paths, owner = declared, cfg_path
        if base_url is None and isinstance(raw_base, str):
            base_url = (cfg_path.parent / raw_base).resolve()
    return paths, owner, base_url


def _get_tsconfig_aliases(tsconfig_path: Path) -> TsconfigAliases:
    """`paths` and `baseUrl` for tsconfig_path, chasing `extends` (BACK-705) so a
    project whose paths/baseUrl live in a shared base config -- a common
    monorepo pattern, `"extends": "./tsconfig.base.json"` -- isn't silently
    treated as declaring none. The nearest config in the chain that
    declares a given key wins: matches TS's own per-key override semantics,
    where a leaf config's own `paths` REPLACES the base's outright rather
    than merging with it key-by-key.

    If the `extends` chain supplies no `paths` at all, falls back to TS
    project `references` (BACK-773): each chain member's `references`
    entries are chased, in order, until one's own `extends` chain supplies
    `paths` -- covering the dev-tsconfig.json-references-build-tsconfig
    pattern real monorepos use (Nest ships exactly this)."""
    key = str(tsconfig_path)
    if key in _TSCONFIG_ALIAS_CACHE:
        return _TSCONFIG_ALIAS_CACHE[key]

    chain = _load_tsconfig_chain(tsconfig_path)
    read = _looked_at(chain)
    paths, paths_owner, base_url = _chain_aliases(chain)
    if not paths:
        references = (ref for cfg_path, data in chain for ref in _referenced_tsconfig_paths(cfg_path, data))
        for ref_path in references:
            read.append(ref_path)
            if not ref_path.is_file():
                continue
            ref_chain = _load_tsconfig_chain(ref_path)
            read += _looked_at(ref_chain)
            ref_paths, ref_owner, ref_base_url = _chain_aliases(ref_chain)
            if ref_paths:
                paths, paths_owner = ref_paths, ref_owner
                base_url = ref_base_url  # theirs, not this config's (BACK-3091)
                break

    paths_base = base_url
    if base_url is None and paths:
        # `paths` without an explicit `baseUrl` anywhere in the chain
        # resolves relative to the tsconfig.json that DECLARED `paths`
        # (TS default), not necessarily the leaf config resolution started
        # from.
        paths_base = (paths_owner or tsconfig_path).parent.resolve()
    result = TsconfigAliases(paths_base, paths, base_url, tuple(read))
    _TSCONFIG_ALIAS_CACHE[key] = result
    return result


def _match_tsconfig_path(module_path: str, base_url: Path, paths: Dict[str, List[str]]) -> List[Path]:
    """Candidate absolute targets (extension omitted) for module_path per
    tsconfig `paths`. Exact keys win outright; among wildcard (`@foo/*`)
    keys, the longest matching prefix wins, matching tsc's own resolution
    order."""
    if module_path in paths:
        return [base_url / target for target in paths[module_path]]

    best_key = None
    best_prefix_len = -1
    for key in paths:
        if '*' not in key:
            continue
        prefix, _, suffix = key.partition('*')
        if (module_path.startswith(prefix) and module_path.endswith(suffix)
                and len(module_path) >= len(prefix) + len(suffix)):
            if len(prefix) > best_prefix_len:
                best_prefix_len = len(prefix)
                best_key = (key, prefix, suffix)

    if not best_key:
        return []
    key, prefix, suffix = best_key
    matched = module_path[len(prefix): len(module_path) - len(suffix)] if suffix else module_path[len(prefix):]
    return [base_url / target.replace('*', matched) for target in paths[key]]


def _tsconfig_candidate_bases(module_path: str, aliases: TsconfigAliases) -> List[Path]:
    """Candidate absolute targets for module_path under a tsconfig, in tsc's order (BACK-1188, BACK-3238).

    A `paths` pattern that matches decides alone, even when none of its targets exists. Only a specifier no pattern
    matches is looked up under `baseUrl`, and only a declared one: `paths` without it start from the config's own
    folder, which is no place to look anything else up. A rooted specifier (`/x`) is never read under `baseUrl`.
    """
    if aliases.paths_base is not None:
        matched = _match_tsconfig_path(module_path, aliases.paths_base, aliases.paths)
        if matched:
            return matched
    if aliases.base_url is None or module_path.startswith('/'):
        return []
    return [aliases.base_url / module_path]


def clear_tsconfigs() -> None:
    _TSCONFIG_FIND_CACHE.clear()
    _TSCONFIG_ALIAS_CACHE.clear()
