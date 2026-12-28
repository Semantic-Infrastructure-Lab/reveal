"""Tree-sitter surface extraction for Rust — env vars, FS writes, HTTP routes, CLI, imports.

BACK-403 pt 2 (surface breadth). Mirrors nav_surface_go.py's categorised-dict
shape but walks Rust's grammar:

- **HTTP routes**, two dominant idioms:
    * Actix-web / Rocket **attribute macros**: `#[get("/path")]`,
      `#[post("/path")]`, … — an `attribute_item` whose `attribute` identifier
      is an HTTP verb and whose `token_tree` holds a leading-`/` string.
    * Axum / Actix builder: `.route("/path", get(handler))` — a `.route(...)`
      call whose first argument is a leading-`/` string and whose second
      argument is a `verb(handler)` call (the verb is read from that nested
      call; unrecognised → method `ANY`).
    * Actix programmatic routing: `web::resource("/path")` / `web::scope("/path")`
      — the verb lives on a chained `.route(web::get()…)` (and a resource may
      bind several), so method is reported `ANY`; the surfaced value is the path.
      Without this, `surface` returns a misleading blank on a real actix app
      (e.g. Meilisearch), which reads as "no HTTP surface".
  As with the Go/Ruby scanners the **leading-`/` guard** keeps a stray `.route`
  or a lookalike attribute off non-route call sites.

- **env access**: `env::var("KEY")` / `std::env::var("KEY")` (and `*_os`) —
  reads only.

- **filesystem writes**: `std::fs::write` / `fs::write` and `File::create`.

- **CLI entrypoint**: a top-level `fn main` (a `function_item` that is a direct
  child of the source file — a method named `main` inside an `impl` is not the
  crate entrypoint and is excluded).

- **network/db/sdk egress**: `use` paths, matched by the `Import` rule tables in
  `surface_rules_imports.py` (BACK-1334 b).

Still ❌ (no shared node shape with the languages above): C++.
"""

from typing import Any, Dict, List, Optional
from .nav_surface_common import SURFACE_KEYS, chained_calls, scan_file_with_grammar, spell_methods, _get_text, _get_line, string_literal_text
from .surface_rules import RuleScan


from reveal.core import node_children as _children
from reveal.core import tree_root

_HTTP_VERBS: frozenset = frozenset({
    'get', 'post', 'put', 'delete', 'patch', 'head', 'options',
})


def scan_file_surface_rust(file_path: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse one Rust file and return categorised surface entries."""
    return scan_file_with_grammar(file_path, 'rust', 'Rust', _scan_tree, SURFACE_KEYS)


def _scan_tree(tree: Any, file_path: str, content_bytes: bytes) -> Dict[str, List[Dict[str, Any]]]:
    surfaces: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SURFACE_KEYS}
    rules = RuleScan('rust', content_bytes)
    rule_kinds, visit = rules.kinds, rules.visit
    root = tree_root(tree)

    # CLI: only a top-level `fn main` is the crate entrypoint.
    for child in _children(root):
        if child.type == 'function_item' and _function_item_name(child, content_bytes) == 'main':
            surfaces['cli'].append({
                'type': 'main', 'name': 'main', 'file': file_path, 'line': _get_line(child),
            })

    stack = [root]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind in rule_kinds:
            visit(node, kind)
        if kind == 'attribute_item':
            _process_attribute(node, file_path, content_bytes, surfaces)
        elif kind == 'call_expression':
            _process_call(node, file_path, content_bytes, surfaces)
        for ch in reversed(_children(node)):
            stack.append(ch)

    rules.apply(surfaces, file_path)
    return surfaces


def _function_item_name(node: Any, content_bytes: bytes) -> Optional[str]:
    for ch in _children(node):
        if ch.type == 'identifier':
            return _get_text(ch, content_bytes)
    return None


_STRING_KINDS = ('string_literal', 'raw_string_literal')


def _attribute_verb_and_path(attr_item: Any, content_bytes: bytes):
    """(verb, path) for an `#[get("/x")]`-style route attribute, or (None, None)."""
    attribute = next((c for c in _children(attr_item) if c.type == 'attribute'), None)
    if attribute is None:
        return None, None
    verb = None
    token_tree = None
    for ch in _children(attribute):
        if ch.type == 'identifier':
            verb = _get_text(ch, content_bytes)
        elif ch.type == 'token_tree':
            token_tree = ch
    if verb is None or verb.lower() not in _HTTP_VERBS or token_tree is None:
        return None, None
    for ch in _children(token_tree):
        if ch.type in _STRING_KINDS:
            path = string_literal_text(ch, content_bytes)
            if path and path.startswith('/'):
                return verb.upper(), path
    return None, None


def _process_attribute(node: Any, file_path: str, content_bytes: bytes,
                       surfaces: Dict[str, List[Dict[str, Any]]]) -> None:
    verb, path = _attribute_verb_and_path(node, content_bytes)
    if verb is None:
        return
    surfaces['http'].append({
        'type': 'route', 'name': '?', 'path': path, 'methods': verb,
        'decorator': f'#[{verb.lower()}]', 'file': file_path, 'line': _get_line(node),
    })


def _call_function_child(node: Any):
    return next((c for c in _children(node) if c.type in ('scoped_identifier', 'field_expression', 'identifier')), None)


def _first_string_arg(call_node: Any, content_bytes: bytes) -> Optional[str]:
    args = next((c for c in _children(call_node) if c.type == 'arguments'), None)
    if args is None:
        return None
    for arg in _children(args):
        if arg.type in _STRING_KINDS:
            return string_literal_text(arg, content_bytes)
    return None


def _route_call_verb(call_node: Any, content_bytes: bytes) -> str:
    """Verbs from an Axum `.route(path, get(list).post(create))` — the 2nd arg's call
    identifier and the calls chained to it that name an HTTP verb, else ANY."""
    args = next((c for c in _children(call_node) if c.type == 'arguments'), None)
    for call in (a for a in (_children(args) if args is not None else ()) if a.type == 'call_expression'):
        first = _chain_start(call)
        fn = _call_function_child(first)
        if fn is not None and fn.type == 'identifier' and _get_text(fn, content_bytes).lower() in _HTTP_VERBS:
            names = [fn, *(name for name, _ in chained_calls(first, 'field_expression'))]
            verbs = [_get_text(name, content_bytes) for name in names]
            return spell_methods(verb.upper() for verb in verbs if verb.lower() in _HTTP_VERBS)
    return 'ANY'


def _chain_start(call: Any) -> Any:
    """The call a chain starts at: ``get(list)`` of ``get(list).post(create)``."""
    while True:
        fn = _call_function_child(call)
        if fn is None or fn.type != 'field_expression' or _children(fn)[0].type != 'call_expression':
            return call
        call = _children(fn)[0]


def _process_call(node: Any, file_path: str, content_bytes: bytes,
                  surfaces: Dict[str, List[Dict[str, Any]]]) -> None:
    fn = _call_function_child(node)
    if fn is None:
        return
    line = _get_line(node)

    if fn.type == 'scoped_identifier':
        path_text = _get_text(fn, content_bytes)
        # Actix-web programmatic routing: web::resource("/path") / web::scope("/path").
        # The verb lives on a chained `.route(web::get()...)` and a resource may
        # bind several, so method is reported as ANY; the DD value is the path.
        if path_text.endswith('::resource') or path_text.endswith('::scope'):
            route_path = _first_string_arg(node, content_bytes)
            if route_path and route_path.startswith('/'):
                surfaces['http'].append({
                    'type': 'route', 'name': '?', 'path': route_path, 'methods': 'ANY',
                    'decorator': f'{path_text}()', 'file': file_path, 'line': line,
                })
            return

    if fn.type == 'field_expression':
        field = next((c for c in _children(fn) if c.type == 'field_identifier'), None)
        if field is not None and _get_text(field, content_bytes) == 'route':
            path = _first_string_arg(node, content_bytes)
            if path and path.startswith('/'):
                surfaces['http'].append({
                    'type': 'route', 'name': '?', 'path': path,
                    'methods': _route_call_verb(node, content_bytes),
                    'decorator': '.route()', 'file': file_path, 'line': line,
                })
