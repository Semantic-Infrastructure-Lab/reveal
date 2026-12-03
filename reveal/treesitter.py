"""Tree-sitter based analyzer for multi-language support."""

import bisect
import functools
import hashlib
import logging
import os
import re
import threading
from collections import OrderedDict
from typing import Dict, List, Any, Optional, Set, Tuple
from .base import FileAnalyzer
from .reveal_types import StructureItem
from .core.callees import callee_name_from_node, extract_by_kind, is_misparsed_call, one_line_callee, CHAIN_FULL
from .complexity import (
    calculate_complexity_and_depth,
    is_nesting,
    is_decision,
)
from .core import disk_cache
from .core import suppress_treesitter_warnings
from .core import node_children as _children
from .core import node_next_sibling as _next_sibling
from .core import node_prev_sibling as _prev_sibling
from .core import iter_tree as _iter_tree
from .core.treesitter_compat import _zero_arg, first_error_position, tree_has_recovery_artifacts, zero_arg_getter
from .core import tree_root
from .core.node_taxonomy import (
    DEF_NODES as _DEF_NODES,
    CLASS_NODES as _CLASS_NODES,
    STRUCT_NODES as _STRUCT_NODES,
    IMPORT_NODES as _IMPORT_NODES,
    BODY_DEFINED_NODES as _BODY_DEFINED_NODES,
)

# Suppress tree-sitter deprecation warnings (centralized in core module)
suppress_treesitter_warnings()

from .core.treesitter_parse import get_tree  # noqa: E402

logger = logging.getLogger(__name__)

# BACK-979: dedup state for the parse-failed warning below, kept module-level (not
# per-instance) so a directory scan touching hundreds of files in an offline
# language only warns once per language, not once per file. The not-yet-downloaded
# warning is the seam's (core/treesitter_parse.get_parser).
_warned_failed_languages: Set[str] = set()

# Per-thread cache: (path_str, mtime_ns) -> {'tree': ..., 'node_cache': ...}
# Eliminates redundant parses when multiple rules/callers analyze the same
# unchanged file (e.g. extract_imports + extract_symbols + extract_exports
# for the same .py file during `reveal --check`).
#
# Thread-local, not a single module-level dict (BACK-1136): tree-sitter's
# Tree/Node objects are pyo3 types that are not Send — touching, overwriting,
# or garbage-collecting one from a different OS thread than created it panics
# or raises an unraisable RuntimeError in the Rust extension. reveal-mcp
# dispatches each tool call onto its own anyio worker thread, so a single
# shared cache is genuinely accessed by multiple real OS threads. A
# threading.local() cache means no thread ever touches — or drops — another
# thread's Tree/Node objects; each worker thread simply builds and keeps its
# own cache. Cache-sharing across threads is lost, but the intra-thread reuse
# this cache exists for (CLI's single-threaded multi-analyzer case) is
# unaffected.
#
# Bounded LRU per thread: directory scans (stats://, overview) visit each
# file once so the cache provides no hit benefit while growing to hold every
# file's parse tree and node cache in memory indefinitely. 128 entries covers
# all realistic single-file multi-adapter patterns without unbounded growth.
_MAX_PARSE_CACHE = 128
_parse_cache_local = threading.local()


def _get_parse_cache() -> "OrderedDict[Tuple[str, int, int], Dict[str, Any]]":
    """Return this thread's parse cache, creating it on first use."""
    cache = getattr(_parse_cache_local, 'cache', None)
    if cache is None:
        cache = OrderedDict()
        _parse_cache_local.cache = cache
    return cache


# Cross-invocation disk cache (BACK-535) for the built structure dict
# (imports/functions/classes/structs, pre-slicing). `_parse_cache` above only
# saves the tree-sitter parse within one process; the structure walk itself
# (extraction + complexity + callers-index) is redone from cold every CLI
# invocation. Keyed per-file on (path, mtime_ns, size, language) so one edited
# file invalidates one entry, unlike I002's whole-tree import-graph cache.
_STRUCTURE_CACHE_NAMESPACE = "structure"
# get_outline()'s cheaper build (BACK-1560) under its own namespace, so it can never
# be served as a full structure. A full entry answers an outline lookup, not vice versa.
_OUTLINE_CACHE_NAMESPACE = "structure-outline"
# BACK-1890: the call-site layer rides in the full structure entry under this key (never in the
# outline namespace, so an outline can not satisfy a full request). It is private to this module:
# _get_or_build_structure strips it from what it returns, so no get_structure() override sees it.
_CALL_SITE_LAYER_KEY = "_call_site_layer"
# BACK-2714: the lines of each function's calls (``function_call_lines``) ride in the full structure entry
# under this key, private like the call-site layer: never in what _get_or_build_structure returns, never in
# path-read JSON. A full entry stored without it predates the table and is a miss.
_FUNCTION_CALL_LINES_KEY = "_function_call_lines"

# One entry per source file (unlike I002's one-entry-per-project-root), so
# disk_cache's default 64-entry-per-namespace prune cap would thrash on any
# real repo — every file evicted before it's ever reused. Override with
# REVEAL_STRUCTURE_CACHE_MAX_FILES for monorepos past this ceiling.
_DEFAULT_STRUCTURE_CACHE_MAX_FILES = 100_000


def _structure_cache_max_files() -> int:
    """Read the structure-cache entry cap, honoring REVEAL_STRUCTURE_CACHE_MAX_FILES."""
    raw = os.environ.get('REVEAL_STRUCTURE_CACHE_MAX_FILES')
    if raw is None:
        return _DEFAULT_STRUCTURE_CACHE_MAX_FILES
    try:
        return int(raw)
    except ValueError:
        logger.debug("Invalid REVEAL_STRUCTURE_CACHE_MAX_FILES=%r, using default", raw)
        return _DEFAULT_STRUCTURE_CACHE_MAX_FILES


# =============================================================================
# TREE-SITTER NODE TYPE CONSTANTS
# =============================================================================
# BACK-814: FUNCTION_NODE_TYPES/CLASS_NODE_TYPES/STRUCT_NODE_TYPES/
# IMPORT_NODE_TYPES/ELEMENT_TYPE_MAP are derived from node_taxonomy.py's
# DEF_NODES/CLASS_NODES/STRUCT_NODES/IMPORT_NODES -- the single source of truth
# for "which tree-sitter node kinds mean X across every supported grammar"
# (see that module's docstring for the BACK-427/430/431/478 history this
# consolidates). Per-node-kind provenance/corpus comments live there too.
#
# node_taxonomy lives in reveal.core (BACK-911), which has no dependency on
# analyzers or adapters, so importing it at the top of this file is safe and
# does not pull the adapters package into the analyzer import graph (BACK-1359).
# It used to be imported from reveal.adapters.ast, which forced a module-end
# deferred import and made `import reveal.treesitter` load every adapter.
#
# MAINTENANCE: to add new language support, edit node_taxonomy.py's families,
# not tuples here.
# =============================================================================

# arrow_function is deliberately excluded: JS-family arrow functions are
# extracted via a dedicated path (_extract_arrow_functions/file_handler.py),
# not this generic node-kind scan, to avoid double-extracting every nested
# callback arrow expression as a false top-level function.
FUNCTION_NODE_TYPES = tuple(_DEF_NODES - {'arrow_function'})
CLASS_NODE_TYPES = tuple(_CLASS_NODES)
STRUCT_NODE_TYPES = tuple(_STRUCT_NODES)
IMPORT_NODE_TYPES = tuple(_IMPORT_NODES)

# Mapping from element type to node types (for element extraction)
ELEMENT_TYPE_MAP = {
    'function': FUNCTION_NODE_TYPES,
    'class': CLASS_NODE_TYPES,
    'struct': STRUCT_NODE_TYPES,
}

# Node types for call expression extraction (call graph)
CALL_NODE_TYPES = {
    'call',                    # Python
    'call_expression',         # JS, TS, Go, Rust, C, C++, Kotlin
    'function_call_expression', # PHP
    'member_call_expression',  # PHP $obj->method()
    'object_creation_expression', # PHP new ClassName()
    # PHP `self::method()` / `parent::method()` / `static::method()` /
    # `ClassName::method()` (static/scoped calls) parse to a DISTINCT node
    # kind, 'scoped_call_expression', not a variant of member_call_expression
    # or function_call_expression — entirely absent from CALL_NODE_TYPES
    # meant calls:// silently returned zero callers/callees for the whole
    # class of PHP static-method calls (BACK-736, found via a pre-flight
    # grammar dump before building the calls-recall-oracle PHP measurement,
    # same discovery method as BACK-734/BACK-735). Real-world impact is
    # large: self::/parent::/static:: calls are the dominant idiom for
    # calling sibling static helpers, parent-class overrides, and late
    # static binding in any PHP OOP codebase (WordPress, Laravel, etc).
    # See core/callees/php.py:scoped_call (shared with nav).
    'scoped_call_expression',  # PHP self::/parent::/static::/Class::method()
    'method_call',             # Verilog (fallback grammar); Ruby and Rust calls are 'call' / 'call_expression'
    'invocation_expression',   # C#
    'function_call',           # Lua, Bash
    'method_invocation',       # Java
    # Rust macro invocations (`tracing::debug!(...)`, `println!(...)`,
    # `vec![...]`) are a distinct grammar node, NOT call_expression --
    # entirely invisible to --calls/--sideeffects/--boundary without this
    # (BACK-547 ninth loop, Rust sideeffects-recall-oracle: this was the
    # single dominant recall gap, since Rust logging is done almost
    # exclusively via macros, not calls). child(0) is the macro name
    # (identifier or scoped_identifier, e.g. "tracing::debug") followed by
    # a literal `!` token and a `token_tree` holding the args -- the
    # existing generic callee-extraction fallback (child(0) text) already
    # produces the right callee string with no further special-casing.
    'macro_invocation',         # Rust
    # Scala `new Foo(args)`/`new Foo[T](args)` is a DISTINCT grammar node,
    # 'instance_expression' -- NOT the same node kind as PHP/C#'s
    # 'object_creation_expression' above despite the identical source shape
    # (`new <Name>(...)`). Without this, every Scala constructor call was
    # entirely invisible to --calls/--sideeffects/--boundary (BACK-718/
    # BACK-720, Scala sideeffects-recall-oracle, fifteenth language): real
    # misses included `new File(...)`/`new FileOutputStream(...)`/
    # `new FileInputStream(...)` (java.io interop, GitBucket's dominant
    # non-JGit file-I/O idiom, 100+ corpus call sites) and `new HttpPost(...)`
    # (Apache HttpClient webhook delivery). See
    # core/callees/scala.py:instance for the shared callee-text
    # extraction (mirrors _extract_object_creation_callee's "new <Name>"
    # convention already established for PHP/C#, so the same taxonomy
    # pattern shape works unchanged).
    'instance_expression',      # Scala
    # Scala infix method calls: `a :: b`, `list map doubler`, `xs filterNot q`
    # — Scala lets any single-arg method be called without a dot/parens, and
    # operators ARE methods (`a + b` == `a.+(b)`). tree-sitter parses all of
    # these to 'infix_expression', a node kind absent from CALL_NODE_TYPES, so
    # every infix call was silently invisible to calls:// (BACK-746, twelfth
    # calls-recall language). Found via pre-flight grammar dump + a scalameta
    # oracle on GitBucket (96.64% -> 100% recall). See
    # core/callees/scala.py:infix (the `operator` field is the method name);
    # shared with the ast:// nav path.
    'infix_expression',         # Scala
    # Swift: any call with an explicit generic type argument — both a
    # generic function call (`identity<Int>(5)`) AND a generic type
    # initializer (`Array<Int>()`, `Dictionary<K, V>()`) — parses to a
    # DISTINCT node kind, 'constructor_expression', not call_expression
    # (found via pre-flight grammar dump before the Swift calls-recall-oracle
    # measurement, tenth language, BACK-730). Entirely absent from
    # CALL_NODE_TYPES meant calls:// silently returned zero callers/callees
    # for every generic call/initializer in a Swift file — a common shape in
    # any Swift codebase using generics (collections, generic helpers). See
    # core/callees/swift.py:constructor (shared with nav) for the
    # callee-text extraction — unlike Scala/PHP's "new <Name>" convention,
    # this node covers plain generic *function* calls too (not always
    # construction), so it emits the bare callee name with no "new" prefix.
    'constructor_expression',   # Swift
    # Zig builtins (`@import("std")`, `@This()`, `@intCast(x)`) on pack 1.25 (BACK-2540):
    # their own kind, child(0) the `builtin_identifier`. The legacy grammar reads them as
    # SuffixExpr calls (core/callees/zig.py), so both grammars count them.
    'builtin_function',         # Zig
    # C++ `new ClassName(args)` / `new NS::ClassName(args)` is a DISTINCT
    # node kind, 'new_expression', not PHP/C#'s 'object_creation_expression'
    # despite the identical source shape — found via a pre-flight grammar
    # dump for the 11th calls-recall-oracle candidate language, C++
    # (BACK-730). Entirely absent from CALL_NODE_TYPES meant calls://
    # silently returned zero callers/callees for every heap-allocated C++
    # constructor call. See nav_calls.py:_extract_cpp_new_callee for the
    # paired callee-text extraction (same "new <Name>" convention as
    # PHP/C#/Scala).
    'new_expression',           # C++
    # C++'S OTHER constructor-call syntax, direct-initialization
    # (`ClassName obj(args);`, `std::vector<int> v(10);`) has no
    # call-expression-family node at all — it parses to a `declaration`
    # holding an `init_declarator` whose 'value' field is a bare
    # `argument_list` (no wrapping call node), a DISTINCT shape from
    # copy-init (`Foo obj2 = Foo(3, 4);`, whose 'value' field is a real
    # `call_expression` and is already covered by the generic dispatch
    # above). Confirmed via a live grammar dump (BACK-744): the type name
    # lives on the *parent* `declaration` node's 'type' field, not on
    # `init_declarator` itself, so this entry alone doesn't visit a
    # meaningful callee node — `init_declarator` must ALSO be excluded
    # from every OTHER language's plain-assignment case
    # (`int y = 5;` / `int x;`), which the 'value'-is-argument_list check
    # in _callee_name_cpp_direct_init/_extract_cpp_direct_init_callee
    # handles by returning None for non-direct-init shapes. See
    # nav_calls.py:_extract_cpp_direct_init_callee for the paired ast://
    # nav extraction.
    'init_declarator',          # C++ direct-init: ClassName obj(args);
    # GDScript: any dotted method call -- `self.foo()`, `obj.method()`,
    # `Class.static()`/`Class.new()`, and every segment of a chained call
    # (`a.b().c()`) -- parses to a DISTINCT node kind, 'attribute_call', NOT
    # a variant of 'function_call' (GDScript's plain `foo()` node kind,
    # already covered above). Found via a pre-flight grammar dump before the
    # GDScript calls-recall-oracle measurement (BACK-730, seventeenth
    # language): entirely absent from CALL_NODE_TYPES meant calls:// silently
    # returned zero callers/callees for the single most common GDScript call
    # idiom -- `self.`-qualified calls and Godot's constructor convention
    # (`ClassName.new()`, since GDScript has no `new` keyword) are both this
    # shape. See core/callees/gdscript.py (CallSite decoder) for the shared callee-
    # text extraction; unlike every other dotted-call node in this table
    # (Java's method_invocation, Ruby's call, PHP's member_call_expression),
    # the receiver here is NOT a child/field of this node at all -- it's a
    # preceding SIBLING in the flat 'attribute' parent node, since
    # tree-sitter-gdscript models `a.b().c()` as one flat
    # (receiver, '.', segment, '.', segment, ...) list rather than nested
    # call-of-a-member-access the way Python/JS do.
    'attribute_call',           # GDScript `self.foo()` / `obj.method()` / `Class.new()`
    # Dart: tree-sitter-dart has NO dedicated call-expression node kind at
    # all -- a plain call, a receiver-qualified call, a cascade call, and a
    # null-safe (`?.`) call are all built from a flat sequence of SIBLINGS
    # (primary expression + zero or more 'selector' nodes), not a single
    # nested node the way every other language in this program is shaped.
    # `foo()` parses to identifier('foo') + selector(argument_part); a
    # qualified `obj.method()` parses to identifier('obj') +
    # selector(unconditional_assignable_selector: '.' identifier('method'))
    # + selector(argument_part) -- three siblings, no receiver/name FIELD
    # to read the way Java/Ruby's fix shape works. Found via a pre-flight
    # grammar dump before the Dart calls-recall-oracle measurement
    # (BACK-730, eighteenth and final language): entirely absent from
    # CALL_NODE_TYPES meant calls:// returned ZERO callers/callees for
    # EVERY Dart call site, not just a subset -- the single largest total
    # blind spot in this whole program (GDScript's attribute_call gap was
    # "only" the dominant idiom; Dart had no working call detection at
    # all). See core/callees/dart.py (CallSite decoder) for the shared sibling-walk
    # extraction (BACK-760).
    'argument_part',            # Dart: the `(args)` selector marking ANY call
    # Dart's OTHER call shape: a generic-typed constructor call with an
    # explicit or named constructor segment (`List<int>.from(...)`,
    # `Map<String, int>()`) parses to a DISTINCT node, 'constructor_invocation'
    # (child of 'postfix_expression'), where 'arguments' IS a direct child
    # -- structurally closer to every other language's call node than the
    # 'argument_part'-selector shape above. See
    # _callee_name_dart_flat_type_call.
    'constructor_invocation',   # Dart `List<int>.from(...)` / `Map<K, V>()`
    # Dart's THIRD flat-constructor-call shape: an explicitly `const`-
    # evaluated constructor call (`const Duration(milliseconds: 300)`,
    # `const EdgeInsets.all(8)`, `const Color(0xFFFFFFFF)`) -- ubiquitous
    # in Flutter code (compile-time-constant widget/value construction is
    # the recommended default whenever every argument is itself constant).
    # Parses to a DISTINCT node kind, 'const_object_expression', NOT a
    # variant of 'constructor_invocation' above despite the near-identical
    # flat shape (const_builtin, type_identifier, type_arguments?, '.',
    # identifier?, arguments) -- entirely absent from CALL_NODE_TYPES meant
    # every `const`-constructed value's constructor call was invisible to
    # calls://. Found via the Dart calls-recall-oracle measurement
    # (BACK-730, eighteenth and final language): AppFlowy's real corpus
    # dominant residual miss (`Duration`, `BoxShadow`, `CircleBorder`,
    # `Positioned` — every one of them a `const Foo(...)` construction).
    # See _callee_name_dart_flat_type_call (shared with
    # constructor_invocation above, same flat shape modulo the leading
    # 'const' token, which the extractor simply ignores).
    'const_object_expression',  # Dart `const Duration(milliseconds: 300)`
}

# Callee node types for attribute/member access (self.foo, obj.method, pkg.Func)
CALLEE_ATTRIBUTE_TYPES = {
    'attribute',             # Python: self.bar
    'member_expression',     # JS/TS: obj.method
    'field_expression',      # C/C++: obj.field
    'selector_expression',   # Go: pkg.Func
}

# Parent node types for hierarchical extraction (Class.method) are
# node_taxonomy.MEMBER_CONTAINER_NODES, resolved in reveal/element_resolve.py
# (BACK-1400). The hand-kept PARENT_NODE_TYPES copy that used to live here had
# already drifted: no enums/traits/protocols, and its first-parent-wins order
# made Rust `Foo.bar` stop at the fieldless `struct Foo` before `impl Foo`.

# Child node types for hierarchical extraction (methods within classes)
CHILD_NODE_TYPES = (
    'function_definition', 'function_declaration',
    'method_declaration', 'method_definition',
    'function_item',         # Rust
    'function_signature',    # Dart methods (wrapped in method_signature)
    'method',                # Ruby instance method (`def foo`)
    'singleton_method',      # Ruby class method (`def self.foo`) — BACK-451/477
)

# All element types for line-based extraction
ALL_ELEMENT_NODE_TYPES = (
    'function_definition', 'function_declaration', 'function_item',
    'method_declaration', 'method_definition',
    'class_definition', 'class_declaration',
    'struct_item', 'struct_specifier', 'struct_declaration',
    'anonymous_class',        # PHP anonymous class
    'function_signature',    # Dart signature, paired body via element_span
    'Decl',                  # Zig function; unnamed variable/import wrappers are skipped
    'constructor_definition',  # GDScript _init
    'method', 'singleton_method',  # Ruby instance/class methods
)


def _note_call(calls: List[str], lines_of: Dict[str, List[int]], name: str, line: int) -> None:
    """One call site seen by the call walk: a new callee joins ``calls`` (first-seen order), every
    site's line joins its callee's lines (BACK-2714)."""
    seen = lines_of.get(name)
    if seen is None:
        calls.append(name)
        lines_of[name] = [line]
    else:
        seen.append(line)


def _merge_call_lines(into: Optional[Dict[str, List[int]]], lines_of: Dict[str, List[int]]) -> None:
    """Add one walk's call lines to the caller's map, when the caller passed one."""
    if into is None:
        return
    for name, lines in lines_of.items():
        into.setdefault(name, []).extend(lines)


def build_callers_index(functions: List[StructureItem]) -> Dict[str, List[str]]:
    """Invert the callees map to produce a within-file callers index.

    Args:
        functions: List of function dicts with 'name' and 'calls' fields.

    Returns:
        Dict mapping function name → sorted list of names that call it (within this file).

    Example:
        [{'name': 'main', 'calls': ['parse', 'run']},
         {'name': 'run',  'calls': ['parse']}]
        → {'parse': ['main', 'run'], 'run': ['main']}
    """
    callers: Dict[str, List[str]] = {}
    for func in functions:
        for callee in func.get('calls', []):
            # Strip attribute prefix for local matching: "self.bar" → "bar"
            local_name = callee.split('.')[-1]
            callers.setdefault(local_name, [])
            if func['name'] not in callers[local_name]:
                callers[local_name].append(func['name'])
    return callers


# Node kinds used to pair a function/method's real name with its argument
# list (BACK-413) — shared between _get_node_name and _get_signature so both
# agree on which parameter_list is the actual signature vs. a receiver
# (Go) or which identifier is the name vs. a bare return type (C#).
#
# 'method_parameters' (Ruby) was missing entirely until the calls-recall-
# oracle Ruby measurement (BACK-730, sixth language): without it,
# `_name_via_param_adjacent` never matched any Ruby method, so naming fell
# through to `_name_via_identifier_kind`'s first-identifier-or-constant-kind
# scan — correct by coincidence for `def foo(x)`/`def self.foo(x)` (the
# method identifier is the only such child), but wrong for `def
# Class.method(x)` singleton methods qualified by a class CONSTANT rather
# than `self` (e.g. `def Report.add_report(...)`): the constant `Report`
# came first positionally and won, so the method was named "Report", not
# "add_report" — every call made from inside one had its caller
# misattributed to the bare class name (real corpus example: Report.rb's
# `add_report`/`remove_report`, both `def Report.xxx` singleton methods).
# 'private_property_identifier': JS/TS `#name()` methods had no name and were
# dropped from the outline (BACK-1410); the `#` is part of the real name.
_NAME_KINDS = ('identifier', 'name', 'constant', 'simple_identifier', 'property_identifier',
               'private_property_identifier', 'field_identifier')
_PARAM_LIST_KINDS = ('parameters', 'parameter_list', 'formal_parameters', 'method_parameters')
# Nodes that end a signature's text, for grammars that name no `body` field:
# a body (Kotlin's `function_body` holds `= expr` as well as a block) or a C++
# constructor's `: member(x), ...` initializer list.
_SIGNATURE_END_KINDS = (
    'function_body', 'block', 'compound_statement', 'statement_block', 'code_block',
    'field_initializer_list',
)


def _one_line_signature(text: str) -> str:
    """A parameter list that spans lines, on one line: the outline and the default
    view print `name` + signature on a single row, and a Rust `fn search(\n a,\n)`
    left only its closing `)` beside the line count (BACK-1655). A single-line
    signature is returned untouched."""
    if '\n' not in text:
        return text
    text = ' '.join(text.split())
    return re.sub(r',?\s*([)\]])', r'\1', re.sub(r'([(\[])\s+', r'\1', text))


def is_definition(node) -> bool:
    """Whether `node` defines what it names. Only a BODY_DEFINED_NODES kind can fail: a
    C/C++ struct, union, enum or class without a body is a mention (`struct Batch *b`,
    `enum Color c`) or a forward declaration (BACK-1627)."""
    return (_zero_arg(node, 'kind') not in _BODY_DEFINED_NODES
            or node.child_by_field_name('body') is not None)


# A `;` closing a definition's last line, then only blanks to the line's end (BACK-1630).
_TRAILING_SEMICOLON = re.compile(rb'[ \t]*(;)[ \t]*(?:\r?\n|$)')
def _last_row(node, content: bytes) -> int:
    """The last row `node` occupies. A comment node that swallows its newline ends on the
    next row: at column 0 (tree-sitter-rust's line comments), or after that row's
    indentation (the pre-1.25 Zig grammar's `doc_comment` inside a container). When only
    whitespace precedes the end on its row, that row is not the node's own."""
    start_row = _zero_arg(node, 'start_position').row
    end = _zero_arg(node, 'end_position')
    if end.row > start_row:
        end_byte = _zero_arg(node, 'end_byte')
        if not content[end_byte - end.column:end_byte].strip():
            return int(end.row - 1)
    return int(end.row)


# Attached to the declaration below as sibling nodes, not children (BACK-2836): Rust attributes,
# TS method decorators, Dart annotations and, in the pre-1.25 Zig grammar (the 1.8.1
# language-pack floor), `pub`.
_ATTACHED_SIBLING_KINDS = frozenset({'attribute_item', 'decorator', 'annotation', 'pub'})


def _node_before(node):
    """The node just before `node` in source order at its own level or, when `node` opens a
    wrapper that starts where it starts (Python's `block`, Ruby's `body_statement`, Dart's
    `method_signature`), the node before that wrapper. A comment above the first member of a
    Python or Ruby class is a sibling of the body, not of the member (BACK-2836)."""
    while node is not None:
        previous = _prev_sibling(node)
        if previous is not None:
            return previous
        parent = _zero_arg(node, 'parent')
        if parent is None or _zero_arg(parent, 'start_byte') != _zero_arg(node, 'start_byte'):
            return None
        node = parent
    return None

# Namespace declarations named by a `name` field that may be a qualified name (BACK-1636).
_NAMESPACE_KINDS = frozenset({
    'namespace_definition',                # PHP, C++
    'namespace_declaration', 'file_scoped_namespace_declaration',  # C#
})


def _recovered_trust(structure: Dict[str, Any]) -> Dict[str, Any]:
    """A recovered parse does not keep a clean parse's trust: an override's meta said
    tree_sitter_full at confidence 1.0 beside parse_recovered (BACK-1729). Lowered to the
    contract's tree_sitter_partial, at most 0.5 as jsonl reports a malformed file."""
    meta = (structure or {}).get('meta')
    if not structure.get('_has_errors') or not isinstance(meta, dict) \
            or meta.get('parse_mode') != 'tree_sitter_full':
        return structure
    confidence = meta.get('confidence')
    lowered = 0.5 if confidence is None else min(confidence, 0.5)
    return {**structure, 'meta': {**meta, 'parse_mode': 'tree_sitter_partial', 'confidence': lowered}}


class TreeSitterAnalyzer(FileAnalyzer):
    """Base class for tree-sitter based analyzers.

    Provides automatic extraction for ANY tree-sitter language!

    Subclass just needs to set:
        language (str): tree-sitter language name (e.g., 'python', 'rust', 'go')

    Everything else is automatic:
    - Structure extraction (imports, functions, classes, structs)
    - Element extraction (get specific function/class)
    - Line number tracking

    Usage:
        @register('.go', name='Go', icon='🔷')
        class GoAnalyzer(TreeSitterAnalyzer):
            language = 'go'
            # Done! Full support in 3 lines.
    """

    language: Optional[str] = None  # Set in subclass
    # BACK-1089: True when the language's imports are not (only) an import *node
    # kind* -- Ruby/Lua `require`, GDScript `preload`, Zig `@import` and CommonJS
    # `require` are calls, and Go's `import (...)` is one node for many imports --
    # so the node-kind pass below finds nothing or miscounts. Such analyzers ask
    # the imports:// extractor instead, keeping one extraction path per language.
    IMPORTS_VIA_EXTRACTOR: bool = False

    # Call-node kind -> name of the method that names it, for shapes that need this
    # analyzer's own walk (GDScript `attribute_call`, Dart `argument_part`). Subclasses
    # override; the base knows no language (BACK-1280).
    CALLEE_KIND_HOOKS: Dict[str, str] = {}

    # BACK-1409: declaration kinds beyond functions/classes/structs, as outline
    # category -> node kinds, built into the cached structure (BACK-1003). A
    # language adds a kind as data here, not with a get_structure override:
    # C# enums and properties, Dart mixins and Scala objects used to vanish
    # from the outline with no sign they were skipped. Every kind needs a name
    # _get_node_name can read; the BACK-530 invariant test then requires each
    # listed entry to be extractable by that name.
    DECLARATION_CATEGORIES: Dict[str, Tuple[str, ...]] = {'interfaces': ('interface_declaration',)}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Every subclass's own get_structure says when its parse was recovered (BACK-1589).

        The base get_structure sets `_has_errors` (BACK-1084), but an analyzer that
        overrides it never did: invalid JSON, YAML, TOML, HCL, GraphQL, Protobuf, Zig and
        Dockerfile printed a clean outline at confidence 1.0, the answer for a valid file.
        Wrapping the override here means a new format analyzer can't forget it. Checked
        only once the override has parsed the tree; one that answered from super()'s
        cached structure already carries the flag, and a parse just to ask would undo the
        cache hit (BACK-1558)."""
        super().__init_subclass__(**kwargs)
        own = cls.__dict__.get('get_structure')
        if own is None or getattr(own, '_discloses_recovery', False):
            return

        @functools.wraps(own)
        def get_structure(self: 'TreeSitterAnalyzer', *args: Any, **kw: Any) -> Dict[str, Any]:
            structure: Dict[str, Any] = own(self, *args, **kw)
            if (self._tree_parsed and not (structure or {}).get('_has_errors')
                    and self._has_recovery_artifacts()):
                structure = {**(structure or {}), '_has_errors': True}
            return _recovered_trust(structure)

        get_structure._discloses_recovery = True  # type: ignore[attr-defined]
        cls.get_structure = get_structure  # type: ignore[method-assign]

    def __init__(self, path: str):
        super().__init__(path)
        self._tree: Optional[Any] = None
        self._tree_parsed: bool = False  # tree is parsed lazily, see `tree` property
        self._node_cache: Optional[Dict[str, List[Any]]] = None  # None = unbuilt; {} = built but empty
        self._line_index: Optional[Tuple[List[int], List[int], List[Any]]] = None  # BACK-1866, see _non_code_index
        self._content_bytes: Optional[bytes] = None
        self._imports_failure: Optional[str] = None  # BACK-1852: set when the imports extractor raised
        # BACK-2138: the failure did not come from the content (the extractor's analysis is not cacheable)
        self._imports_uncacheable = False
        self.parse_error: Optional[str] = None  # BACK-979: set when _parse_tree()'s except branch fires
        self._outline_only: bool = False  # set only for the duration of get_outline()
        # BACK-1890: the call-site layer of the full structure entry this analyzer hit (None: miss)
        self._call_site_layer: Optional[Dict[str, Any]] = None
        # BACK-2714: definition line (str) -> function name -> callee -> sorted call lines, from the walk
        self._function_call_lines: Dict[str, Dict[str, Dict[str, List[int]]]] = {}

        # The parse-cache key: the stat FileAnalyzer took before it read the content, with the
        # size (a same-mtime edit that changes the size is a different file, BACK-2116). None
        # (no parse caching) when a subclass read the content some other way.
        stat = self._content_stat
        self._cache_key: Optional[Tuple[str, int, int]] = None if stat is None else (
            os.path.abspath(str(self.path)), stat.st_mtime_ns, stat.st_size)

    @property
    def tree(self) -> Optional[Any]:
        """Tree-sitter parse tree, parsed on first access.

        Deferred so that a `get_structure()` disk-cache hit (BACK-535) never
        pays the tree-sitter parse cost — the whole point of that cache.
        Anything needing the raw tree directly (import extractors, nav
        adapters, `extract_element`, etc.) still triggers a real parse
        transparently on first touch.
        """
        if not self._tree_parsed:
            self._tree_parsed = True
            if self.language:
                self._parse_tree()
        return self._tree

    @tree.setter
    def tree(self, value: Optional[Any]) -> None:
        self._tree = value
        self._tree_parsed = True

    def _parse_tree(self) -> None:
        """Parse file with tree-sitter.

        Uses a per-thread cache keyed by (path, mtime_ns, size) to avoid re-parsing
        the same unchanged file across multiple analyzer instances (e.g.
        extract_imports, extract_symbols, extract_exports all called on the
        same .py file during --check). See _get_parse_cache() for why this is
        thread-local rather than a single shared dict (BACK-1136).

        Note: Tree-sitter warnings are suppressed at module level via
        suppress_treesitter_warnings() call at top of file.
        """
        parse_cache = _get_parse_cache()
        key = self._cache_key
        cached = parse_cache.get(key) if key is not None else None
        if cached is not None and key is not None:
            # Move to end (most-recently-used) on hit
            parse_cache.move_to_end(key)
            self.tree = cached['tree']
            if 'node_cache' in cached:
                self._node_cache = cached['node_cache']
            return

        try:
            # self.content is '\n'.join(lines), which drops the file's final
            # newline. Grammars that end a statement at a newline (Dockerfile,
            # C preprocessor lines, Go) then report a MISSING token at EOF on a
            # perfectly clean file (BACK-1500). Parse what is on disk; appending
            # at the end moves no byte offset of the content before it.
            source = self.content + '\n' if getattr(self, '_ends_with_newline', False) else self.content
            self.tree = get_tree(self.language, source, filename=self.path)  # warns before a first-use grammar fetch (BACK-979)
        except Exception as e:  # boundary-ok: broad-except -- a grammar or parse failure is recorded in parse_error and warned once per language; structure degrades to empty
            self.parse_error = str(e)
            if self.language not in _warned_failed_languages:
                _warned_failed_languages.add(self.language)
                logger.warning(
                    "tree-sitter parse failed for %s (language=%r): %s — "
                    "structure extraction degrades to empty for this "
                    "language until resolved (see "
                    "INSTALL.md#network-requirements)",
                    self.path, self.language, e,
                )
            else:
                logger.debug("tree-sitter parse failed for %s: %s", self.path, e)
            self.tree = None

        if self.tree is not None and key is not None:
            parse_cache[key] = {'tree': self.tree}
            if len(parse_cache) > _MAX_PARSE_CACHE:
                parse_cache.popitem(last=False)  # evict least-recently-used

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract structure using tree-sitter.

        Args:
            **kwargs: Additional parameters (unused)

        Returns imports, functions, classes, structs, etc.
        Works for ANY tree-sitter language!
        """
        structure = self._get_or_build_structure()
        if not structure:
            return {}

        # Remove empty categories (and a False `_has_errors`). A new dict: the caller's
        # --head cut (slice_structure) replaces its lists, and the disk-cache hit behind
        # it is shared with later hits.
        return {k: v for k, v in structure.items() if v}

    def get_outline(self) -> Dict[str, Any]:
        """get_structure() without the per-function metrics, calls and imports.

        Runs the subclass's own get_structure() (Kotlin's interface split, Bash's
        variables, ... still apply) with _outline_only set, which makes
        _get_or_build_structure() build the cheap form. Functions keep name, line,
        line_end and decorators; imports and callers are omitted. A subclass that
        builds its structure without _get_or_build_structure() returns its full one.
        """
        self._outline_only = True
        try:
            return self.get_structure()
        finally:
            self._outline_only = False

    def _structure_fingerprint(self) -> Optional[str]:
        """Disk-cache key for this file's built structure, or None to skip caching.

        Bound to (path, mtime_ns, size, language) — any edit changes mtime_ns
        (and usually size), and language guards against reusing an entry if a
        path were ever analyzed under a different grammar. The stat is the one
        taken before the content was read (``_content_stat``), so an edit that
        lands after the read cannot file this content under the edited file's
        key (BACK-2116). Returns None (skip cache) when there is no such stat.
        """
        st = self._content_stat
        if st is None:
            return None
        path_str = os.path.abspath(str(self.path))
        hasher = hashlib.sha256()
        hasher.update(path_str.encode("utf-8", "replace"))
        hasher.update(b"\x00")
        hasher.update(str(st.st_mtime_ns).encode("ascii"))
        hasher.update(b"\x00")
        hasher.update(str(st.st_size).encode("ascii"))
        hasher.update(b"\x00")
        hasher.update(str(self.language).encode("utf-8", "replace"))
        return hasher.hexdigest()

    def call_site_form(self) -> str:
        """The content form a stored call-site layer was built from (BACK-1890, BACK-1914 note 2).

        ``module_call_sites`` walks the tree parsed from ``content`` plus the file's final newline
        (``_parse_tree``) and slices text from ``content``, which has lost that newline. A layer is
        served only to a consumer asking for the form it was built from, so a future consumer of the
        canonical form can not be handed rows computed from this one."""
        ends = "eof-lf" if getattr(self, '_ends_with_newline', False) else "no-eof-lf"
        return f"analyzer-content/{ends}"

    def load_call_site_layer(self, form: str) -> Optional[Dict[str, Any]]:
        """The call-site layer of this file's FULL structure entry, or None (other form, miss).

        Only meaningful after get_structure(): the layer is read with the entry. A layer built from a
        different content form than ``form`` is a miss."""
        layer = self._call_site_layer
        if layer is None or layer.get('form') != form:
            return None
        return layer

    def store_call_site_layer(self, form: str, layer: Dict[str, Any]) -> None:
        """Add ``layer`` to this file's stored full structure entry (same key, one entry per file).

        The entry is read back from disk, not rebuilt from memory: only a FULL entry the structure
        cache actually stored is extended, so an outline-only build (it lives in the outline
        namespace), an uncacheable build (BACK-2138), an evicted entry or a disabled cache stores
        nothing here. A build that recorded a parse
        failure (``parse_error``) is never stored: the failure is not a property of the content."""
        fingerprint = self._structure_fingerprint()
        if fingerprint is None or self._imports_uncacheable or self.parse_error is not None:
            return
        entry = disk_cache.get(_STRUCTURE_CACHE_NAMESPACE, fingerprint)
        if not isinstance(entry, dict):
            return
        existing = entry.get(_CALL_SITE_LAYER_KEY)
        if isinstance(existing, dict) and existing.get('form') == form:
            return
        disk_cache.put(_STRUCTURE_CACHE_NAMESPACE, fingerprint,
                       {**entry, _CALL_SITE_LAYER_KEY: {**layer, 'form': form}},
                       max_entries=_structure_cache_max_files())

    def _read_structure_entry(self, fingerprint: str, namespaces: List[str]) -> Optional[Dict[str, Any]]:
        """The first stored entry among ``namespaces`` without its private keys: a full entry's hit
        keeps its call-site layer (``load_call_site_layer``) and its call-line table
        (``function_call_lines``) on the analyzer. A full entry without the table was stored before
        call lines were recorded and is a miss (BACK-2714). None on a miss."""
        for namespace in namespaces:
            cached = disk_cache.get(namespace, fingerprint)
            if cached is None:
                continue
            if namespace == _STRUCTURE_CACHE_NAMESPACE:
                if not isinstance(cached.get(_FUNCTION_CALL_LINES_KEY), dict):
                    continue
                self._function_call_lines = cached[_FUNCTION_CALL_LINES_KEY]
                if _CALL_SITE_LAYER_KEY in cached:
                    self._call_site_layer = cached[_CALL_SITE_LAYER_KEY]
            return {k: v for k, v in cached.items() if k not in (_CALL_SITE_LAYER_KEY, _FUNCTION_CALL_LINES_KEY)}
        return None

    def function_call_lines(self) -> Dict[str, Dict[str, Dict[str, List[int]]]]:
        """The lines of each function's calls, from the last full build or full-entry hit (BACK-2714):
        ``{str(definition line): {function name: {callee: sorted call lines}}}``. A function is
        identified by its name and definition line, as JSX references are: two same-named functions on
        one line share one entry."""
        return self._function_call_lines

    def _record_call_lines(self, name: str, line: int, lines_by_callee: Dict[str, List[int]]) -> None:
        """File one function's call lines (every call node's start line, per callee) in the table.
        A function that calls nothing files nothing."""
        if not lines_by_callee:
            return
        entry = self._function_call_lines.setdefault(str(line), {}).setdefault(name, {})
        for callee, lines in lines_by_callee.items():
            entry[callee] = sorted({*entry.get(callee, ()), *lines})

    def _get_or_build_structure(self) -> Dict[str, Any]:
        """Return the unsliced structure dict, from disk cache when possible.

        The fingerprint/cache lookup happens before `self.tree` is touched
        anywhere below — `tree` parses lazily on first access, so a cache hit
        here means the file is never even parsed, not just not re-extracted.

        Under get_outline() (_outline_only) a full entry is used if present,
        else the outline entry; a build skips imports, metrics and callers and
        is stored only as an outline.
        """
        fingerprint = self._structure_fingerprint()
        namespaces = [_STRUCTURE_CACHE_NAMESPACE]
        if self._outline_only:
            namespaces.append(_OUTLINE_CACHE_NAMESPACE)
        if fingerprint is not None:
            cached = self._read_structure_entry(fingerprint, namespaces)
            if cached is not None:
                return cached

        if not self.tree:  # first access here triggers the actual parse
            return {}

        self._function_call_lines = {}
        structure: Dict[str, Any] = {}
        self._add_imports(structure)
        functions = self._extract_functions()
        if not self._outline_only:
            callers_index = build_callers_index(functions)
            for func in functions:
                func['called_by'] = callers_index.get(func['name'], [])
        structure['functions'] = functions
        structure['classes'] = self._extract_classes()
        structure['structs'] = self._extract_structs()
        # BACK-1003: interfaces used to be extracted outside this cached dict
        # (C#/Java/PHP each re-walked the tree for 'interface_declaration' on
        # every get_structure() call, uncached, even on a disk-cache hit for
        # everything else here). Folding it in means it's built once and
        # cached like every other category. BACK-1409 generalized it to every
        # DECLARATION_CATEGORIES entry.
        for category, kinds in self.DECLARATION_CATEGORIES.items():
            entries = sorted((entry for kind in kinds for entry in self._extract_declarations(kind)),
                             key=lambda entry: entry['line'])
            if entries:
                structure[category] = entries

        # BACK-1084: tree-sitter's error-tolerant parser still fabricates
        # plausible-looking structure from a plain syntax error (e.g. a
        # function with a garbled signature) rather than signaling failure,
        # so a caller has no way to tell confident structure from a guess
        # recovered around an ERROR node. Additive, `_`-prefixed key --
        # TypedStructure.from_analyzer_output already skips `_`-prefixed
        # keys (reveal/structure.py), so this can't be mistaken for a real
        # element category by anything already consuming this dict.
        # BACK-1558: computed here and cached with the structure, not in
        # get_structure() -- reading self.tree there parsed every file on a hit.
        structure['_has_errors'] = self._has_recovery_artifacts()
        if not self._outline_only:
            structure['_dropped_function_values'] = self._dropped_function_values()

        # A failure the file's content did not cause (BACK-2136) leaves the stat key unchanged, so
        # the structure built around it is returned and disclosed but not stored (BACK-2138).
        if fingerprint is not None and not self._imports_uncacheable:
            stored = structure if self._outline_only else {**structure,
                                                           _FUNCTION_CALL_LINES_KEY: self._function_call_lines}
            disk_cache.put(namespaces[-1], fingerprint, stored,
                           max_entries=_structure_cache_max_files())
        return structure

    def _add_imports(self, structure: Dict[str, Any]) -> None:
        """A full build lists the imports and says so when the extractor could not (BACK-1852)."""
        if self._outline_only:
            return
        structure['imports'] = self._extract_imports()
        if self._imports_failure:
            structure['_imports_failed'] = self._imports_failure

    def _extract_relationships(self, structure: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        """Extract intra-file call graph edges from structure.

        Flattens the per-function ``calls`` lists into a flat edge list suitable
        for graph consumers.  Only edges where both endpoints are named are emitted;
        callee names are included as-is (may include attribute access like
        ``self.validate`` or cross-module calls like ``json.dumps``).

        Returns:
            ``{'calls': [{'from': caller_name, 'from_line': line, 'to': callee}, ...]}``
            or ``{}`` if no call data is present.
        """
        edges = []
        for category in ('functions', 'methods'):
            for func in structure.get(category, []):
                caller_name = func.get('name', '')
                caller_line = func.get('line', 0)
                if not caller_name:
                    continue
                for callee in func.get('calls', []):
                    if callee:
                        edges.append({
                            'from': caller_name,
                            'from_line': caller_line,
                            'to': callee,
                        })
        return {'calls': edges} if edges else {}

    def _extract_imports(self) -> List[Dict[str, Any]]:
        """Extract import statements."""
        if self.IMPORTS_VIA_EXTRACTOR:
            return self._imports_from_extractor()
        imports = []

        # Content is rstripped: a C/C++ preproc_include node spans its line's
        # newline, which printed as a blank line in the outline (BACK-1323).
        for import_type in IMPORT_NODE_TYPES:
            nodes = self._find_nodes_by_type(import_type)
            for node in nodes:
                imports.append({
                    'line': _zero_arg(node, 'start_position').row + 1,
                    'content': self._get_node_text(node).rstrip(),
                })

        # Dart wraps both `import` and `export` under one node kind
        # (`import_or_export` -> `library_import` | `library_export`), so
        # a plain node-kind-set entry would also capture exports as imports.
        for node in self._find_nodes_by_type('import_or_export'):
            if any(_zero_arg(child, 'kind') == 'library_import' for child in _children(node)):
                imports.append({
                    'line': _zero_arg(node, 'start_position').row + 1,
                    'content': self._get_node_text(node).rstrip(),
                })

        # IMPORT_NODE_TYPES is a set: without this the order (and so the outline
        # and JSON) varied with PYTHONHASHSEED whenever a file mixed node kinds.
        imports.sort(key=lambda item: item['line'])
        return imports

    def _imports_from_extractor(self) -> List[Dict[str, Any]]:
        """Structure-shaped imports from the language's imports:// extractor."""
        from pathlib import Path
        from .analyzers.imports.base import get_extractor

        path = Path(str(self.path))
        extractor = get_extractor(path)
        if extractor is None:
            return []
        try:
            statements = extractor.extract_imports(path)
        except Exception as e:  # boundary-ok: broad-except -- an extractor is arbitrary per-language code and must not hide the rest of the outline; the failure is kept in _imports_failure, which _get_or_build_structure publishes as structure['_imports_failed'] so the outline says its imports are missing (BACK-1852)
            logger.debug("imports extractor failed for %s: %s", path, e)
            self._imports_failure = f"{type(e).__name__}: {e}"
            return []
        analysis = extractor.analysis
        if not analysis.cacheable:
            self._imports_failure = analysis.transient_error or analysis.read_error or 'imports extraction failed'
            self._imports_uncacheable = True
        return [{'line': st.line_number, 'content': (st.source_line or st.module_name).strip()}
                for st in statements]

    def _extract_functions(self) -> List[StructureItem]:
        """Extract function definitions with complexity metrics and decorators.

        Handles both decorated and undecorated functions across multiple languages.
        """
        functions = []
        processed_funcs = set()  # Track (func_node_line, name) to avoid duplicates

        function_types = self._get_function_node_types()

        # Extract decorated functions first (Python-specific)
        decorated_funcs, decorated_lines = self._extract_decorated_functions(function_types)
        functions.extend(decorated_funcs)
        processed_funcs.update(decorated_lines)

        # Extract undecorated functions
        undecorated_funcs = self._extract_undecorated_functions(function_types, processed_funcs)
        functions.extend(undecorated_funcs)

        functions.extend(self._extract_language_specific_functions())

        # Source order: the passes above append decorated definitions first, so the
        # outline listed a @property at :5 above the plain method at :2.
        functions.sort(key=lambda f: f.get('line') or 0)
        return functions

    def _dropped_function_values(self) -> List[Dict[str, Any]]:
        """Declarations bound to a call that were left out of the functions, for the languages whose rule
        leaves some out (JS family, BACK-2229); none elsewhere. Cached with the structure, empty is dropped."""
        return []

    def _extract_language_specific_functions(self) -> List[StructureItem]:
        """Hook for a language whose functions-as-values carry their name on a parent
        node (JS-family `const f = () => {}` and class fields, Lua's
        `name = function(...) ... end`, BACK-758). No-op by default — overridden in
        analyzers/_js_function_values.py and analyzers/lua.py (BACK-915, BACK-1280).
        """
        return []

    def _find_named_function_value(self, name: str):
        """Resolve a bare name to a function-as-value node (a function literal whose name
        lives on its parent), for element lookup and nav-flag lookup
        (display.element, file_handler). Defers to the language hook; JS-family
        analyzers try `const f = () => {}` and class fields first (BACK-1280)."""
        return self._find_named_language_specific_function(name)

    def _function_value_nodes(self) -> List[Tuple[str, Any]]:
        """(name, node) for every function bound to a name rather than declared (`const f = () =>
        ...`, Lua `local f = function`), which no named node kind lists. Element routes by line,
        ordinal and --scope index them beside declarations (BACK-2841). Default: none."""
        return []

    def _find_named_function_values(self, name: str) -> List[Any]:
        """Every function-as-value node named `name`, in tree order. Default:
        the single match above. JS-family analyzers override it so a
        same-named `const handle = ...` in several scopes is disclosed as
        ambiguous instead of silently resolving to the first (BACK-1400)."""
        node = self._find_named_function_value(name)
        return [node] if node is not None else []

    def _find_named_language_specific_function(self, name: str):
        """Hook paired with `_extract_language_specific_functions` above:
        resolve a bare name to a language-specific function-as-value node.
        No-op by default — overridden in analyzers/lua.py (BACK-915).
        """
        return None

    def _get_function_node_types(self) -> List[str]:
        """Get common function node types across languages."""
        return list(FUNCTION_NODE_TYPES)

    def _extract_decorated_functions(self, function_types: List[str]) -> tuple[List[StructureItem], set]:
        """Extract decorated functions (Python-specific).

        decorated_definition contains decorator(s) + function/class.
        Returns tuple: (functions_list, tracking_set)
        tracking_set contains (func_node_line, name) for deduplication.
        """
        functions = []
        tracking_lines = set()
        decorated_nodes = self._find_nodes_by_type('decorated_definition')

        for decorated_node in decorated_nodes:
            func_node, decorators = None, []

            # Find function child and collect decorators
            for child in _children(decorated_node):
                if _zero_arg(child, 'kind') in function_types:
                    func_node = child
                elif _zero_arg(child, 'kind') == 'decorator':
                    decorators.append(self._get_node_text(child))

            if func_node:
                name = self._get_node_name(func_node)
                if name:
                    func_dict = self._build_function_dict(
                        node=func_node,
                        decorated_node=decorated_node,
                        name=name,
                        decorators=decorators
                    )
                    functions.append(func_dict)
                    # Track by func_node line (not decorated_node line) for matching
                    func_line = _zero_arg(func_node, 'start_position').row + 1
                    tracking_lines.add((func_line, name))

        return functions, tracking_lines

    def _extract_undecorated_functions(self, function_types: List[str],
                                      processed_funcs: set) -> List[StructureItem]:
        """Extract undecorated functions across all supported languages."""
        functions = []

        nodes = [node for kind in function_types for node in self._find_nodes_by_type(kind)]
        # Line-only ordering cannot break ties between different definition kinds.
        nodes.sort(key=lambda node: _zero_arg(node, 'start_byte'))
        for node in nodes:
            name = self._get_node_name(node)
            if not name:
                continue

            line_start = _zero_arg(node, 'start_position').row + 1
            if (line_start, name) in processed_funcs:
                continue  # Already processed as decorated

            functions.append(self._build_function_dict(
                node=node,
                name=name,
                decorators=self._extract_decorators(node)
            ))

        return functions

    def _build_function_dict(self, node, name: str, decorators: List[str],
                            decorated_node=None) -> StructureItem:
        """Build function dictionary with metrics.

        Args:
            node: Function node
            name: Function name
            decorators: List of decorator strings
            decorated_node: Optional parent decorated_definition node
        """
        # Use decorated_node bounds if available (includes decorators)
        bounds_node = decorated_node if decorated_node else node
        line_start = _zero_arg(bounds_node, 'start_position').row + 1
        end_node = self._function_end_node(bounds_node)
        line_end = _zero_arg(end_node, 'end_position').row + 1
        if self._outline_only:  # BACK-1560: get_outline() locates, it doesn't measure
            located: StructureItem = {'line': line_start, 'line_end': line_end, 'name': name,
                                      'decorators': decorators}
            return self._with_owner(located, node, function=True)
        # For Dart, end_node is the sibling function_body — walk that for
        # complexity/calls too, or both metrics silently see an empty body
        # (same blindness _function_end_node's docstring describes).
        body_node = end_node if end_node is not bounds_node else node

        call_lines: Dict[str, List[int]] = {}
        complexity, depth, calls = self._complexity_depth_and_calls(body_node, call_lines)
        # Dart signature-adjacent call sites -- a constructor's initializer
        # list (`Foo(...) : super(compute()), x = y, assert(cond) { ... }`)
        # and ANY signature's parameter DEFAULT VALUES (`{int x =
        # paramDefault()}`) -- live entirely OUTSIDE body_node (they're
        # part of the disjoint signature node / a THIRD sibling, see
        # _function_end_node), so the walk above never sees calls made
        # there. Same "call in a signature-adjacent expression, not the
        # body proper" shape as Python's BACK-731 decorator-argument gap.
        # Found real corpus impact via the Dart calls-recall-oracle
        # measurement (BACK-730): `super(...)` calls (Flutter/BLoC's
        # dominant constructor idiom) and `const`-constructed default
        # parameter values (Flutter's dominant const-constructor-argument
        # idiom, e.g. `this.duration = const Duration(seconds: 1)`) were
        # both silently absent from every affected signature's own calls
        # list even after the _function_end_node fix above. (BACK-760)
        calls = self._dart_merge_signature_extra_calls(node, calls, call_lines)
        calls = self._decorator_extra_calls(decorated_node, calls, call_lines)
        self._record_call_lines(name, line_start, call_lines)
        from .core.parameters import parameter_names
        result: StructureItem = {
            'parameters': parameter_names(node, self.language or '', self._get_node_text),
            'line': line_start,
            'line_end': line_end,
            'name': name,
            'signature': self._get_signature(node),
            'line_count': line_end - line_start + 1,
            'code_line_count': self._code_line_count(body_node, line_start, line_end),
            'depth': depth,
            'complexity': complexity,
            'decorators': decorators,
            'calls': calls,
        }
        # BACK-1286: a `get x()` / `set x()` member is run by property access,
        # never a call expression, so calls://?uncalled must not read it as dead.
        accessor = next(
            (k for k in (_zero_arg(c, 'kind') for c in _children(node)) if k in ('get', 'set')),
            None,
        ) if _zero_arg(node, 'kind') == 'method_definition' else None
        if accessor:
            result['accessor'] = accessor
        # BACK-1291: a method of `impl Trait for T` is reached by trait dispatch,
        # never by its own name.
        if self._is_trait_impl_method(node):
            result['trait_impl'] = True
        return self._with_owner(result, node, function=True)

    def _with_owner(self, item: StructureItem, node, function: bool = False) -> StructureItem:
        """Record the definition `node` is a member of as `owner` (`Outer.Inner`),
        so --outline nests by the tree, not by line ranges: a Go receiver method or
        a Rust impl method sits outside its type's lines (BACK-1632), and a class on
        its namespace's line can't be told inside it by line (BACK-1649).
        An owned `function` that is not a method (in a namespace or a function body)
        says so with `method: False`, which ast://?type=method reads (BACK-2283)."""
        from .element_resolve import is_method, owner_path  # element_resolve imports this module
        owner = owner_path(self, node)
        if owner:
            item['owner'] = owner
            if function and not is_method(self, node):
                item['method'] = False
        return item

    def _is_trait_impl_method(self, node) -> bool:
        """True if *node* is a method implementing a trait (Rust `impl Trait for T`)."""
        return False

    def _mark_non_code_rows(self, node, non_code_rows: Set[int]) -> None:
        """Add a comment/docstring node's fully-self-contained rows to
        `non_code_rows` (0-indexed). A row is only added when nothing but
        the node itself occupies it -- a trailing `x = 1  # why` comment
        leaves its line counted as code; a comment/docstring on its own
        line(s) does not.
        """
        sp = _zero_arg(node, 'start_position')
        ep = _zero_arg(node, 'end_position')
        start_row, start_col = sp.row, sp.column
        end_row, end_col = ep.row, ep.column

        if start_row == end_row:
            line = self.lines[start_row] if start_row < len(self.lines) else ''
            if not line[:start_col].strip() and not line[end_col:].strip():
                non_code_rows.add(start_row)
            return

        # Multi-row (block comment / triple-quoted docstring): interior
        # rows are always fully consumed by the node; the two boundary
        # rows are only blanked if no other content shares them.
        for row in range(start_row + 1, end_row):
            non_code_rows.add(row)
        first_line = self.lines[start_row] if start_row < len(self.lines) else ''
        if not first_line[:start_col].strip():
            non_code_rows.add(start_row)
        last_line = self.lines[end_row] if end_row < len(self.lines) else ''
        if not last_line[end_col:].strip():
            non_code_rows.add(end_row)

    def _leading_docstring_node(self, body_node):
        """The function's leading docstring node, if the language has one.

        No-op by default (docstring-as-first-string-statement is a Python convention);
        overridden in analyzers/python.py (BACK-1280).
        """
        return None

    def _non_code_index(self) -> Tuple[List[int], List[int], List[Any]]:
        """(blank rows, comment start rows, comment nodes), each sorted by row.

        Built once per analyzer so `_code_line_count` bisects to a function's
        rows instead of rescanning every line and comment per function
        (BACK-1866: O(functions x comments) was ~9% of a cold dir-scale run).
        """
        if self._line_index is None:
            blank_rows = [row for row, line in enumerate(self.lines) if not line.strip()]
            self._find_nodes_by_type('comment')  # ensure the node-kind cache is built
            found: List[Tuple[int, Any]] = []
            for kind, nodes in (self._node_cache or {}).items():
                if 'comment' in kind:
                    found.extend((_zero_arg(n, 'start_position').row, n) for n in nodes)
            found.sort(key=lambda pair: pair[0])
            self._line_index = (blank_rows, [row for row, _ in found], [n for _, n in found])
        return self._line_index

    def _code_line_count(self, body_node, line_start: int, line_end: int) -> int:
        """Lines that carry real code, excluding blank lines and lines
        consumed entirely by a comment or a leading docstring.

        `line_count` (the raw start-to-end span) stays as-is for LLM-cost
        estimates -- comments still cost real tokens to read -- but using
        it alone for C902's *length* threshold conflates documentation
        with logic: a function with a large explanatory docstring (e.g.
        recording *why* a non-obvious branch exists, a specific
        corpus-verified bug fix) reads as equally "too long" as one with
        the same line count of dense branching. This under-counts the
        threshold-relevant length instead.
        """
        lo, hi = line_start - 1, line_end - 1  # 0-indexed, inclusive
        blank_rows, comment_rows, comment_nodes = self._non_code_index()
        non_code_rows: Set[int] = set(
            blank_rows[bisect.bisect_left(blank_rows, lo):bisect.bisect_right(blank_rows, hi)]
        )
        for i in range(bisect.bisect_left(comment_rows, lo), bisect.bisect_right(comment_rows, hi)):
            self._mark_non_code_rows(comment_nodes[i], non_code_rows)

        docstring = self._leading_docstring_node(body_node)
        if docstring is not None:
            self._mark_non_code_rows(docstring, non_code_rows)

        return (hi - lo + 1) - len(non_code_rows)

    def _extract_classes(self) -> List[StructureItem]:
        """Extract class definitions with decorators.

        Handles both decorated and undecorated classes across multiple languages.
        """
        classes = []
        processed_classes = set()  # Track (class_node_line, name) to avoid duplicates

        class_types = self._get_class_node_types()

        # Extract decorated classes first (Python-specific)
        decorated_classes, decorated_lines = self._extract_decorated_classes(class_types)
        classes.extend(decorated_classes)
        processed_classes.update(decorated_lines)

        # Extract undecorated classes
        undecorated_classes = self._extract_undecorated_classes(class_types, processed_classes)
        classes.extend(undecorated_classes)

        classes.sort(key=lambda c: c.get('line') or 0)  # source order, as for functions
        return classes

    def _get_class_node_types(self) -> List[str]:
        """Get common class node types across languages."""
        return list(CLASS_NODE_TYPES)

    def _extract_decorated_classes(self, class_types: List[str]) -> tuple[List[StructureItem], set]:
        """Extract decorated classes (Python-specific).

        decorated_definition contains decorator(s) + class.
        Returns tuple: (classes_list, tracking_set)
        tracking_set contains (class_node_line, name) for deduplication.
        """
        classes = []
        tracking_lines = set()
        decorated_nodes = self._find_nodes_by_type('decorated_definition')

        for decorated_node in decorated_nodes:
            class_node, decorators = None, []

            # Find class child and collect decorators
            for child in _children(decorated_node):
                if _zero_arg(child, 'kind') in class_types:
                    class_node = child
                elif _zero_arg(child, 'kind') == 'decorator':
                    decorators.append(self._get_node_text(child))

            if class_node:
                name = self._get_node_name(class_node)
                if name:
                    class_dict = self._build_class_dict(
                        node=class_node,
                        decorated_node=decorated_node,
                        name=name,
                        decorators=decorators
                    )
                    classes.append(class_dict)
                    # Track by class_node line (not decorated_node line) for matching
                    class_line = _zero_arg(class_node, 'start_position').row + 1
                    tracking_lines.add((class_line, name))

        return classes, tracking_lines

    def _get_anonymous_class_name(self, node) -> str:
        """Generate a synthetic name for a PHP anonymous class node.

        Reads the extends/implements clause to produce a descriptive label:
            new class extends NodeVisitorAbstract { ... }
            → 'anonymous(NodeVisitorAbstract)@L144'

        Falls back to 'anonymous@L{line}' when no base class is present.
        """
        line = _zero_arg(node, 'start_position').row + 1
        for child in _children(node):
            if _zero_arg(child, 'kind') == 'base_clause':
                for base_child in _children(child):
                    if _zero_arg(base_child, 'kind') == 'name':
                        base_name = self._get_node_text(base_child)
                        return f'anonymous({base_name})@L{line}'
        return f'anonymous@L{line}'

    def _extract_undecorated_classes(self, class_types: List[str],
                                    processed_classes: set) -> List[StructureItem]:
        """Extract undecorated classes across all supported languages."""
        classes = []

        for class_type in class_types:
            nodes = self._find_definitions(class_type)
            for node in nodes:
                name = self._get_node_name(node)
                if not name:
                    # PHP anonymous classes have no identifier child — generate a
                    # synthetic name from the extends clause and line number.
                    if _zero_arg(node, 'kind') == 'anonymous_class':
                        name = self._get_anonymous_class_name(node)
                    else:
                        continue

                line_start = _zero_arg(node, 'start_position').row + 1
                if (line_start, name) in processed_classes:
                    continue  # Already processed as decorated

                classes.append(self._build_class_dict(
                    node=node,
                    name=name,
                    decorators=self._extract_decorators(node)
                ))

        return classes

    def _extract_class_bases(self, node) -> List[str]:
        """Extract base class names from a class node.

        Base default: no bases. Real per-language logic lives in the
        analyzer subclasses — Python's in analyzers/python.py, the shared
        JS/TS class_heritage-based logic (plain JavaScript and TypeScript
        share the same class_declaration/class_heritage grammar shapes) in
        analyzers/_js_class_bases.py's JSClassBasesMixin, and most other
        languages override this directly (kotlin.py/scala.py/dart.py/etc.),
        falling back to super() for node kinds they don't handle.
        """
        return []

    def _extract_decorators(self, node) -> List[str]:
        """Extract decorator/annotation strings attached directly to a node.

        Base default: none. Mirrors _extract_class_bases's per-language
        override pattern (BACK-1087) -- Python's real decorators are already
        collected upstream by _extract_decorated_functions/_extract_decorated_classes
        (walking the 'decorated_definition' wrapper), so this hook only
        matters for languages whose annotation syntax attaches directly to
        the function/class node itself (Java's 'modifiers' child, C#'s
        'attribute_list' children, TypeScript's leading 'decorator' child)
        rather than via a Python-style wrapper node. Called from
        _extract_undecorated_functions/_extract_undecorated_classes, which
        previously hardcoded decorators=[] for every non-Python language.
        """
        return []

    def _extract_generic_type_base(self, generic_type) -> Optional[str]:
        # Shared by JSClassBasesMixin._extract_ts_implements_names and
        # analyzers/scala.py's _extract_class_bases — kept here rather than
        # behind the JS-only mixin since scala.py calls it directly.
        for gchild in _children(generic_type):
            if _zero_arg(gchild, 'kind') == 'type_identifier':
                return self._get_node_text(gchild).strip() or None
        return None

    def _extract_declarations(self, node_kind: str) -> List[StructureItem]:
        """Extract one DECLARATION_CATEGORIES node kind as a standalone list
        (name, line range, bases).

        Bases come from each analyzer's own `_extract_class_bases` override
        (Java and C# share 'interface_declaration' with TS but differ in
        heritage-clause shape). Generalized from interfaces (BACK-403 pt 2) to
        every declaration category (BACK-1409).
        """
        entries: List[StructureItem] = []
        for node in self._find_definitions(node_kind):  # not C's `enum E e;` mentions
            name = self._get_node_name(node)
            if not name:
                continue
            line_start = _zero_arg(node, 'start_position').row + 1
            line_end = _zero_arg(node, 'end_position').row + 1
            entry: StructureItem = {
                'line': line_start,
                'line_end': line_end,
                'name': name,
                'line_count': line_end - line_start + 1,
                'decorators': [],
                'bases': self._extract_class_bases(node),
            }
            entries.append(self._with_owner(entry, node))
        return entries

    def _build_class_dict(self, node, name: str, decorators: List[str],
                         decorated_node=None) -> StructureItem:
        """Build class dictionary.

        Args:
            node: Class node
            name: Class name
            decorators: List of decorator strings
            decorated_node: Optional parent decorated_definition node
        """
        # Use decorated_node bounds if available (includes decorators)
        bounds_node = decorated_node if decorated_node else node
        line_start = _zero_arg(bounds_node, 'start_position').row + 1
        line_end = _zero_arg(bounds_node, 'end_position').row + 1

        result: StructureItem = {
            'line': line_start,
            'line_end': line_end,
            'name': name,
            'decorators': decorators,
            'bases': self._extract_class_bases(node),
        }
        # TypeScript abstract classes use a distinct node type — flag them so
        # consumers (e.g. contracts command) can distinguish from concrete classes.
        # Other languages (Java, C#) share 'class_declaration' for both and mark
        # abstractness via a modifier keyword instead — see _is_abstract_class_node.
        if _zero_arg(node, 'kind') == 'abstract_class_declaration' or self._is_abstract_class_node(node):
            result['is_abstract'] = True
        return self._with_owner(result, node)

    def _is_abstract_class_node(self, node) -> bool:
        """Per-language hook: does this class node carry an 'abstract' modifier?

        Base implementation is a no-op (Python/TS don't need it — Python has no
        abstract-class keyword, TS uses a distinct node kind, handled above).
        Java/C# override this to scan their modifier children.
        """
        return False

    def _extract_structs(self) -> List[StructureItem]:
        """Extract struct definitions (for languages that have them)."""
        structs: List[StructureItem] = []

        for struct_type in STRUCT_NODE_TYPES:
            nodes = self._find_definitions(struct_type)
            for node in nodes:
                name = self._get_node_name(node)
                if name:
                    line_start = _zero_arg(node, 'start_position').row + 1
                    line_end = _zero_arg(node, 'end_position').row + 1
                    struct: StructureItem = {
                        'line': line_start,
                        'line_end': line_end,
                        'name': name,
                        # BACK-1087 (D1 Phase-2b): structs are a separate
                        # extraction path from _build_class_dict's classes,
                        # so they never picked up the polymorphic
                        # _extract_decorators(node) hook -- Rust's
                        # `#[derive(Debug)]\nstruct Reporter { ... }` read
                        # decorators: [] even after the Rust override shipped,
                        # because struct_item goes through here, not
                        # _extract_undecorated_classes. Default no-op for
                        # every other struct-bearing language (C/C++/Go),
                        # same as _extract_decorators's own default.
                        'decorators': self._extract_decorators(node),
                        # BACK-1088: same polymorphic hook as classes -- Go
                        # struct embedding, Rust `impl Trait for T`.
                        'bases': self._extract_class_bases(node),
                    }
                    structs.append(self._with_owner(struct, node))

        return structs

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a specific element using tree-sitter.

        Args:
            element_type: 'function', 'class', 'struct', etc.
            name: Name of the element

        Returns:
            Dict with source, line numbers, etc.
        """
        if not self.tree:
            return super().extract_element(element_type, name)

        node_types = ELEMENT_TYPE_MAP.get(element_type, [element_type])

        # Find matching node
        for node_type in node_types:
            nodes = self._find_definitions(node_type)
            for node in nodes:
                node_name = self._get_node_name(node)
                if node_name == name:
                    return {'name': name, **self.element_span(node)}

        # Fall back to grep
        return super().extract_element(element_type, name)

    def _find_nodes_by_type(self, node_type: str) -> List[Any]:
        """Find all nodes of a given type in the tree.

        Uses single-pass caching: first call walks entire tree once and caches
        ALL node types. Subsequent calls return from cache. This is 5-6x faster
        than walking the tree separately for each node type query.

        Also writes the completed node_cache back into this thread's parse
        cache (see _get_parse_cache()) so subsequent analyzer instances on
        this thread for the same unchanged file can skip the tree traversal
        entirely.
        """
        if not self.tree:
            return []

        # Build cache on first access (lazy initialization); None sentinel means unbuilt
        if self._node_cache is None:
            self._node_cache = {}
            cache = self._node_cache
            # BACK-489 P2: a TreeCursor pre-order walk (iter_tree) is ~1.79x
            # faster than the equivalent node_children stack walk and yields
            # the identical node sequence in document order, so each kind's
            # bucket is byte-identical to the old `stack=[root]; pop; push
            # reversed(children)` walk (verified over 557K real nodes).
            root = tree_root(self.tree)
            kind_of = zero_arg_getter(type(root), 'kind')  # BACK-1875: once per walk
            for node in _iter_tree(root):
                kind = kind_of(node)
                bucket = cache.get(kind)
                if bucket is None:
                    cache[kind] = [node]
                else:
                    bucket.append(node)

            # Write completed node_cache back to this thread's cache.
            parse_cache = _get_parse_cache()
            key = self._cache_key
            entry = parse_cache.get(key) if key is not None else None
            if entry is not None and key is not None:
                entry['node_cache'] = self._node_cache
                parse_cache.move_to_end(key)  # refresh LRU position

        return (self._node_cache or {}).get(node_type, [])

    def _find_definitions(self, node_type: str) -> List[Any]:
        """Nodes of `node_type` that define something, not ones that only mention a type.

        Differs from _find_nodes_by_type only for BODY_DEFINED_NODES, where a node
        without a body is a reference (`struct Batch *b`) or a forward declaration.
        """
        return [n for n in self._find_nodes_by_type(node_type) if is_definition(n)]

    def has_parse_errors(self) -> bool:
        """True if the parsed tree contains any ERROR node.

        Tree-sitter is error-tolerant: a file with a plain syntax error still
        produces a non-empty, non-None tree (recovered with ERROR nodes)
        rather than failing outright. Callers that only check `not
        self.tree` (e.g. imports/base.py's parse_failed guard) miss this —
        the tree exists, so the check passes, but structure derived from it
        (imports, symbols, usages) is incomplete or wrong for the
        ERROR-recovered region (BACK-1082). Uses the cached
        _find_nodes_by_type lookup, so this is near-zero marginal cost after
        the first call on a given tree.

        Narrower than `_has_recovery_artifacts()` below, which is the test
        imports/base.py's parse_failed guard uses since BACK-2497; this one
        only names the recovery shape (ERROR nodes vs MISSING tokens).
        """
        return bool(self._find_nodes_by_type('ERROR'))

    def _has_recovery_artifacts(self) -> bool:
        """True if the parse was not fully clean: an ERROR node OR a
        MISSING token inserted during error recovery.

        Wider than `has_parse_errors()` above -- tree-sitter's own
        recursive `has_error()` also catches a recovery shape ERROR-node
        checking misses entirely: an unclosed construct like `def foo(:`
        recovers as a well-typed subtree with a MISSING token spliced in
        (`(parameters (MISSING ")"))`) and no ERROR node anywhere in the
        tree — confirmed live investigating BACK-1084, where that exact
        input silently produced a plausible-looking `foo` function with no
        error signal.

        It drives both get_structure()'s `_has_errors` flag (check's "did
        not parse cleanly") and imports/base.py's parse_failed guard
        (BACK-2497), so the two agree on which files are incomplete. The
        benign end-of-file MISSING quirk (a C file ending in an #include,
        a Go interface, a Dockerfile's last instruction, each with no final
        newline) is filtered in `tree_has_recovery_artifacts` (BACK-2501).
        """
        if not self.tree:
            return False
        return tree_has_recovery_artifacts(self.tree)

    def first_parse_error_position(self) -> Optional[Tuple[int, int]]:
        """1-based (line, column) of the first ERROR node, or None (BACK-1779)."""
        return first_error_position(self.tree) if self.tree else None

    def _get_node_text(self, node) -> str:
        """Get the source text for a node.

        IMPORTANT: Tree-sitter uses byte offsets, not character offsets!
        Must slice the UTF-8 bytes, not the string, to handle multi-byte characters.
        """
        return self._get_text_span(_zero_arg(node, 'start_byte'), _zero_arg(node, 'end_byte'))

    def _source_bytes(self) -> bytes:
        """content.encode('utf-8'), cached per instance to avoid re-encoding the
        entire file on every call (hot path: called once per symbol/function/class)."""
        try:
            if self._content_bytes is None:
                raise AttributeError
            return self._content_bytes
        except AttributeError:
            self._content_bytes = self.content.encode('utf-8')
            return self._content_bytes

    def _get_text_span(self, start_byte: int, end_byte: int) -> str:
        """Get source text for an arbitrary byte range spanning two nodes
        (e.g. Dart's disjoint function_signature + function_body pair) —
        same byte-not-character slicing rationale as _get_node_text."""
        return self._source_bytes()[start_byte:end_byte].decode('utf-8')

    def element_span(self, node) -> Dict[str, Any]:
        """Line range and source of `node` as an extracted element.

        The one definition every extraction route uses (by name, Class.method,
        :LINE, ordinal -- BACK-1597). The node is widened by _extraction_node
        (decorators, Go type specs), started at the comment/attribute run that
        sits directly above it (_leading_run_start, COMMAND_MODEL rule 9: the
        read is the whole unit, doc comment included) and ended by
        _function_end_node (Dart bodies). `line_start` is where the shown source
        begins; `decl_line` is where the declaration itself begins (the line the
        outline names), which is the same line when nothing is attached above.
        The source starts at the beginning of its first line when only
        indentation precedes the first node, so a method's first line keeps its
        indentation like every line after it; otherwise (`export function f`,
        two definitions on one line) it starts at the node.

        The end mirrors that: a `;` that is the rest of the last line belongs to the
        definition (C/C++ `struct S { ... };` ends at its `}` node and printed `}`,
        BACK-1630); anything else after the node on that line is left out.
        """
        node = self._extraction_node(node)
        first = self._leading_run_start(node)
        end_node = self._function_end_node(node)
        content = self._source_bytes()
        start = _zero_arg(first, 'start_byte')
        line_begin = start - _zero_arg(first, 'start_position').column
        if not content[line_begin:start].strip():
            start = line_begin
        end = _zero_arg(end_node, 'end_byte')
        trailing = _TRAILING_SEMICOLON.match(content, end)
        if trailing:
            end = trailing.end(1)
        return {
            'line_start': _zero_arg(first, 'start_position').row + 1,
            'decl_line': _zero_arg(node, 'start_position').row + 1,
            'line_end': _zero_arg(end_node, 'end_position').row + 1,
            'source': content[start:end].decode('utf-8'),
        }

    def _leading_run_start(self, node):
        """The first node of the comment/attribute run directly above `node`, or
        `node` itself when nothing is attached.

        One rule for every language (COMMAND_MODEL rule 9, BACK-2836): previous
        siblings that are comments (any `*comment*` kind: Go `//`, Rust `///`,
        Javadoc, Python `#` blocks) or attributes/decorators that are siblings
        rather than children (Rust `attribute_item`, TS method `decorator`, Dart
        `annotation`) join, walking up while each one ends on the line just above
        what follows it; the first member of a body continues above the body
        (`_node_before`).
        A blank line stops the run, so a file header is not swept in, and a
        comment that trails the previous statement on its own line is not ours.
        """
        content = self._source_bytes()
        first = node
        top = _zero_arg(node, 'start_position').row
        sibling = _node_before(node)
        while sibling is not None:
            kind = _zero_arg(sibling, 'kind')
            if 'comment' not in kind and kind not in _ATTACHED_SIBLING_KINDS:
                break
            row = _zero_arg(sibling, 'start_position').row
            if _last_row(sibling, content) < top - 1:
                break
            before = _node_before(sibling)
            if before is not None and _last_row(before, content) == row:
                break
            first, top, sibling = sibling, row, before
        return first

    def _extraction_node(self, node):
        """The node whose span is shown when `node` is extracted by name.

        Normally the node itself. Python's decorators sit in a
        `decorated_definition` wrapper around the def; the outline counts the
        definition from its first decorator, so extraction does too (BACK-1478).
        A grammar whose declared body is a bare child of a wrapper that carries
        the keyword and name (Go's `type_spec`) widens it, so `reveal f.go Foo`
        prints `type Foo struct {...}`, not `struct {...}`.
        """
        parent = _zero_arg(node, 'parent')
        if parent is not None and _zero_arg(parent, 'kind') == 'decorated_definition':
            return parent
        return node

    def _function_end_node(self, node):
        """Return the node whose end position bounds a function's body.

        Every other FUNCTION_NODE_TYPES member nests its body inside the
        function node itself. Dart's grammar is the odd one out:
        `function_signature` (name + params) and `function_body` are
        SEPARATE sibling nodes, not parent/child. Using the signature node's
        own end position (old behavior) silently truncated every Dart
        function's range to its one-line signature — every nav flag
        (--varflow/--exits/--returns/--ifmap/etc.), plus --outline's
        line_end/line_count, saw an empty range for the entire function body
        (BACK-431 Issue G smoke-tier audit: `--varflow` reported "no
        references found" for a variable declared and read three lines into
        the body).
        """
        if _zero_arg(node, 'kind') in (
            'function_signature', 'constructor_signature', 'factory_constructor_signature',
            'getter_signature', 'setter_signature', 'constant_constructor_signature',
        ):
            sibling = _next_sibling(node)
            # A constructor WITH an initializer list (`SpaceBloc(...) :
            # super(...) { ... }` / `: x = y, assert(...)`) has an
            # 'initializers' node wedged in as ANOTHER sibling of
            # constructor_signature, inside the SAME method_signature
            # wrapper, BEFORE the real function_body (which is still one
            # level up, next to method_signature -- initializers is never
            # itself the body). Without this check, `sibling` here is
            # 'initializers' (not None), so the "sibling is None" fallback
            # below never fired, and the final `_zero_arg(sibling, 'kind') ==
            # 'function_body'` check failed -- silently returning `node`
            # itself (bounds truncated to the bare signature, calls list
            # empty) for EVERY constructor with an initializer list, a
            # common, high-impact Dart/Flutter idiom (BLoC constructors
            # almost universally use `: super(...)`). Found via the Dart
            # calls-recall-oracle measurement (BACK-730, eighteenth and
            # final language): AppFlowy's `SpaceBloc` constructor -- real
            # calls to `super(...)`, `on<SpaceEvent>(...)`, and everything
            # inside that handler -- reported ZERO calls before this fix.
            if sibling is not None and _zero_arg(sibling, 'kind') == 'initializers':
                sibling = None
            if sibling is None:
                # Methods wrap function_signature in a method_signature node
                # (`class_body: method_signature(function_signature), function_body`)
                # — function_signature is method_signature's only child, so its
                # own next-sibling is None; the real function_body sibling is
                # one level up, next to method_signature (dogfood audit against
                # AppFlowy: every class method showed "[1 lines]" in --outline
                # even after the top-level-function fix above). Constructors
                # (BACK-760) wrap the same way: `method_signature(constructor_
                # signature)` / `method_signature(factory_constructor_signature)`,
                # optionally followed by `initializers` (handled above).
                parent = _zero_arg(node, 'parent')
                # 'constant_constructor_signature' wraps in 'declaration',
                # not 'method_signature' -- checked defensively even though
                # a real `const` constructor can't carry an imperative body
                # under Dart's own language rules (so this branch is not
                # expected to ever actually find a function_body sibling
                # for it in practice).
                if parent is not None and _zero_arg(parent, 'kind') in ('method_signature', 'declaration'):
                    sibling = _next_sibling(parent)
            if sibling is not None and _zero_arg(sibling, 'kind') == 'function_body':
                return sibling
        return node

    def _dart_merge_signature_extra_calls(self, node, calls: List[str],
                                          call_lines: Dict[str, List[int]]) -> List[str]:
        """Hook: merge calls found in a language's signature-adjacent
        children (e.g. Dart's constructor initializer list / parameter
        default values, BACK-760/BACK-764) into a function's calls list,
        and their lines into ``call_lines`` (BACK-2714).
        No-op by default — overridden in analyzers/dart.py (BACK-915).

        Safe to call unconditionally, including for any non-Dart language.
        """
        return calls

    def _decorator_extra_calls(self, decorated_node, calls: List[str],
                               call_lines: Dict[str, List[int]]) -> List[str]:
        """Merge calls made in a Python decorator's own arguments into the
        decorated function's calls list, and their lines into ``call_lines``
        (BACK-2714).

        `@validator(vol.Schema(...))` / `@singleton(DATA_RESOLVER)` /
        `@lru_cache(maxsize=512)` parse decorator expressions as SIBLINGS of
        the function node under `decorated_definition`, not part of
        `body_node` -- the walk in `_complexity_depth_and_calls` never sees
        them (BACK-731, same "call in a signature-adjacent expression, not
        the body proper" shape as Dart's `_dart_merge_signature_extra_calls`
        above). Confirmed via Home Assistant's helpers/data_entry_flow.py:
        two `post` methods decorated `@RequestDataValidator(vol.Schema(...))`
        -- calls://...?target=Schema reported zero callers in that file at
        all, in both the reverse (?target=) and forward (?callees=)
        directions.

        Safe to call unconditionally (including with `decorated_node=None`
        for an undecorated function, or any non-Python language with no
        `decorated_definition` wrapper): both are no-ops.
        """
        if decorated_node is None:
            return calls
        extra: List[str] = []
        seen_extra: set = set()
        for child in _children(decorated_node):
            if _zero_arg(child, 'kind') != 'decorator':
                continue
            stack = _children(child)
            while stack:
                dec_node = stack.pop()
                if _zero_arg(dec_node, 'kind') in CALL_NODE_TYPES:
                    name = self._get_callee_name(dec_node)
                    if name:
                        call_lines.setdefault(name, []).append(_zero_arg(dec_node, 'start_position').row + 1)
                    if name and name not in seen_extra:
                        extra.append(name)
                        seen_extra.add(name)
                stack.extend(reversed(_children(dec_node)))
        if not extra:
            return calls
        seen = set(calls)
        merged = list(calls)
        for name in extra:
            if name not in seen:
                merged.append(name)
                seen.add(name)
        return merged

    def _struct_type_name(self, node) -> Optional[str]:
        """BACK-478: Go `type Foo struct { ... }` parses the struct body as a
        `struct_type` node with no name-shaped child at all — the name
        (`type_identifier`) is a *sibling* under the shared parent
        `type_spec` (`type_declaration -> type_spec -> [type_identifier,
        struct_type]`), not a descendant. Every other STRUCT_NODE_TYPES
        member carries its own name as a child, so this needs its own
        lookup before the generic child-scanning (which would find nothing
        and return None).
        """
        parent = _zero_arg(node, 'parent')
        # Only a *declared* type has a name. The same node kind also appears as an
        # anonymous type expression -- `map[string]interface{}`, `[]struct{...}`,
        # a parameter, a `var x struct{...}` -- where the parent's
        # type_identifier sibling is some other type (`string`), not a name.
        if parent is not None and _zero_arg(parent, 'kind') in ('type_spec', 'type_alias'):
            for sibling in _children(parent):
                if _zero_arg(sibling, 'kind') == 'type_identifier':
                    return self._get_node_text(sibling)
        return None

    def _operator_declaration_name(self, node) -> Optional[str]:
        """C# `public static bool operator ==(...)` parses to `operator_declaration`,
        whose "name" is the operator symbol itself (`==`, `!=`, `+`, ...) — a
        token whose *node kind literally is* the symbol, not an identifier/name
        kind any `_name_via_*` strategy recognizes. Without this, operator
        overloads carried no name at all: absent from FUNCTION_NODE_TYPES meant
        they were entirely invisible to --outline, and even after adding the
        node kind there, every generic name strategy returned None, silently
        dropping the element (same invisibility class as BACK-638's
        constructor gap, one node deeper). Verified live: samples/csharp
        MediaBrowser.Controller/Library/SearchResult.cs — `operator ==`/
        `operator !=` were entirely absent from --outline before this fix.

        The symbol token is the sibling immediately after the literal
        `operator` keyword child.
        """
        kids = _children(node)
        for i, child in enumerate(kids):
            if _zero_arg(child, 'kind') == 'operator' and i + 1 < len(kids):
                return f'operator {self._get_node_text(kids[i + 1])}'
        return None

    def _constructor_definition_name(self, node) -> Optional[str]:
        """GDScript `func _init(...)` parses to `constructor_definition`,
        whose "name" child is a fixed keyword-shaped leaf whose node KIND
        literally is the text `_init` — not an `identifier`/`name` kind any
        `_name_via_*` strategy recognizes (same invisibility class as
        `_operator_declaration_name`, one node-shape deeper: there the
        symbol was at least reachable via a sibling-of-`operator` lookup;
        here the identifier's kind IS the answer, no text extraction
        needed). Unlike C#/Java constructors (named after the class),
        GDScript's `_init` is a fixed lifecycle-method name — Godot does not
        allow renaming it — so this is a constant return, not a lookup.
        """
        return '_init'

    def _dart_constructor_name(self, node) -> Optional[str]:
        """Hook: name a Dart constructor-signature node ('constructor_signature'/
        'factory_constructor_signature'/'constant_constructor_signature',
        BACK-760). No-op by default — overridden in analyzers/dart.py
        (BACK-915). Only ever invoked for those Dart-only node kinds (see
        the dispatch a few lines below `_dart_constructor_name` is called
        from), so an unimplemented base default is unreachable elsewhere.
        """
        return None

    def _name_via_declarator(self, kids) -> Optional[str]:
        # PRIORITY 1: For C/C++ functions, look inside declarators FIRST —
        # these contain the actual function/variable name, not the type.
        for child in kids:
            if _zero_arg(child, 'kind') in (
                'function_declarator', 'pointer_declarator', 'reference_declarator', 'declarator',
            ):
                # Recursively search for identifier (may be nested deep)
                name = self._find_identifier_in_tree(child)
                if name:
                    return name
        return None

    def _name_via_param_adjacent(self, kids) -> Optional[str]:
        # PRIORITY 2 (BACK-413): name-kind child immediately preceding a
        # parameter list — the node actually attached to the argument list,
        # not an unrelated identifier-shaped sibling (return type, receiver,
        # etc. — e.g. C# `Task Close()`, Go `func (s *T) Name()`).
        #
        # C# generic methods (`Task Enqueue<T>(...)`, `private T
        # CreateItemByName<T>(...)`) put a `type_parameter_list` node
        # BETWEEN the name and the parameter list, so "immediately
        # preceding" (above) never matches — name-extraction fell through
        # to PRIORITY 2b's first-identifier-child scan, which grabbed the
        # RETURN TYPE instead (it's syntactically first): every generic
        # method's own outline entry, and every call made from inside its
        # body, was misattributed to its return-type name (e.g.
        # `CreateItemByName<T>` -> "T", `Enqueue<T>` -> "Task") — found via
        # the calls-recall-oracle C# measurement (BACK-730, eighth
        # language): real corpus misses on `GetItemById`/
        # `ShouldForceSequentialOperation` traced to callers silently
        # renamed "T"/"Task" in Jellyfin's `LibraryManager.cs`/
        # `LimitedConcurrencyLibraryScheduler.cs`.
        for i, child in enumerate(kids):
            if _zero_arg(child, 'kind') in _PARAM_LIST_KINDS and i > 0:
                prev = kids[i - 1]
                prev_kind = _zero_arg(prev, 'kind')
                if prev_kind in _NAME_KINDS:
                    return self._get_node_text(prev)
                if prev_kind == 'type_parameter_list' and i > 1 and _zero_arg(kids[i - 2], 'kind') in _NAME_KINDS:
                    return self._get_node_text(kids[i - 2])
        return None

    def _name_via_identifier_kind(self, kids) -> Optional[str]:
        # PRIORITY 2b: no adjacent parameter list — first identifier/name child
        # (classes, fields, variables; excludes field_identifier, see PRIORITY 4)
        for child in kids:
            if _zero_arg(child, 'kind') in ('identifier', 'name', 'constant', 'simple_identifier', 'property_identifier',
                                            'private_property_identifier'):
                return self._get_node_text(child)
        return None

    def _name_via_dot_index(self, kids) -> Optional[str]:
        """Hook: Lua `function table.name(...)` naming (`dot_index_expression`).
        No-op by default — overridden in analyzers/lua.py (BACK-918).
        """
        return None

    def _name_via_method_index(self, kids) -> Optional[str]:
        """Hook: Lua `function table:name(...)` naming (`method_index_expression`).
        No-op by default — overridden in analyzers/lua.py (BACK-918).
        """
        return None

    def _name_via_ruby_special_name(self, kids) -> Optional[str]:
        """Hook: Ruby `setter`/`operator`-kind method naming (`def x=`, `def []`).
        No-op by default — overridden in analyzers/ruby.py (BACK-918).
        """
        return None

    def _name_via_swift_operator_function(self, kids) -> Optional[str]:
        """Hook: Swift operator-overload naming (`static func -(...)`).
        No-op by default — overridden in analyzers/swift.py (BACK-918).
        """
        return None

    def _name_via_scala_operator_function(self, kids) -> Optional[str]:
        """Hook: Scala symbolic-name def naming (`def +(o)`, `def ::(x)`).
        No-op by default — overridden in analyzers/scala.py (BACK-918).
        """
        return None

    def _name_via_type_identifier(self, kids) -> Optional[str]:
        # PRIORITY 3: type_identifier (fallback for structs, classes) — only
        # used if no name was found in declarators.
        for child in kids:
            if _zero_arg(child, 'kind') == 'type_identifier':
                return self._get_node_text(child)
        return None

    def _name_via_field_identifier(self, kids) -> Optional[str]:
        # PRIORITY 4: field_identifier (for struct fields)
        for child in kids:
            if _zero_arg(child, 'kind') == 'field_identifier':
                return self._get_node_text(child)
        return None

    def _get_node_name(self, node) -> Optional[str]:
        """Get the name of a node (function/class/struct name).

        CRITICAL: For functions with return types (C/C++), the tree structure is:
            function_definition:
                type_identifier (return type) - NOT the function name!
                function_declarator (contains actual name)
                    identifier (actual function name!)

        We must search declarators BEFORE looking at type_identifier to avoid
        extracting the return type instead of the function name.

        Tries each `_name_via_*` strategy in priority order (see each
        strategy's own comment for its rationale) and returns the first
        match; `_struct_type_name` is a special case with no name-shaped
        descendant at all, so it's checked before any of them.
        """
        if _zero_arg(node, 'kind') == 'struct_type':
            return self._struct_type_name(node)
        if _zero_arg(node, 'kind') == 'operator_declaration':
            return self._operator_declaration_name(node)
        if _zero_arg(node, 'kind') == 'constructor_definition':
            return self._constructor_definition_name(node)
        if _zero_arg(node, 'kind') == 'init_declaration':
            return 'init'
        if _zero_arg(node, 'kind') in _NAMESPACE_KINDS:
            # The name is a qualified name node (PHP `App\Models`, C# `App.Models`), which
            # no strategy below reads whole; PHP's global `namespace { }` has none (BACK-1636).
            name_node = node.child_by_field_name('name')
            return self._get_node_text(name_node) if name_node is not None else None
        if _zero_arg(node, 'kind') == 'deinit_declaration':
            return 'deinit'
        if _zero_arg(node, 'kind') in (
            'constructor_signature', 'factory_constructor_signature', 'constant_constructor_signature',
        ):
            return self._dart_constructor_name(node)

        # C/C++ `function_definition` names its declarator by grammar field. A
        # child scan cannot tell `std::string Foo::bar()`'s return type from its
        # declarator (both can be qualified_identifier), and reference returns
        # (`const T &Foo::get()`) wrap the declarator in reference_declarator.
        if _zero_arg(node, 'kind') == 'function_definition':
            declarator = node.child_by_field_name('declarator')
            if declarator is not None:
                name = self._find_identifier_in_tree(declarator)
                if name:
                    return name

        kids = _children(node)
        for strategy in (
            # Scala operator-name defs first: the `operator_identifier` right
            # after `def` is unambiguously the name, but for `def +(o) = o` /
            # `def ::(x) = this` an identifier in the body/params would
            # otherwise be grabbed by _name_via_identifier_kind before this
            # ran (gated on language, so no cost/risk for other languages).
            self._name_via_scala_operator_function,
            self._name_via_declarator,
            self._name_via_param_adjacent,
            self._name_via_identifier_kind,
            self._name_via_dot_index,
            self._name_via_method_index,
            self._name_via_ruby_special_name,
            self._name_via_swift_operator_function,
            self._name_via_type_identifier,
            self._name_via_field_identifier,
        ):
            name = strategy(kids)
            if name:
                return name
        return None

    def _find_identifier_in_tree(self, node) -> Optional[str]:
        """Recursively search for an identifier in a node tree.

        Used to extract names from deeply nested declarators.
        Example: pointer_declarator → function_declarator → identifier

        BACK-451: C++ in-line member functions parse their name as a
        ``field_identifier`` inside the ``function_declarator`` (a free
        function uses a plain ``identifier``). Without it here, every C++
        class method returned no name and was silently dropped from the
        structure entirely — invisible to ``--outline`` and ``Class.method``
        extraction alike.

        BACK-421 part 2: an out-of-line C++ method definition
        (``int Widget::compute(int x) { ... }``) declarator-nests a
        ``qualified_identifier`` (``namespace_identifier`` "Widget", ``::``,
        ``identifier`` "compute"). Plain recursion would find the innermost
        identifier-kind child and return bare "compute", silently dropping
        the class association. Joining every identifier-shaped child of a
        ``qualified_identifier`` with "::" preserves it as "Widget::compute".

        BACK-641: C++ operator overloads and destructors name-node as
        ``operator_name`` (whole-node text e.g. "operator==") and
        ``destructor_name`` (whole-node text e.g. "~Ref") respectively —
        neither is an ``identifier``/``field_identifier``. Without them
        here, an out-of-line ``Vector2::operator==`` collapsed to bare
        "Vector2" (the qualifier only), colliding with the constructor and
        every other operator on the type; an inline ``~Ref() { ... }``
        recursed past ``destructor_name`` into its inner ``identifier``
        child and returned bare "Ref" (dropping the "~"), again colliding
        with the constructor. Found via the C++ sideeffects-recall-oracle
        loop (BACK-547 fourth language) while sanity-checking constructor/
        destructor coverage before trusting any recall numbers.
        """
        if _zero_arg(node, 'kind') in ('operator_name', 'destructor_name'):
            return self._get_node_text(node)

        # Conversion operator (`operator bool() const`): the name is everything
        # before the parameter list, whitespace-normalized.
        if _zero_arg(node, 'kind') == 'operator_cast':
            text = self._get_node_text(node)
            for child in _children(node):
                if _zero_arg(child, 'kind') == 'abstract_function_declarator':
                    text = text[:_zero_arg(child, 'start_byte') - _zero_arg(node, 'start_byte')]
                    break
            return ' '.join(text.split())

        if _zero_arg(node, 'kind') == 'qualified_identifier':
            parts = []
            for child in _children(node):
                kind = _zero_arg(child, 'kind')
                if kind in (
                    'identifier', 'namespace_identifier', 'field_identifier',
                    'type_identifier', 'operator_name', 'destructor_name',
                ):
                    parts.append(self._get_node_text(child))
                elif kind in ('template_type', 'template_function'):
                    # `Box<T>::get` -> `Box::get`: template arguments are not part of the name.
                    name_node = child.child_by_field_name('name')
                    if name_node is not None:
                        parts.append(self._get_node_text(name_node))
                elif kind in ('qualified_identifier', 'operator_cast'):
                    # `a::B::c` nests; `L::operator bool` ends in a conversion operator.
                    inner = self._find_identifier_in_tree(child)
                    if inner:
                        parts.append(inner)
            if parts:
                return '::'.join(parts)

        # Check current node
        if _zero_arg(node, 'kind') in ('identifier', 'name', 'simple_identifier', 'field_identifier'):
            return self._get_node_text(node)

        # Search children recursively
        for child in _children(node):
            # Skip pointer/reference symbols and parameter lists
            if _zero_arg(child, 'kind') in ('*', '&', 'parameter_list', 'parameters'):
                continue

            name = self._find_identifier_in_tree(child)
            if name:
                return name

        return None

    def _signature_head(self, node) -> str:
        """The node's text up to the start of its body or initializer list (all of it if it has neither)."""
        ends = [c for c in _children(node) if _zero_arg(c, 'kind') in _SIGNATURE_END_KINDS]
        body = node.child_by_field_name('body') if hasattr(node, 'child_by_field_name') else None
        if body is not None:
            ends.append(body)
        if not ends:
            return self._get_node_text(node)
        end = min(_zero_arg(c, 'start_byte') for c in ends)
        return self._get_text_span(_zero_arg(node, 'start_byte'), end)

    @staticmethod
    def _signature_paren(head: str, name: Optional[str]) -> int:
        """Index of the `(` that opens the parameter list in a declaration's head text.

        The first `(` is not always it: a GNU attribute before the name carries its own
        (`static __attribute__((noinline)) void f(int a)`), so look for the function's own
        name followed by `(` first (BACK-2150), then fall back to the first one.
        """
        if name:
            found = re.search(r'(?<![A-Za-z0-9_])' + re.escape(name.rsplit('.', 1)[-1]) + r'\s*\(', head)
            if found:
                return found.end() - 1
        return head.index('(')

    def _get_signature(self, node) -> str:
        """Get function signature (parameters and return type only).

        CRITICAL (BACK-413): some grammars attach more than one parameter_list
        to a single method node — Go methods carry a receiver parameter_list
        before the name AND, for multi-value returns, a tuple-shaped
        parameter_list after the real params (`func (s *T) F() (int, error)`).
        Blindly taking the last parameter_list child (old behavior) grabs the
        tuple-return list instead of the actual arguments. The real params are
        always the parameter_list immediately after the name (see
        _get_node_name), so that pairing is used here too.
        """
        kids = _children(node)
        params_text = ''
        return_type = ''

        for i, child in enumerate(kids):
            if _zero_arg(child, 'kind') in _PARAM_LIST_KINDS and i > 0 and _zero_arg(kids[i - 1], 'kind') in _NAME_KINDS:
                params_text = self._get_node_text(child)
                break

        if not params_text:
            # No name-adjacent parameter list found (e.g. anonymous
            # functions/lambdas) — fall back to the first one present.
            for child in kids:
                if _zero_arg(child, 'kind') in _PARAM_LIST_KINDS:
                    params_text = self._get_node_text(child)
                    break

        for child in kids:
            if _zero_arg(child, 'kind') in ('return_type', 'type'):
                return_type = ' -> ' + self._get_node_text(child).strip(': ')

        if params_text:
            return _one_line_signature(params_text + return_type)

        # Fallback: the declaration text up to its body, whitespace-collapsed --
        # not the node's first line, which leaks a same-line body (`) {`,
        # `= x + 1`, `{ a * 2 }`) and cuts a multi-line parameter list short.
        text = self._signature_head(node)
        first_line = ' '.join(text.split())

        # Remove common prefixes (def, func, fn, function, etc.)
        for prefix in ['def ', 'func ', 'fn ', 'function ', 'async def ', 'pub fn ', 'fn ', 'async fn ']:
            if first_line.startswith(prefix):
                first_line = first_line[len(prefix):]
                break

        # Extract just the signature part (name + params + return)
        # Remove the name to leave just params + return type
        if '(' in first_line:
            name_end = self._signature_paren(first_line, self._get_node_name(node))
            signature = first_line[name_end:].rstrip(':{').strip()
            return signature

        # No parens at all — e.g. Ruby's paren-less method defs (`def human?`
        # ... `end`) — there is no parameter signature to show; the
        # remaining text is just the name again, which callers (e.g.
        # display/outline.py's _build_item_display, which concatenates
        # name+signature) would otherwise render as a duplicated name like
        # `human?human?` (BACK-431 tier A real-corpus dogfood audit: found
        # via real Discourse source, app/models/user.rb).
        return ''

    def _get_nesting_depth(self, node) -> int:
        """Return maximum nesting depth within a function node."""
        if not node:
            return 0
        _, depth = calculate_complexity_and_depth(node, node_text=self._get_node_text)
        return int(depth)

    def _calculate_complexity(self, node) -> int:
        """Return cyclomatic complexity for a function node."""
        if not node:
            return 1
        complexity, _ = calculate_complexity_and_depth(node, node_text=self._get_node_text)
        return int(complexity)

    def _calculate_complexity_and_depth(self, node) -> tuple:
        """Compute cyclomatic complexity and max nesting depth."""
        return calculate_complexity_and_depth(node, node_text=self._get_node_text)

    def _callee_name_generic(self, call_node) -> Optional[str]:
        return self._callee_name_from_node(call_node.child(0))

    def _callee_name_from_node(self, callee_node) -> Optional[str]:
        # Shared with nav (core/callees/generic.py, BACK-1279): identifiers, member
        # access, splat, turbofish, parenthesized, prefix and chained/IIFE callees.
        # The index keeps the full receiver text for chained calls (`a.b().c`).
        return callee_name_from_node(
            callee_node, self._get_node_text,
            call_node_types=CALL_NODE_TYPES, chain_receiver=CHAIN_FULL,
        )

    def _get_callee_name(self, call_node) -> Optional[str]:
        """The call's callee name on one line (BACK-1489)."""
        return one_line_callee(self._raw_callee_name(call_node))

    def _raw_callee_name(self, call_node) -> Optional[str]:
        """Extract the callee name from a call expression node.

        Call shapes owned by a specific grammar (PHP `$o->m()`, Java
        `method_invocation`, Ruby `call`, `new` expressions, Scala infix, ...) live
        in `core/callees` and are shared with the ast:// nav path (BACK-1279);
        `KIND_EXTRACTORS` maps the node kind to its extractor. Everything else --
        identifiers, member access, splats, turbofish, parenthesized, chained
        callees -- goes through the language-neutral tail in
        `core/callees/generic.py`. The index keeps the full receiver text of a
        chained call (`a.b().c`); nav collapses it to `.c`.

        Walker-level shapes (GDScript `attribute_call`, Dart `argument_part`) are named
        by a per-analyzer hook registered in `CALLEE_KIND_HOOKS`; they project from
        the shared `CallSite` decoders (BACK-1309, BACK-1280).
        """
        if not _zero_arg(call_node, 'child_count'):
            return None
        kind = _zero_arg(call_node, 'kind')
        # C++ mfp declaration (BACK-745); Swift subscript, function reference, `-(x)`, `defer` (BACK-2074)
        if is_misparsed_call(kind, call_node, self._get_node_text):
            return None
        # Language-specific call shapes shared with nav (PHP, Java, Scala, Swift, ...):
        # one implementation in core/callees (BACK-1279).
        handled, name = extract_by_kind(
            kind, call_node, self._get_node_text,
            call_node_types=CALL_NODE_TYPES, chain_receiver=CHAIN_FULL,
        )
        if handled:
            return name
        handler_name = self.CALLEE_KIND_HOOKS.get(kind)
        if handler_name is not None:
            return getattr(self, handler_name)(call_node)
        return self._callee_name_generic(call_node)

    def _implicit_call_nodes(self, func_node) -> List[Any]:
        """Hook: nodes that are call sites but not call-expression nodes
        (BACK-1297/1299), one per occurrence.

        No-op by default — overridden in analyzers/ruby.py, where a receiver-
        less, argument-less call (`used`) parses as a bare `identifier`. Both
        the analyzer walk (`_complexity_depth_and_calls`) and the ast:// nav
        path read this one hook, names and lines alike.
        """
        return []

    def _function_scope_has_own_entry(self, node) -> bool:
        """Whether a nested FUNCTION_NODE_TYPES node gets its own structure entry.

        True for every language except where a node kind is shared with
        anonymous forms that never get an entry (Lua: BACK-1313). Returning
        False makes the enclosing function's walk expand into the node so its
        calls are not lost.
        """
        return True

    def _occluded_body_starts(self, children) -> Optional[Set[int]]:
        """Start bytes of function bodies that are disjoint siblings of their signature.

        `children` is a node's `(child, kind)` pairs. None when no sibling is a
        FUNCTION_NODE_TYPES node with a paired body (every language but Dart).
        """
        occluded: Optional[Set[int]] = None
        for sibling, sibling_kind in children:
            if sibling_kind in FUNCTION_NODE_TYPES:
                paired_body = self._function_end_node(sibling)
                if paired_body is not sibling:
                    if occluded is None:
                        occluded = set()
                    occluded.add(_zero_arg(paired_body, 'start_byte'))
        return occluded

    def _complexity_depth_and_calls(self, func_node, call_lines: Optional[Dict[str, List[int]]] = None
                                    ) -> Tuple[int, int, List[str]]:
        """Compute complexity, nesting depth, and callee names in one subtree walk.

        BACK-2714: every call node's start line is recorded per callee name (``calls`` keeps one
        entry per name, first-seen order) and merged into ``call_lines`` when the caller passes one:
        the one owner of a function's call lines, read by ``calls --callers`` records.

        `_build_function_dict` used to call `calculate_complexity_and_depth`
        and a separate calls-only walker back to back — two independent full
        walks of the same function-body subtree via `node_children`. Profiling
        a real 11K-file TypeScript repo (BACK-489) showed this pair dominates
        `reveal architecture`'s cost for large repos even after fixing the
        double-parse-per-file bug: `node_children` alone accounted for 88s of
        self time across 94M calls. Merging into one traversal halves that.

        Traversal order is document order (reversed children pushed onto a
        stack, so pop order is document order), identical to the retired
        calls-only walker; complexity/depth are
        order-independent aggregates, computed alongside using the same decision/
        nesting-type rules as `calculate_complexity_and_depth`.

        BACK-490: a nested node whose kind is in `FUNCTION_NODE_TYPES` is a
        leaf for this walk — its own body is not expanded here. Every
        `FUNCTION_NODE_TYPES` node anywhere in the tree already gets its own
        top-level entry (and its own call to this method) via
        `_find_nodes_by_type`'s whole-tree scan, so expanding into it here
        would double-count its decisions/calls into the enclosing function
        too (confirmed live across Python/Ruby/Rust/JS: a wrapper containing
        only a nested named function reported the same complexity as the
        nested function itself). Anonymous closures/lambdas/arrow functions
        that never get their own entry (not in `FUNCTION_NODE_TYPES`) are
        deliberately NOT stopped at — their contribution should keep bleeding
        into the enclosing function, since they have no separate identity in
        the output.
        """
        decision_count = 0
        max_depth = 0
        calls: List[str] = []
        lines_of: Dict[str, List[int]] = {}  # callee -> its call lines; also the walk's seen set

        # Stack entries: (node, parent_kind, depth). parent_kind is None only
        # for func_node's direct children — mirrors calculate_complexity_and_depth's
        # (node, None, 0) seed (func_node itself is never itself checked as a
        # decision/call node, only its descendants are). The top-level push is
        # intentionally NOT reversed (matching the retired calls-only walker's
        # top-level seed; only the recursive step reverses) so `calls` order
        # is unchanged.
        # BACK-1865: every node's kind is read once, when it is pushed, and rides
        # the stack entry; the getter is resolved once per walk (all nodes share
        # a class), not once per read.
        kind_of = zero_arg_getter(type(func_node), 'kind')
        child_count_of = zero_arg_getter(type(func_node), 'child_count')
        start_of = zero_arg_getter(type(func_node), 'start_position')
        stack: List[Tuple[Any, Optional[str], int, str]] = []
        for child in _children(func_node):
            child_kind = kind_of(child)
            stack.append((child, None, 1 if is_nesting(child_kind, child) else 0, child_kind))
        while stack:
            node, parent_kind, depth, kind = stack.pop()
            if depth > max_depth:
                max_depth = depth

            if kind in CALL_NODE_TYPES:
                name = self._get_callee_name(node)
                if name:
                    _note_call(calls, lines_of, name, start_of(node).row + 1)
            if is_decision(kind, parent_kind, node, self._get_node_text):
                decision_count += 1

            if kind in FUNCTION_NODE_TYPES and self._function_scope_has_own_entry(node):
                continue

            children = []
            for i in range(child_count_of(node)):
                child = node.child(i)
                children.append((child, kind_of(child)))
            # BACK-760 (Dart): a nested named local function
            # (`local_function_declaration > lambda_expression >
            # function_signature, function_body`) is the ONE shape in this
            # program where the FUNCTION_NODE_TYPES stop-condition above
            # doesn't actually stop the walk from seeing the nested
            # function's body — Dart's function_signature/function_body
            # pair are disjoint SIBLINGS (see `_function_end_node`'s
            # docstring), so `continue`-ing at the signature leaves its
            # paired body as an ordinary, unguarded sibling of `node`'s
            # OTHER children, which the walk below would otherwise descend
            # into and double-count: every call inside the nested function
            # would be credited to BOTH its own scope (via its own
            # top-level entry) AND every enclosing scope on the path
            # (unbounded cascading, unlike any other language measured in
            # this program — confirmed via a direct repro, `nested()`
            # containing `void inner() { innerCall(); }` originally
            # reported `innerCall` in both `nested`'s and `inner`'s own
            # calls list). `_function_end_node` is a no-op (returns the
            # same node) for every other language's FUNCTION_NODE_TYPES
            # shape, so this exclusion costs nothing and changes nothing
            # for them.
            occluded_bodies = self._occluded_body_starts(children)

            for child, child_kind in reversed(children):
                if occluded_bodies is not None and _zero_arg(child, 'start_byte') in occluded_bodies:
                    continue
                child_depth = depth + 1 if is_nesting(child_kind, child) else depth
                stack.append((child, kind, child_depth, child_kind))

        for node in self._implicit_call_nodes(func_node):
            _note_call(calls, lines_of, self._get_node_text(node), _zero_arg(node, 'start_position').row + 1)
        _merge_call_lines(call_lines, lines_of)
        return decision_count + 1, max_depth, calls
