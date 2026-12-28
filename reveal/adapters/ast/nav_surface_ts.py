"""Tree-sitter surface extraction for TypeScript/TSX/JavaScript/JSX — env vars, FS writes, HTTP routes, CLI, imports."""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set
from .nav_surface_common import SURFACE_KEYS, scan_file_with_grammar, string_literal_text, _get_text, _get_line, _add_once


from reveal.core import node_children as _children
from reveal.core import iter_tree, tree_root

_NET_PACKAGES: frozenset = frozenset({
    'axios', 'fetch', 'node-fetch', 'got', 'ky', 'undici', 'ws', 'http', 'https', 'net',
})

_DB_PACKAGES: frozenset = frozenset({
    'pg', 'mysql', 'mysql2', 'prisma', '@prisma/client', 'knex', 'typeorm', 'sequelize',
    'mongodb', 'mongoose', 'ioredis', 'redis', 'better-sqlite3', 'drizzle-orm',
})

_SDK_PACKAGES: frozenset = frozenset({
    '@anthropic-ai/sdk', 'openai', 'stripe', 'twilio', '@slack/web-api', '@sendgrid/mail',
})

_FS_WRITE_METHODS: frozenset = frozenset({
    'writeFile', 'writeFileSync', 'appendFile', 'appendFileSync', 'createWriteStream',
})

_FS_WRITE_GLOBAL: Dict[str, frozenset] = {
    'Bun': frozenset({'write'}),
    'Deno': frozenset({'writeTextFile', 'writeFile'}),
}

_HTTP_METHODS: frozenset = frozenset({'get', 'post', 'put', 'delete', 'patch', 'head', 'options', 'route', 'all'})

_SUBPROCESS_OBJECTS: frozenset = frozenset({'child_process', 'exec', 'spawn', 'execFile', 'fork'})
_SUBPROCESS_METHODS: frozenset = frozenset({'exec', 'spawn', 'execFile', 'fork', 'execSync', 'spawnSync'})
_SUBPROCESS_CALLEE_NAMES: frozenset = frozenset({'execa', 'execaSync', 'execaCommand'})

# Node built-in modules whose imports are tracked so destructured/aliased use
# (`import { spawn } from 'node:child_process'`, `import * as nfs from 'fs'`,
# `fs.promises.writeFile`) resolves the same as the literal `fs.` / `child_process.`.
_NODE_FS_MODULES: frozenset = frozenset({'fs', 'fs/promises'})
_NODE_SUBPROCESS_MODULES: frozenset = frozenset({'child_process'})

_CLI_METHODS: frozenset = frozenset({'command', 'option'})
# `.option()` is also jQuery UI's and many widgets' (BACK-3103): it is a CLI argument in a file that
# loads one of these, or on a receiver spelled as their docs spell it (a program passed in or re-exported).
_CLI_PACKAGES: frozenset = frozenset({
    'commander', '@commander-js/extra-typings', 'yargs', 'yargs/yargs', 'cac', 'sade', 'caporal', '@caporal/core',
    'vorpal', 'gluegun', 'commandpost',
})
_CLI_RECEIVERS: frozenset = frozenset({'yargs', 'commander', 'program', 'cli', 'argv'})

# BACK-785: mirrors BACK-786's Python mcp provenance fix — a bare `.tool()`
# call is not evidence of MCP registration on its own (many objects expose a
# `tool` method); it must resolve to an instance constructed from the
# official MCP TypeScript SDK's `McpServer`, tracked through import aliasing.
_MCP_PACKAGE_ROOTS: frozenset = frozenset({'@modelcontextprotocol/sdk'})
_MCP_CONSTRUCTORS: frozenset = frozenset({'McpServer'})
_MCP_METHODS: frozenset = frozenset({'tool', 'registerTool'})

# BACK-790: same discipline as BACK-785's MCP fix — an `obj.get()`/`.post()`/
# etc call is not evidence of an HTTP route on its own; `obj` must resolve to
# an Express app/router. CommonJS `require('express')` is out of scope, same
# precedent as the MCP collector (ESM import only).
_EXPRESS_PACKAGE: str = 'express'
_EXPRESS_INSTANCE_TYPES: frozenset = frozenset({'Application', 'Express', 'Router'})

_TS_KEYS = (*SURFACE_KEYS, 'mcp')


def scan_file_surface_ts(file_path: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse one TypeScript/TSX/JavaScript/JSX file and return categorised surface entries.

    BACK-631: plain JS/JSX share this scanner — the extraction below is generic
    tree-walking (env vars, HTTP routes, FS writes, ...) with no type-annotation
    dependency. js_ts_grammar() picks the grammar (JS takes JSX-aware 'tsx').
    """
    from reveal.registry import js_ts_grammar  # lazy, as it was
    return scan_file_with_grammar(file_path, js_ts_grammar(Path(file_path).suffix), 'TS/JS', _scan_tree, _TS_KEYS)


def _scan_tree(
    tree: Any,
    file_path: str,
    content_bytes: bytes,
) -> Dict[str, List[Dict[str, Any]]]:
    surfaces: Dict[str, List[Dict[str, Any]]] = {k: [] for k in _TS_KEYS}

    mcp_ctor_names = _collect_mcp_constructor_aliases(tree, content_bytes)
    mcp_instances = _collect_mcp_instances(tree, content_bytes, mcp_ctor_names)
    express_instances = _collect_express_instances(tree, content_bytes)
    node_bindings = _collect_node_builtin_bindings(tree, content_bytes)
    loads_cli = bool(_CLI_PACKAGES & _loaded_modules(tree, content_bytes))

    # Walk all nodes
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type

        if kind == 'import_statement':
            _process_import(node, file_path, content_bytes, surfaces)
        elif kind == 'call_expression':
            _process_require(node, file_path, content_bytes, surfaces)
            _process_call(node, file_path, content_bytes, surfaces, mcp_instances, express_instances,
                          node_bindings, loads_cli)
        elif kind in ('member_expression', 'subscript_expression'):
            _process_member(node, file_path, content_bytes, surfaces)

        for ch in reversed(_children(node)):
            stack.append(ch)

    return surfaces


def _loaded_modules(tree: Any, content_bytes: bytes) -> Set[str]:
    """Every module the file names in an `import` or a `require()`/`import()` call."""
    modules: Set[str] = set()
    for node in iter_tree(tree_root(tree)):
        module = None
        if node.type == 'import_statement':
            module = _get_import_source(node, content_bytes)
        elif node.type == 'call_expression':
            callee = node.child_by_field_name('function')
            if callee is not None and _get_text(callee, content_bytes) in ('require', 'import'):
                module = _get_call_first_arg_string(node, content_bytes)
        if module:
            modules.add(module)
    return modules


def _is_cli_call(obj: Optional[str], method: Optional[str], loads_cli: bool) -> bool:
    return method in _CLI_METHODS and (loads_cli or re.split(r'\W', obj or '', maxsplit=1)[0] in _CLI_RECEIVERS)


def _is_mcp_module(module: str) -> bool:
    return module in _MCP_PACKAGE_ROOTS or any(
        module.startswith(root + '/') for root in _MCP_PACKAGE_ROOTS
    )


def _get_import_clause_specifiers(node: Any, content_bytes: bytes) -> List[tuple]:
    """Return (imported_name, local_name) pairs for an import_statement's clause —
    named imports (`{ McpServer }`, `{ McpServer as Server2 }`) and default imports."""
    specifiers: List[tuple] = []
    for ch in _children(node):
        if ch.type != 'import_clause':
            continue
        for clause_ch in _children(ch):
            if clause_ch.type == 'named_imports':
                for spec in _children(clause_ch):
                    if spec.type != 'import_specifier':
                        continue
                    idents = [c for c in _children(spec) if c.type == 'identifier']
                    if len(idents) == 1:
                        name = _get_text(idents[0], content_bytes)
                        specifiers.append((name, name))
                    elif len(idents) == 2:
                        imported = _get_text(idents[0], content_bytes)
                        local = _get_text(idents[1], content_bytes)
                        specifiers.append((imported, local))
            elif clause_ch.type == 'identifier':
                specifiers.append(('default', _get_text(clause_ch, content_bytes)))
    return specifiers


def _collect_mcp_constructor_aliases(tree: Any, content_bytes: bytes) -> set:
    """Local names bound to the MCP SDK's `McpServer` export via import
    (alias-aware — `McpServer as Server2` resolves to `Server2`)."""
    aliases: set = set()
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        if node.type == 'import_statement':
            module = _get_import_source(node, content_bytes)
            if module and _is_mcp_module(module):
                for imported, local in _get_import_clause_specifiers(node, content_bytes):
                    if imported in _MCP_CONSTRUCTORS:
                        aliases.add(local)
        for ch in _children(node):
            stack.append(ch)
    return aliases


def _collect_mcp_instances(tree: Any, content_bytes: bytes, mcp_ctor_names: set) -> set:
    """Variable/parameter names bound to an `McpServer` — either a local
    constructed via `new McpServer(...)`, or a function/arrow-function
    parameter typed `: McpServer` (the dominant real-world shape: modular
    servers pass the instance into per-tool `register(server: McpServer)`
    functions rather than constructing it inline — see BACK-785 follow-up)."""
    instances: set = set()
    if not mcp_ctor_names:
        return instances
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind == 'variable_declarator':
            children = _children(node)
            if children and children[0].type == 'identifier':
                value = children[-1]
                if (
                    value.type == 'new_expression'
                    and any(
                        ch.type == 'identifier' and _get_text(ch, content_bytes) in mcp_ctor_names
                        for ch in _children(value)
                    )
                ):
                    instances.add(_get_text(children[0], content_bytes))
        elif kind in ('required_parameter', 'optional_parameter'):
            children = _children(node)
            if children and children[0].type == 'identifier':
                for ch in children:
                    if ch.type != 'type_annotation':
                        continue
                    if any(
                        tch.type == 'type_identifier'
                        and _get_text(tch, content_bytes) in mcp_ctor_names
                        for tch in _children(ch)
                    ):
                        instances.add(_get_text(children[0], content_bytes))
        for ch in _children(node):
            stack.append(ch)
    return instances


def _get_require_call_module(node: Any, content_bytes: bytes) -> Optional[str]:
    """`require('express')` → 'express'; None if `node` isn't a require call
    with a string-literal argument."""
    children = _children(node)
    if not children or children[0].type != 'identifier':
        return None
    if _get_text(children[0], content_bytes) != 'require':
        return None
    for ch in children[1:]:
        if ch.type != 'arguments':
            continue
        for arg in _children(ch):
            if arg.type == 'string':
                return string_literal_text(arg, content_bytes)
    return None


def _collect_express_import_names(tree: Any, content_bytes: bytes) -> tuple:
    """`(default_local_name, router_named_import_locals)` — covers ESM
    (`import express from 'express'`, `import { Router } from 'express'`)
    and CommonJS (`const express = require('express')`,
    `const { Router } = require('express')`), the still-dominant real-world
    shape (BACK-790 recall verification against expressjs/express's own
    examples/, which are 100% CommonJS, showed 100%→25% recall without this)."""
    default_name: Optional[str] = None
    router_names: set = set()
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind == 'import_statement':
            module = _get_import_source(node, content_bytes)
            if module == _EXPRESS_PACKAGE:
                for imported, local in _get_import_clause_specifiers(node, content_bytes):
                    if imported == 'default':
                        default_name = local
                    elif imported == 'Router':
                        router_names.add(local)
        elif kind == 'variable_declarator':
            children = _children(node)
            if children and children[-1].type == 'call_expression':
                if _get_require_call_module(children[-1], content_bytes) == _EXPRESS_PACKAGE:
                    target = children[0]
                    if target.type == 'identifier':
                        default_name = _get_text(target, content_bytes)
                    elif target.type == 'object_pattern':
                        for pch in _children(target):
                            if pch.type == 'shorthand_property_identifier_pattern':
                                if _get_text(pch, content_bytes) == 'Router':
                                    router_names.add('Router')
        for ch in _children(node):
            stack.append(ch)
    return default_name, router_names


def _is_express_constructor_call(call_node: Any, content_bytes: bytes, default_name: Optional[str], router_names: set) -> bool:
    """`express(...)` / `express.Router(...)` / a bare `Router(...)` bound to
    a named `Router` import from express."""
    children = _children(call_node)
    if not children:
        return False
    callee = children[0]
    ck = callee.type
    if _get_require_call_module(callee, content_bytes) == _EXPRESS_PACKAGE:  # require('express')()
        return True
    if ck == 'identifier':
        name = _get_text(callee, content_bytes)
        return name == default_name or name in router_names
    if ck == 'member_expression':
        parts = _children(callee)
        if len(parts) >= 2 and _get_require_call_module(parts[0], content_bytes) == _EXPRESS_PACKAGE:
            return _get_text(parts[-1], content_bytes) == 'Router'  # require('express').Router()
        if len(parts) >= 2 and parts[0].type == 'identifier':
            obj_name = _get_text(parts[0], content_bytes)
            prop_name = _get_text(parts[-1], content_bytes)
            return obj_name == default_name and prop_name == 'Router'
    return False


def _type_node_is_express_instance(type_node: Any, content_bytes: bytes) -> bool:
    """True if `type_node` (the value inside a `type_annotation`, e.g. the
    `Application` in `: Application` or the `express.Application` in
    `: express.Application`) names one of `_EXPRESS_INSTANCE_TYPES` — either
    a bare `type_identifier` or the rightmost segment of a qualified
    `nested_type_identifier` (BACK-831: `express.Application` is the
    dominant real-world shape once `express` is imported as a namespace
    rather than destructuring `Application` by name)."""
    kind = type_node.type
    if kind == 'type_identifier':
        return _get_text(type_node, content_bytes) in _EXPRESS_INSTANCE_TYPES
    if kind == 'nested_type_identifier':
        children = _children(type_node)
        return bool(children) and _type_node_is_express_instance(children[-1], content_bytes)
    return False


def _annotation_is_express_instance(type_annotation_node: Any, content_bytes: bytes) -> bool:
    """True if a `type_annotation` node's contained type resolves to an
    Express instance type."""
    return any(
        _type_node_is_express_instance(tch, content_bytes)
        for tch in _children(type_annotation_node)
    )


def _destructured_express_names(param_node: Any, content_bytes: bytes) -> set:
    """BACK-831: a destructured parameter with an inline object-type
    annotation — `({ app }: { app: express.Application }) => ...` — binds
    `app` to the Express instance, but the type lives on a
    `property_signature` inside the annotation's `object_type`, one level
    removed from the identifier itself (unlike the plain `(app: Application)`
    shape). Match each destructured property name against its sibling
    `property_signature`'s type and return the bound local names whose type
    resolves to an Express instance."""
    names: set = set()
    children = _children(param_node)
    if not children or children[0].type != 'object_pattern':
        return names
    pattern_node = children[0]
    annotation_node = next(
        (ch for ch in children if ch.type == 'type_annotation'), None
    )
    if annotation_node is None:
        return names
    object_type_node = next(
        (ch for ch in _children(annotation_node) if ch.type == 'object_type'), None
    )
    if object_type_node is None:
        return names

    # property name -> its declared type (property_signature's type_annotation)
    declared_types: Dict[str, Any] = {}
    for prop in _children(object_type_node):
        if prop.type != 'property_signature':
            continue
        prop_children = _children(prop)
        if not prop_children or prop_children[0].type != 'property_identifier':
            continue
        prop_name = _get_text(prop_children[0], content_bytes)
        prop_annotation = next(
            (pch for pch in prop_children if pch.type == 'type_annotation'), None
        )
        if prop_annotation is not None:
            declared_types[prop_name] = prop_annotation

    for pch in _children(pattern_node):
        pk = pch.type
        if pk == 'shorthand_property_identifier_pattern':
            # `{ app }` — bound local name is the same as the property name
            source_name = local_name = _get_text(pch, content_bytes)
        elif pk == 'pair_pattern':
            # `{ app: theApp }` — renamed binding
            pair_children = _children(pch)
            if len(pair_children) < 2 or pair_children[0].type != 'property_identifier':
                continue
            source_name = _get_text(pair_children[0], content_bytes)
            local_name = _get_text(pair_children[-1], content_bytes)
        else:
            continue
        prop_annotation = declared_types.get(source_name)
        if prop_annotation is not None and _annotation_is_express_instance(prop_annotation, content_bytes):
            names.add(local_name)
    return names


def _collect_express_instances(tree: Any, content_bytes: bytes) -> set:
    """Variable names bound to an Express app/router — `express()`,
    `express.Router()`, a bare `Router()` (named import, the dominant
    modular-router shape — see node-express-realworld-example-app) — plus
    function parameters typed `Application`/`Express`/`Router` (bare or
    `express.`-qualified), including destructured parameters with an inline
    object-type annotation (BACK-831)."""
    default_name, router_names = _collect_express_import_names(tree, content_bytes)
    instances: set = set()
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind in ('variable_declarator', 'assignment_expression'):
            children = _children(node)
            # `const app = ...`, `app = ...` and `this.app = ...`; a route call names the same text before its verb
            if children and children[0].type in ('identifier', 'member_expression'):
                value = children[-1]
                if value.type == 'call_expression' and _is_express_constructor_call(
                    value, content_bytes, default_name, router_names
                ):
                    instances.add(_get_text(children[0], content_bytes))
        elif kind in ('required_parameter', 'optional_parameter'):
            children = _children(node)
            if children and children[0].type == 'identifier':
                for ch in children:
                    if ch.type != 'type_annotation':
                        continue
                    if _annotation_is_express_instance(ch, content_bytes):
                        instances.add(_get_text(children[0], content_bytes))
            else:
                instances |= _destructured_express_names(node, content_bytes)
        for ch in _children(node):
            stack.append(ch)
    return instances


def _node_builtin_kind(module: Optional[str]) -> Optional[str]:
    """'fs' / 'subprocess' for a Node built-in module specifier (with or without
    the `node:` prefix), else None."""
    if not module:
        return None
    base = module[5:] if module.startswith('node:') else module
    if base in _NODE_FS_MODULES:
        return 'fs'
    if base in _NODE_SUBPROCESS_MODULES:
        return 'subprocess'
    return None


def _collect_node_builtin_bindings(tree: Any, content_bytes: bytes) -> Dict[str, tuple]:
    """`{local_name: (kind, imported_name)}` for names bound from `fs`,
    `fs/promises` or `child_process` -- ESM (default, namespace, named, aliased)
    and CommonJS `require`. `imported_name` is None when the whole module is
    bound (`import fs`, `import * as fs`, `const fs = require('fs')`), which is
    also how `promises` is treated (`fs.promises` is still the fs module)."""
    bindings: Dict[str, tuple] = {}
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        kind = node.type
        if kind == 'import_statement':
            mkind = _node_builtin_kind(_get_import_source(node, content_bytes))
            if mkind:
                for imported, local in _get_import_clause_specifiers(node, content_bytes):
                    bindings[local] = (mkind, None if imported in ('default', 'promises') else imported)
                for clause in _children(node):
                    if clause.type != 'import_clause':
                        continue
                    for ch in _children(clause):
                        if ch.type == 'namespace_import':
                            idents = [c for c in _children(ch) if c.type == 'identifier']
                            if idents:
                                bindings[_get_text(idents[-1], content_bytes)] = (mkind, None)
        elif kind == 'variable_declarator':
            children = _children(node)
            if children and children[-1].type == 'call_expression':
                mkind = _node_builtin_kind(_get_require_call_module(children[-1], content_bytes))
                target = children[0]
                if mkind and target.type == 'identifier':
                    bindings[_get_text(target, content_bytes)] = (mkind, None)
                elif mkind and target.type == 'object_pattern':
                    for pch in _children(target):
                        pkind = pch.type
                        if pkind == 'shorthand_property_identifier_pattern':
                            name = _get_text(pch, content_bytes)
                            bindings[name] = (mkind, name)
                        elif pkind == 'pair_pattern':
                            parts = [c for c in _children(pch)
                                     if c.type in ('property_identifier', 'identifier')]
                            if len(parts) == 2:
                                bindings[_get_text(parts[1], content_bytes)] = (
                                    mkind, _get_text(parts[0], content_bytes))
        for ch in _children(node):
            stack.append(ch)
    return bindings


def _resolve_builtin_call(obj: Optional[str], name: str, bindings: Dict[str, tuple]) -> Optional[tuple]:
    """`(kind, method)` when a call is `fs.*` / `child_process.*` (receiver bound
    to the module, or named literally `fs` / `child_process`) or a bare call of a
    destructured export (`spawn(...)`). Aliased method names resolve to the
    imported name. None otherwise."""
    if obj is None:
        bound = bindings.get(name)
        if bound and bound[1]:
            return bound[0], bound[1]
        return None
    receiver = obj[:-len('.promises')] if obj.endswith('.promises') else obj
    bound = bindings.get(receiver)
    if bound and bound[1] is None:
        return bound[0], name
    if receiver == 'fs':
        return 'fs', name
    if receiver == 'child_process':
        return 'subprocess', name
    return None


def _get_import_source(node, content_bytes: bytes) -> Optional[str]:
    """Extract the module path string from an import_statement node."""
    for ch in _children(node):
        if ch.type == 'string':
            return string_literal_text(ch, content_bytes)
    return None


def _process_import(
    node: Any,
    file_path: str,
    content_bytes: bytes,
    surfaces: Dict[str, List[Dict[str, Any]]],
) -> None:
    module = _get_import_source(node, content_bytes)
    if not module:
        return
    line = _get_line(node)
    _categorize_module(module, file_path, line, surfaces)


def _process_require(
    node: Any,
    file_path: str,
    content_bytes: bytes,
    surfaces: Dict[str, List[Dict[str, Any]]],
) -> None:
    """`const x = require('axios')` is an import of axios, as `import x from 'axios'` is (BACK-3057)."""
    module = _get_require_call_module(node, content_bytes)
    if module:
        _categorize_module(module, file_path, _get_line(node), surfaces)


def _categorize_module(
    module: str,
    file_path: str,
    line: int,
    surfaces: Dict[str, List[Dict[str, Any]]],
) -> None:
    if module.startswith('node:'):  # `node:http` is the built-in `http` (BACK-3057)
        module = module[5:]
    # Check exact match first (for scoped packages like @prisma/client)
    if module in _NET_PACKAGES:
        _add_once(surfaces['network'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})
        return
    if module in _DB_PACKAGES:
        _add_once(surfaces['db'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})
        return
    if module in _SDK_PACKAGES:
        _add_once(surfaces['sdk'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})
        return
    # Check root package name (strip scope for @org/pkg → check @org/pkg and pkg)
    root = module.split('/')[0]
    if root in _NET_PACKAGES:
        _add_once(surfaces['network'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})
    elif root in _DB_PACKAGES:
        _add_once(surfaces['db'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})
    elif root in _SDK_PACKAGES:
        _add_once(surfaces['sdk'], {'type': 'import', 'name': module, 'file': file_path, 'line': line})


def _callee_obj_is_call(node: Any) -> bool:
    """Return True if the callee object is itself a call_expression (e.g. request(app).get)."""
    children = _children(node)
    if not children:
        return False
    callee = children[0]
    if callee.type != 'member_expression':
        return False
    parts = _children(callee)
    return bool(parts) and parts[0].type == 'call_expression'


def _get_callee_parts(node: Any, content_bytes: bytes):
    """For a call_expression node, return (obj, method) or (None, callee_name)."""
    children = _children(node)
    if not children:
        return None, None
    callee = children[0]
    if callee.type == 'member_expression':
        parts = _children(callee)
        if len(parts) >= 3:
            obj = _get_text(parts[0], content_bytes)
            method = _get_text(parts[-1], content_bytes)
            return obj, method
    elif callee.type == 'identifier':
        return None, _get_text(callee, content_bytes)
    return None, None


def _get_call_first_arg_string(node: Any, content_bytes: bytes) -> Optional[str]:
    """Extract first string argument from a call_expression."""
    children = _children(node)
    for ch in children:
        if ch.type == 'arguments':
            arg_children = [c for c in _children(ch) if c.type not in ('(', ')', ',')]
            if arg_children:
                first = arg_children[0]
                if first.type == 'string':
                    return string_literal_text(first, content_bytes)
                return _get_text(first, content_bytes).strip("'\"`")
    return None


def _express_methods(node: Any, method: str, content_bytes: bytes) -> str:
    """The verbs an Express route answers, as every scanner spells them (BACK-3223): ``app.all`` is ``ANY``, and
    ``app.route('/r').get(h).post(h)`` names its verbs in the calls chained to it."""
    if method != 'route':
        return 'ANY' if method == 'all' else method.upper()
    verbs: List[str] = []
    member = node.parent
    while member is not None and member.type == 'member_expression' and member.parent is not None \
            and member.parent.type == 'call_expression':
        name = _get_text(_children(member)[-1], content_bytes)
        if name in _HTTP_METHODS and name != 'route':
            verbs.append('ANY' if name == 'all' else name.upper())
        member = member.parent.parent
    return 'ANY' if 'ANY' in verbs or not verbs else '|'.join(dict.fromkeys(verbs))


def _process_call(
    node: Any,
    file_path: str,
    content_bytes: bytes,
    surfaces: Dict[str, List[Dict[str, Any]]],
    mcp_instances: set,
    express_instances: set,
    node_bindings: Optional[Dict[str, tuple]] = None,
    loads_cli: bool = False,
) -> None:
    line = _get_line(node)
    obj, method = _get_callee_parts(node, content_bytes)

    if obj is None and method is None:
        return

    # Node built-ins (fs writes, child_process): resolved through import bindings
    # so `spawn(...)`, `fsp.writeFile(...)` and `fs.promises.writeFile(...)` match.
    resolved = _resolve_builtin_call(obj, method, node_bindings or {}) if method else None
    if resolved:
        mkind, fname = resolved
        if mkind == 'subprocess' and fname in _SUBPROCESS_METHODS:
            _add_once(surfaces['subprocess'], {
                'type': 'subprocess', 'name': f'child_process.{fname}', 'file': file_path, 'line': line,
            })
            return
        if mkind == 'fs' and fname in _FS_WRITE_METHODS:
            _add_once(surfaces['fs'], {
                'type': 'fs_write', 'name': f'fs.{fname}', 'file': file_path, 'line': line,
            })
            return

    # standalone call: execa(...), fetch(...), etc.
    if obj is None and method is not None:
        if method in _SUBPROCESS_CALLEE_NAMES:
            _add_once(surfaces['subprocess'], {
                'type': 'subprocess', 'name': method, 'file': file_path, 'line': line,
            })
        elif method == 'fetch':
            _add_once(surfaces['network'], {
                'type': 'call', 'name': 'fetch', 'file': file_path, 'line': line,
            })
        return

    # obj.method(...) forms
    if method is None:
        return

    # subprocess: child_process.exec/spawn/execFile/fork
    if obj == 'child_process' and method in _SUBPROCESS_METHODS:
        _add_once(surfaces['subprocess'], {
            'type': 'subprocess', 'name': f'child_process.{method}', 'file': file_path, 'line': line,
        })
        return

    # fs writes: fs.writeFile, fs.appendFile, fs.createWriteStream
    if obj == 'fs' and method in _FS_WRITE_METHODS:
        _add_once(surfaces['fs'], {
            'type': 'fs_write', 'name': f'fs.{method}', 'file': file_path, 'line': line,
        })
        return

    # Bun.write / Deno.writeTextFile / Deno.writeFile
    if obj in _FS_WRITE_GLOBAL and method in _FS_WRITE_GLOBAL[obj]:
        _add_once(surfaces['fs'], {
            'type': 'fs_write', 'name': f'{obj}.{method}', 'file': file_path, 'line': line,
        })
        return

    # HTTP routes: app.get/post/put/delete/patch, router.get/post/...
    # Exclude supertest-style `request(app).get(...)` — obj_node is a call_expression, not an identifier
    # BACK-790: obj must resolve to an Express app/router, not just any
    # object exposing a same-named method.
    if method in _HTTP_METHODS and not _callee_obj_is_call(node) and obj in express_instances:
        path_arg = _get_call_first_arg_string(node, content_bytes)
        if path_arg and path_arg.startswith('/'):
            _add_once(surfaces['http'], {
                'type': 'route',
                'name': f'{obj}.{method}',
                'path': path_arg,
                'methods': _express_methods(node, method, content_bytes),
                'file': file_path,
                'line': line,
            })
            return

    # MCP tool registration: server.tool(name, schema, handler) (legacy v1 API)
    # or server.registerTool(name, config, handler) (current v2 API) — only
    # when `server` was constructed from the MCP SDK's McpServer (see BACK-785).
    if method in _MCP_METHODS and obj in mcp_instances:
        arg = _get_call_first_arg_string(node, content_bytes)
        _add_once(surfaces['mcp'], {
            'type': 'tool',
            'name': arg or '?',
            'expr': f'{obj}.{method}',
            'file': file_path,
            'line': line,
        })
        return

    # CLI: yargs.command / commander.command / yargs.option / commander.option
    if _is_cli_call(obj, method, loads_cli):
        arg = _get_call_first_arg_string(node, content_bytes)
        _add_once(surfaces['cli'], {
            'type': 'command' if method == 'command' else 'option',
            'name': arg or '?',
            'expr': f'{obj}.{method}',
            'file': file_path,
            'line': line,
        })
        return


# Objects whose properties are environment variables: Node's `process.env` and Vite's
# `import.meta.env`. An explicit allowlist, matched on the object's exact text, so a local
# named `env` or `meta.env` is never read as the environment (BACK-1349).
_ENV_BASES = frozenset({'process.env', 'import.meta.env'})


def _is_callee(node: Any) -> bool:
    """`process.env.hasOwnProperty` in `process.env.hasOwnProperty(k)`: a
    method of the env object, not a variable -- env values are strings, never
    called (BACK-1406)."""
    parent = node.parent
    if parent is None or parent.type != 'call_expression':
        return False
    kids = _children(parent)
    return bool(kids) and kids[0].start_byte == node.start_byte \
        and kids[0].end_byte == node.end_byte


def _process_member(
    node: Any,
    file_path: str,
    content_bytes: bytes,
    surfaces: Dict[str, List[Dict[str, Any]]],
) -> None:
    """Detect `<env base>.VAR_NAME` and `<env base>['VAR_NAME']` accesses (see _ENV_BASES)."""
    line = _get_line(node)

    if node.type == 'member_expression':
        # process.env.VAR_NAME → member_expression(member_expression(process, env), VAR_NAME)
        children = _children(node)
        if len(children) >= 3:
            obj_node = children[0]
            prop_node = children[-1]
            if obj_node.type == 'member_expression':
                obj_text = _get_text(obj_node, content_bytes)
                if obj_text in _ENV_BASES and not _is_callee(node):
                    var_name = _get_text(prop_node, content_bytes)
                    _add_once(surfaces['env'], {
                        'type': 'env_var', 'name': var_name,
                        'expr': obj_text, 'file': file_path, 'line': line,
                    })

    elif node.type == 'subscript_expression':
        # process.env['VAR_NAME'], import.meta.env['VAR_NAME']
        children = _children(node)
        if len(children) >= 2:
            obj_node = children[0]
            if obj_node.type == 'member_expression':
                obj_text = _get_text(obj_node, content_bytes)
                if obj_text in _ENV_BASES:
                    # find string child
                    for ch in children[1:]:
                        if ch.type == 'string':
                            _add_once(surfaces['env'], {
                                'type': 'env_var', 'name': string_literal_text(ch, content_bytes),
                                'expr': obj_text, 'file': file_path, 'line': line,
                            })
                            return
