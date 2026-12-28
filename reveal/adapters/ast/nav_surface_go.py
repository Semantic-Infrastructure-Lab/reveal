"""Tree-sitter surface extraction for Go — env vars, FS writes, HTTP routes, CLI, imports.

BACK-403 pt 2 (surface breadth). Mirrors nav_surface_java.py's categorised-dict
shape but walks Go's grammar:

- **HTTP routes** for the dominant Go routers, all of which express a route as a
  method call whose selector field is an HTTP verb (or ``HandleFunc``/``Handle``)
  and whose first argument is a path string:
    * Gin / Echo (upper-case verbs): ``r.GET("/users", h)``, ``e.POST(...)``,
      ``r.Any(...)``.
    * Chi / gorilla-style (title-case verbs): ``r.Get("/users", h)``.
    * net/http and gorilla/mux: ``http.HandleFunc("/health", h)`` /
      ``r.HandleFunc("/path", h)`` — the verbs of a chained ``.Methods("GET")``,
      else ``ANY``.
  Like the Ruby/PHP scanners, the **leading-``/`` first-argument guard is
  load-bearing** — it is what keeps a title-case verb like Chi's ``Get`` from
  firing on an ordinary ``cache.Get("key")`` getter.

- **env access**: ``os.Getenv("KEY")`` and ``os.LookupEnv("KEY")`` (reads only;
  ``os.Environ`` returns everything and ``os.Setenv`` is a write — neither is a
  named-key read, so both are skipped).

- **filesystem writes**: ``os.WriteFile`` / ``os.Create`` / ``os.OpenFile`` /
  ``os.Mkdir`` / ``os.MkdirAll`` / ``ioutil.WriteFile``.

- **CLI entrypoint**: a top-level ``func main()`` — a ``function_declaration``
  (not a ``method_declaration``: a receiver method named ``main`` is neither an
  entrypoint nor the same node kind) — gated on the file declaring
  ``package main`` (a ``func main`` in any other package is an ordinary
  function, not the program entrypoint).

- **network/db/sdk egress**: import-path taxonomy of common Go modules. Go
  import paths are ``/``-separated, so matching is prefix-on-``/`` (e.g.
  ``github.com/stripe/stripe-go/v72`` matches the ``github.com/stripe/stripe-go``
  SDK prefix).

Still ❌ (no shared node shape with the languages above; each its own pass):
Rust, C++.
"""

import re
from typing import Any, Dict, List, Optional
from .nav_surface_common import SURFACE_KEYS, chained_calls, scan_file_with_grammar, spell_methods, _get_text, _get_line, string_literal_text
from .surface_rules import RuleScan


from reveal.core import node_children as _children
from reveal.core import tree_root

# HTTP-verb selector fields → normalised method. Both the upper-case forms
# (Gin/Echo) and the title-case forms (Chi/gorilla) are listed explicitly
# rather than upper-casing the field, so an unrelated method whose name only
# differs in case can't sneak in; lower-case verbs are intentionally absent
# (Go's exported router methods are always capitalised).
_HTTP_VERB_FIELDS: Dict[str, str] = {
    'GET': 'GET', 'POST': 'POST', 'PUT': 'PUT', 'DELETE': 'DELETE',
    'PATCH': 'PATCH', 'HEAD': 'HEAD', 'OPTIONS': 'OPTIONS', 'Any': 'ANY',
    'Get': 'GET', 'Post': 'POST', 'Put': 'PUT', 'Delete': 'DELETE',
    'Patch': 'PATCH', 'Head': 'HEAD', 'Options': 'OPTIONS',
}

# Router registration methods whose verbs are in a chained .Methods(...), else any
# (_chained_methods). Same leading-`/` first-arg guard applies.
_HTTP_HANDLER_FIELDS: frozenset = frozenset({'HandleFunc', 'Handle'})


# os/exec process launchers (BACK-1319).


def scan_file_surface_go(file_path: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse one Go file and return categorised surface entries."""
    return scan_file_with_grammar(file_path, 'go', 'Go', _scan_tree, SURFACE_KEYS)


def _scan_tree(tree: Any, file_path: str, content_bytes: bytes) -> Dict[str, List[Dict[str, Any]]]:
    surfaces: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SURFACE_KEYS}
    rules = RuleScan('go', content_bytes)
    rule_kinds, visit = rules.kinds, rules.visit
    is_main_package = _package_name(tree, content_bytes) == 'main'

    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind in rule_kinds:
            visit(node, kind)

        if kind == 'function_declaration' and is_main_package:
            _process_function(node, file_path, content_bytes, surfaces)
        elif kind == 'call_expression':
            _process_call(node, file_path, content_bytes, surfaces)

        for ch in reversed(_children(node)):
            stack.append(ch)

    rules.apply(surfaces, file_path)
    return surfaces


def _package_name(tree: Any, content_bytes: bytes) -> Optional[str]:
    for ch in _children(tree_root(tree)):
        if ch.type == 'package_clause':
            for c in _children(ch):
                if c.type == 'package_identifier':
                    return _get_text(c, content_bytes)
    return None


def _function_name(node: Any, content_bytes: bytes) -> Optional[str]:
    """Name of a function_declaration (its direct ``identifier`` child)."""
    for ch in _children(node):
        if ch.type == 'identifier':
            return _get_text(ch, content_bytes)
    return None


def _process_function(node: Any, file_path: str, content_bytes: bytes,
                      surfaces: Dict[str, List[Dict[str, Any]]]) -> None:
    if _function_name(node, content_bytes) == 'main':
        surfaces['cli'].append({
            'type': 'main', 'name': 'main', 'file': file_path, 'line': _get_line(node),
        })


def _selector_parts(node: Any, content_bytes: bytes):
    """(receiver_text, field) for a selector_expression, or (None, None).

    The receiver is the selector's first child (an identifier for the common
    ``os.Getenv``/``r.GET`` case; a nested expression for a chained call, whose
    text is returned as-is). The field is the trailing ``field_identifier``.
    """
    if node.type != 'selector_expression':
        return None, None
    kids = _children(node)
    if not kids:
        return None, None
    field = None
    for ch in kids:
        if ch.type == 'field_identifier':
            field = _get_text(ch, content_bytes)
    receiver = _get_text(kids[0], content_bytes)
    return receiver, field


def _first_string_arg(call_node: Any, content_bytes: bytes) -> Optional[str]:
    for ch in _children(call_node):
        if ch.type != 'argument_list':
            continue
        for arg in _children(ch):
            if arg.type in ('interpreted_string_literal', 'raw_string_literal'):
                return string_literal_text(arg, content_bytes)
    return None


_ANONYMOUS_HANDLER = '<anonymous>'


def _handler_name(call_node: Any, content_bytes: bytes) -> str:
    """The route's handler: the last argument when it is a name (`ping`, `h.Ping`), else a stated
    placeholder (a func literal or a call result has no name). BACK-3056: the receiver (`r`,
    `http`) is not the handler."""
    for ch in _children(call_node):
        if ch.type != 'argument_list':
            continue
        args = [a for a in _children(ch) if a.is_named]
        if len(args) >= 2 and args[-1].type in ('identifier', 'selector_expression'):
            return content_bytes[args[-1].start_byte:args[-1].end_byte].decode('utf-8', 'replace')
    return _ANONYMOUS_HANDLER


_METHOD_CONSTANT = re.compile(r'http\.Method([A-Z][a-z]+)')  # net/http's http.MethodGet


def _chained_methods(route: Any, content_bytes: bytes) -> str:
    """The verbs gorilla/mux takes in ``r.HandleFunc(path, h).Methods("GET", http.MethodPost)`` (BACK-3223)."""
    verbs: List[Optional[str]] = []
    for name, call in chained_calls(route, 'selector_expression'):
        if _get_text(name, content_bytes) != 'Methods':
            continue
        for arg in (a for args in _children(call) if args.type == 'argument_list' for a in _children(args)):
            if arg.type in ('interpreted_string_literal', 'raw_string_literal'):
                verbs.append(string_literal_text(arg, content_bytes).upper())
            elif arg.is_named and arg.type != 'comment':
                constant = _METHOD_CONSTANT.fullmatch(_get_text(arg, content_bytes))
                verbs.append(constant.group(1).upper() if constant else None)
    return spell_methods(verbs)


def _process_call(node: Any, file_path: str, content_bytes: bytes,
                  surfaces: Dict[str, List[Dict[str, Any]]]) -> None:
    selector = next((c for c in _children(node) if c.type == 'selector_expression'), None)
    if selector is None:
        return
    receiver, field = _selector_parts(selector, content_bytes)
    if field is None:
        return
    line = _get_line(node)

    # HTTP routes — verb (Gin/Echo/Chi) or HandleFunc/Handle (net/http, mux).
    # Leading-`/` first-arg guard keeps title-case verbs off ordinary getters.
    is_verb = field in _HTTP_VERB_FIELDS
    is_handler = field in _HTTP_HANDLER_FIELDS
    if is_verb or is_handler:
        path_arg = _first_string_arg(node, content_bytes)
        if path_arg and path_arg.startswith('/'):
            surfaces['http'].append({
                'type': 'route',
                'name': _handler_name(node, content_bytes),
                'path': path_arg,
                'methods': _HTTP_VERB_FIELDS[field] if is_verb else _chained_methods(node, content_bytes),
                'decorator': f'.{field}()',
                'file': file_path,
                'line': line,
            })
