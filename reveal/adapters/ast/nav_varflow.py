"""Variable flow tracking: VarFlowWalker, var_flow, all_var_flow, render_var_flow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Dict, Iterable, List, Optional, Tuple
from ...core import drive_visits, node_children as _children
from ...core.treesitter_compat import iter_tree
from ...core.node_taxonomy import IMPORT_NODES, import_bound_names
from .nav_varflow_elixir import ELIXIR_KINDS, elixir_visits
from .node_taxonomy import (
    FOR_NODES, FOR_EXPRESSION_NODES, FOR_EACH_NAME_VALUE_NODES,
    FOR_RANGE_LOOP_NODES, IF_WHILE_NODES, MATCH_EXPRESSION_NODES,
    MEMBER_ACCESS_NODES as _MEMBER_ACCESS_KINDS,
)


# C/C++ declarator kinds that bind a name without an initializer (BACK-1407).
# init_declarator and function_declarator (prototypes) are deliberately absent.
_C_BARE_DECLARATORS = frozenset({
    'identifier', 'pointer_declarator', 'array_declarator',
    'reference_declarator', 'parenthesized_declarator',
})


def _is_variable_identifier(node: Any, kind: str) -> bool:
    """Variable terminals, including GDScript's declaration-only name leaf."""
    if kind in ('identifier', 'variable_name', 'simple_identifier', 'IDENTIFIER',
                'shorthand_property_identifier_pattern'):
        return True
    if kind != 'name':
        return False
    parent = node.parent
    if parent is None or parent.type != 'variable_statement':
        return False
    name = parent.child_by_field_name('name')
    return name is not None and _start_pos(name) == _start_pos(node)


@dataclass(frozen=True)
class _DeclShape:
    """One grammar's declaration-with-initializer node shape (BACK-431 Issue C).

    Replaces a growing elif chain of per-language branches with one table:
    the knowledge "Rust declares via `let_declaration` with fields
    `pattern`/`value`" is data, not control flow. Mirrors the precedent set
    by ``_ImportSpec``/``_GenericTreeSitterImportExtractor``.

    write_field/read_field name the node's own tree-sitter fields for the
    declared name / initializer, when the grammar exposes them at all.
    missing_name/missing_value name a VarFlowWalker method to call when the
    corresponding field lookup returns None — either because the grammar
    never has that field (Kotlin's fieldless `property_declaration`) or
    only sometimes does (C#'s valueless `variable_declarator`). positional
    names a method that owns the whole node when the grammar exposes no
    fields at all (Dart/Zig); write_field/read_field are unused
    in that case.
    """

    write_field: Optional[str] = None
    read_field: Optional[str] = None
    # The declared name takes the walk's context instead of WRITE: a defaulted
    # parameter is bound by the caller like a plain one, so in a function's own
    # parameter list (walked READ) it is an input, and in a lambda's bound
    # parameters (walked WRITE) a binding (BACK-2555).
    name_follows_context: bool = False
    missing_name: Optional[str] = None
    missing_value: Optional[str] = None
    positional: Optional[str] = None


_DECL_SHAPES: Dict[str, _DeclShape] = {
    # C#/Java/JS/TS declaration-with-initializer: `var x = f();`, `let x =
    # f();`, `final int x = f();` (BACK-411). C#'s variable_declarator omits
    # the 'value' field entirely for valueless decls.
    'variable_declarator': _DeclShape(
        write_field='name', read_field='value', missing_value='_csharp_missing_value',
    ),
    # Swift `var x = f()`/`let x = f()` shares variable_declarator's name/value
    # shape. Kotlin's node of the same name exposes no fields at all — the
    # identifier is wrapped in a positional 'variable_declaration' child
    # (BACK-431 Issue G smoke-tier audit).
    'property_declaration': _DeclShape(
        write_field='name', read_field='value', missing_name='_kotlin_missing_name',
    ),
    # Go `x := f()` (BACK-411).
    'short_var_declaration': _DeclShape(write_field='left', read_field='right'),
    # Rust `let x = f();` (BACK-411).
    'let_declaration': _DeclShape(write_field='pattern', read_field='value'),
    # Scala `val x = f()` / `var x = f()` — same pattern/value shape as Rust
    # (BACK-431 Issue G smoke-tier audit).
    'val_definition': _DeclShape(write_field='pattern', read_field='value'),
    'var_definition': _DeclShape(write_field='pattern', read_field='value'),
    # C/C++ `int x = f();` (found via BACK-422 conformance-matrix pilot).
    'init_declarator': _DeclShape(write_field='declarator', read_field='value'),
    # Dart `final x = f();` / `var x = f();` — no fields at all (BACK-431
    # Issue G smoke-tier audit).
    'initialized_variable_definition': _DeclShape(positional='_walk_dart_var_decl'),
    # GDScript's declared 'name' leaf and initializer are grammar fields.
    'variable_statement': _DeclShape(write_field='name', read_field='value'),
    # Zig `const x = f();` / `var x = f();` — no fields at all (BACK-431
    # Issue G smoke-tier audit).
    'VarDecl': _DeclShape(positional='_walk_zig_var_decl'),
    # Scala for-comprehension generator (`x <- expr`) / binding (`x = expr`)
    # — no fields at all; a bare boolean guard (`if cond`, wrapped in its
    # own `guard` child) binds nothing. Found via real gitbucket source
    # (WebHookService.scala's callIssuesWebHook): `repoOwner <- users.get(...)`
    # was tracked but mislabeled READ instead of WRITE at its own binding
    # site (BACK-431 tier A real-corpus dogfood audit).
    'enumerator': _DeclShape(positional='_walk_scala_enumerator'),
    # Go func literal: its parameters bind names inside the literal (BACK-1408).
    'func_literal': _DeclShape(positional='_walk_closure'),
    'lambda': _DeclShape(positional='_walk_closure'),
    'arrow_function': _DeclShape(positional='_walk_closure'),
    'lambda_expression': _DeclShape(positional='_walk_closure'),
    'closure_expression': _DeclShape(positional='_walk_closure'),
    'lambda_literal': _DeclShape(positional='_walk_closure'),
    'catch_clause': _DeclShape(positional='_walk_catch'),
    'as_pattern': _DeclShape(write_field='alias'),
    'default_parameter': _DeclShape(write_field='name', read_field='value',
                                    name_follows_context=True),
    'typed_default_parameter': _DeclShape(write_field='name', read_field='value',
                                          name_follows_context=True),
    'assignment_pattern': _DeclShape(write_field='left', read_field='right',
                                     name_follows_context=True),
    'object_assignment_pattern': _DeclShape(write_field='left', read_field='right',
                                            name_follows_context=True),
    'for_in_clause': _DeclShape(write_field='left', read_field='right'),
    'range_clause': _DeclShape(write_field='left', read_field='right'),
    'list_comprehension': _DeclShape(positional='_walk_comprehension'),
    'set_comprehension': _DeclShape(positional='_walk_comprehension'),
    'dictionary_comprehension': _DeclShape(positional='_walk_comprehension'),
    'generator_expression': _DeclShape(positional='_walk_comprehension'),
    # Java `x instanceof T name` / C# `x is T name`: `name` is a pattern binding
    # (BACK-1408). Without a binding, a plain walk of the children.
    'instanceof_expression': _DeclShape(positional='_walk_pattern_binding'),
    'declaration_pattern': _DeclShape(positional='_walk_pattern_binding'),
}


def _lua_assignment_sides(n: Any) -> tuple:
    """Lua's assignment_statement exposes no fields at all — targets are a
    positional 'variable_list' child (supports multi-assign, `local ok,
    result = pcall(...)`), values an 'expression_list' (BACK-431 Issue G
    smoke-tier audit)."""
    left = right = None
    for child in _children(n):
        if child.type == 'variable_list':
            left = child
        elif child.type == 'expression_list':
            right = child
    return left, right


def _positional_assignment_sides(n: Any) -> tuple:
    """Kotlin/Swift (`assignment`) and Zig (`AssignExpr`) reassignment
    have positional target/operator/value children
    and no 'left'/'right' fields — unlike Python/JS/TS/C# whose `assignment`/
    `assignment_expression` expose the fields (BACK-476). The declaration
    form (`var x = ...`) is handled separately via _DECL_SHAPES; this is only
    the bare reassignment."""
    named = [child for child in _children(n) if child.is_named]
    if len(named) >= 2:
        return named[0], named[-1]
    return None, None


# Zig assignment operators (pack 1.25 grammar, BACK-2540). That grammar parses a plain
# assignment (`x = y`, `self.f += 1`, `_ = y`) as a keyword-less `variable_declaration`
# whose operator is an anonymous token, and a declaration (`const x = y`) as one with a
# `const`/`var` token. JS/TS, C#, Kotlin and Lua use the kind too, but there the `=` sits
# inside a variable_declarator, an assignment_statement or the parent property_declaration,
# and no `const`/`var` token has a direct identifier sibling, so the shape below is Zig's.
_ZIG_ASSIGNMENT_OPERATORS = frozenset({
    '=', '+=', '-=', '*=', '/=', '%=', '<<=', '>>=', '&=', '|=', '^=',
    '+%=', '-%=', '*%=', '+|=', '-|=', '*|=', '<<|=',
})


def zig_variable_declaration_role(n: Any) -> Optional[str]:
    """'declare' or 'assign' for a Zig 1.25 `variable_declaration`, None for any other node."""
    if n.type != 'variable_declaration':
        return None
    kinds = [child.type for child in _children(n)]
    if ('const' in kinds or 'var' in kinds) and 'identifier' in kinds:
        return 'declare'
    if any(kind in _ZIG_ASSIGNMENT_OPERATORS for kind in kinds):
        return 'assign'
    return None


# Zig 1.25 `variable_declaration` by role: a declaration walks as the legacy VarDecl does,
# an assignment as the legacy AssignExpr does (_walk_zig_assignment).
_ZIG_VARIABLE_SHAPES = {
    'declare': _DeclShape(positional='_walk_zig_var_decl'),
    'assign': _DeclShape(positional='_walk_zig_assignment'),
}


def _decl_shape(n: Any, ntype: str) -> Optional['_DeclShape']:
    """The _DECL_SHAPES row for a node, or Zig 1.25's row for its variable_declaration role."""
    shape = _DECL_SHAPES.get(ntype)
    if shape is None and ntype == 'variable_declaration':
        shape = _ZIG_VARIABLE_SHAPES.get(zig_variable_declaration_role(n) or '')
    return shape


def zig_assignment_target(n: Any) -> Optional[Any]:
    """The target of a Zig 1.25 assignment (a keyword-less `variable_declaration`), else None."""
    return _zig_assignment_parts(n)[0] if zig_variable_declaration_role(n) == 'assign' else None


def _zig_assignment_parts(n: Any) -> tuple:
    """(target, value, augmented) of a Zig 1.25 keyword-less `variable_declaration`."""
    named = [child for child in _children(n) if child.is_named]
    operator = next((child for child in _children(n)
                     if child.type in _ZIG_ASSIGNMENT_OPERATORS), None)
    target, value = (named[0], named[-1]) if len(named) >= 2 else (None, None)
    return target, value, operator is not None and operator.type != '='


@dataclass(frozen=True)
class _AssignShape:
    """One grammar's fieldless assignment-node shape (BACK-478 move 1 step 3).

    Mirrors _DeclShape's role for declarations. Most grammars (Python,
    JS/TS, C#, Go) expose 'left'/'right' fields directly and never reach a
    row here — resolve_assignment_sides only consults this table once the
    field lookup comes back empty. Keyed by node *kind*, not language: Lua
    and Go both parse to 'assignment_statement', but only Lua's is fieldless,
    so Go silently never reaches its row's fallback.
    """

    missing_sides: Optional[Callable[[Any], tuple]] = None


_ASSIGN_SHAPES: Dict[str, _AssignShape] = {
    'assignment_statement': _AssignShape(missing_sides=_lua_assignment_sides),
    'assignment': _AssignShape(missing_sides=_positional_assignment_sides),
    'AssignExpr': _AssignShape(missing_sides=_positional_assignment_sides),  # Zig
}


# Subscript kinds whose container and index are grammar fields; a kind may map to several grammars'
# field pairs (JS/TS `object`/`index`, C++ `argument`/`indices`, Go `operand`/`index`, ...).
_FIELDED_SUBSCRIPTS = {
    'subscript': (('value', 'subscript'),),
    'subscript_expression': (('object', 'index'), ('argument', 'indices')),
    'array_access': (('array', 'index'),),
    'index_expression': (('operand', 'index'),),
    'element_access_expression': (('expression', 'subscript'),),
    'element_reference': (('object', None),),
    'bracket_index_expression': (('table', 'field'),),
}
# Grammars with no field names: the first named child is the container, the second the index
# (PHP `subscript_expression`, Rust `index_expression`).
_POSITIONAL_SUBSCRIPTS = frozenset({'subscript_expression', 'index_expression'})


def _fielded_subscript_parts(node: Any) -> Optional[tuple]:
    """(container, index) of ``container[index]`` when the grammar names or orders both, else None."""
    for container_field, index_field in _FIELDED_SUBSCRIPTS.get(node.type, ()):
        container = node.child_by_field_name(container_field)
        if container is not None:
            return container, node.child_by_field_name(index_field) if index_field else None
    named = [c for c in _children(node) if c.is_named]
    if node.type in _POSITIONAL_SUBSCRIPTS and named:
        return named[0], named[1] if len(named) > 1 else None
    if node.type == 'directly_assignable_expression':  # Kotlin `container[index] = v`
        suffix = [c for c in named if c.type == 'indexing_suffix']
        if suffix and named[0] is not suffix[0]:
            return named[0], suffix[0]
    return None


def resolve_assignment_sides(n: Any, ntype: str) -> tuple:
    """Return (left, right) nodes for an assignment/augmented-assignment node.

    Most grammars expose 'left'/'right' fields directly; the remaining
    per-grammar fallback shapes (BACK-431 Issue G, BACK-476) live in
    _ASSIGN_SHAPES, table-driven the same way _DECL_SHAPES covers
    declarations (BACK-478 move 1 step 3) instead of an elif chain.

    Shared by VarFlowWalker._walk_assignment and nav_keys._walk (BACK-456) —
    previously nav_keys reimplemented only the fielded case and silently
    lacked the Lua fallback.
    """
    left = n.child_by_field_name('left')
    right = n.child_by_field_name('right')
    if left is None and right is None:
        shape = _ASSIGN_SHAPES.get(ntype)
        if shape and shape.missing_sides:
            left, right = shape.missing_sides(n)
    return left, right


def _is_augmented_assignment(n: Any, ntype: str, get_text: Callable) -> bool:
    """Operator detection for fielded and positional assignment grammars."""
    if ntype in ('augmented_assignment', 'augmented_assignment_expression',
                 'compound_assignment_expr'):
        return True
    op = n.child_by_field_name('operator')
    if op is None and ntype == 'AssignExpr':
        op = next((child for child in _children(n)
                   if child.type == 'AssignOp'), None)
    if op is not None:
        return bool(get_text(op) != '=')
    # Go's assignment_statement has an unnamed middle operator token.
    return bool(n.child_count == 3 and not n.child(1).is_named
                and n.child(1).type != '=')


# What a visit leaves to do: (node, context) pairs, in order.
_Visits = Iterable[Tuple[Any, str]]


@dataclass
class VarFlowWalker:
    """Var-flow walker with write/condition context propagation.

    Promotes the nested-closure structure of the original _walk_var into
    independently-testable methods while preserving identical semantics.
    """

    var_name: str
    from_line: int
    to_line: int
    get_text: Callable
    events: List[Dict[str, Any]] = field(default_factory=list)
    own_name_pos: Optional[tuple] = None
    binding_scope: Optional[tuple] = None

    def walk(self, n: Any, c: str) -> None:
        """Visit *n* and everything under it in source order, at any nesting depth (``drive_visits``)."""
        drive_visits(self._visit, n, c)

    def _visit(self, n: Any, c: str) -> Optional[_Visits]:
        ntype = n.type
        line = n.start_point.row + 1

        if (n.end_point.row + 1 < self.from_line or line > self.to_line
                or ntype == 'type'):
            return None

        if ntype in IMPORT_NODES:
            return self._walk_import(n)

        # Terminal-identifier matches and per-language "this name is not a
        # variable" exclusions (member access, JSX tags, annotations, Zig
        # suffix chains) are handled first; each fully consumes the node.
        excluded = self._visit_excluded(n, ntype, line, c)
        return excluded if excluded is not None else self._dispatch(n, ntype, c)

    def _visit_excluded(self, n: Any, ntype: str, line: int, c: str) -> Optional[_Visits]:
        """Terminal-identifier match + per-language member-access/tag/annotation
        exclusions: what is left to visit under such a node, None for any other node.

        This is the read/write-event mirror of the descent exclusions in
        _collect_identifier_names — direct --varflow queries reach var_flow()
        without going through that candidate pass, so the same "not a variable"
        knowledge has to be applied here too (BACK-431 feature-breadth pass)."""
        if _is_variable_identifier(n, ntype) and self.get_text(n) == self.var_name:
            pos = (n.start_point.row, n.start_point.column)
            if pos == self.own_name_pos:
                return []
            if self.from_line <= line <= self.to_line:
                event = {'kind': c, 'line': line, 'node': n}
                if self.binding_scope is not None:
                    event['binding_scope'] = self.binding_scope
                self.events.append(event)
            return []

        if ntype in _MEMBER_ACCESS_KINDS:
            # A member/method name (the non-base segment of `obj.field`/
            # `obj:method()`) is not an independent variable, even when its
            # text happens to collide with a real local elsewhere in scope
            # (found via real Kong source, kong/concurrency.lua: `opts.timeout`
            # falsely contributed a READ event to the unrelated `local
            # timeout = ...` variable one line away, BACK-431 feature-breadth
            # pass). _collect_identifier_names already excludes these from
            # --deps/--boundary's candidate-name pass; this mirrors that
            # exclusion for direct --varflow queries, which go straight to
            # var_flow() and never go through that candidate pass.
            return [(child, c) for child in _member_access_children(n)]

        if ntype == 'SuffixExpr':
            # Zig's chain-of-any-length member access/calls live inside one
            # node's children rather than nesting (see
            # _zig_suffix_expr_walkable_children) — mirrors the
            # _MEMBER_ACCESS_KINDS exclusion above for --varflow's direct
            # queries (BACK-431 feature-breadth pass).
            return [(child, c) for child in _zig_suffix_expr_walkable_children(_children(n))]

        skipped = _non_variable_children(n, self.get_text)
        if skipped:
            # A lowercase JSX tag (`<div>`) or a Java annotation's type name
            # (`@Override`) is not a variable — but sibling attributes/arguments
            # (`className={x}`, `@SuppressWarnings("x")`) are real reads and must
            # still be walked, so this can't just `return` the way
            # _MEMBER_ACCESS_KINDS does. Mirrors _collect_identifier_names's
            # exclusion for --varflow's direct queries (BACK-431 feature-breadth
            # pass). Compare by position, not object identity — tree-sitter node
            # wrappers are not guaranteed stable across separate _children() calls.
            skip_positions = {_start_pos(part) for part in skipped}
            if ntype in _PATTERN_BINDING_KINDS:
                return self._walk_pattern_binding(n, skip_positions)  # C# `is Type name`
            return [(child, c) for child in _children(n) if _start_pos(child) not in skip_positions]

        return None

    def _dispatch(self, n: Any, ntype: str, c: str) -> _Visits:
        """Route a non-excluded node to its structural handler by grammar kind."""
        elixir = elixir_visits(n, ntype, c, self.get_text) if ntype in ELIXIR_KINDS else None
        if elixir is not None:
            return elixir
        if ntype in ('assignment', 'augmented_assignment',
                     'assignment_expression', 'augmented_assignment_expression',
                     'assignment_statement', 'compound_assignment_expr', 'AssignExpr'):
            return self._walk_assignment(n, ntype, c)
        elif ntype == 'named_expression':
            return self._walk_named_expression(n)
        elif (shape := _decl_shape(n, ntype)) is not None:
            # Declaration-with-initializer, table-driven across all covered
            # grammars (BACK-431 Issue C) — see _DECL_SHAPES for per-language
            # field names and fallback strategies.
            return self._walk_decl_shape(n, shape, c)
        elif ntype == 'declaration' and n.child_by_field_name('declarator') is not None:
            return self._walk_c_declaration(n)
        elif ntype in FOR_NODES:
            # for_statement / C#/PHP foreach_statement / JS-TS for_in_statement —
            # all share the 'left'/'right' field shape (BACK-431).
            return self._walk_for(n, c, 'left', 'right')
        elif ntype in FOR_EXPRESSION_NODES:
            # Rust `for x in y { }` uses pattern/value fields, not left/right
            # (BACK-430) — same shape as for_statement, different field names.
            return self._walk_for(n, c, 'pattern', 'value')
        elif ntype in FOR_EACH_NAME_VALUE_NODES:
            # Java `for (T x : items)` — loop var is the 'name' field, iterable
            # is 'value' (BACK-431).
            return self._walk_for(n, c, 'name', 'value')
        elif ntype in FOR_RANGE_LOOP_NODES:
            # C++ `for (T x : items)` — loop var is the 'declarator' field,
            # iterable is 'right' (BACK-450).
            return self._walk_for(n, c, 'declarator', 'right')
        elif ntype == 'with_statement':
            return self._walk_with(n, c)
        elif ntype in IF_WHILE_NODES:
            # Rust's `if`/`if let`/`while` produce `if_expression`/
            # `while_expression`, not `if_statement`/`while_statement`
            # (BACK-427, BACK-430) — the grammar is expression-oriented
            # throughout, but both use the same 'condition'/'body' fields.
            return self._walk_if_while(n, c)
        elif ntype in MATCH_EXPRESSION_NODES:
            # Rust `match x { ... }` (BACK-430) — the scrutinee is a READ,
            # the arms (body) walk normally like any other block.
            return self._walk_match(n, c)
        elif ntype == 'call':
            return self._walk_call(n, c)
        elif ntype == 'method_invocation' and n.child_by_field_name('object') is not None:
            # Java: same shape as Ruby's 'call' — 'object'/'name'/'arguments'
            # fields, only excluding the method 'name' when a real 'object'
            # receiver exists to preserve (mirrors the _collect_identifier_names
            # exclusion for direct --varflow queries, BACK-431 feature-breadth
            # pass, found via real Elasticsearch source).
            obj = n.child_by_field_name('object')
            arguments = n.child_by_field_name('arguments')
            return [(obj, c)] + ([(arguments, c)] if arguments is not None else [])
        elif ntype == 'arguments':
            return self._walk_arguments(n, c)
        elif ntype == 'field':
            return self._walk_lua_field(n, c)
        elif ntype == 'stab_clause':  # Elixir `pattern -> body`, in a `case` or a `fn`
            left, right = n.child_by_field_name('left'), n.child_by_field_name('right')
            return self._walk_bound_body(n, [left] if left is not None else [], [right] if right is not None else [],
                                         bind_initial_reads=True)
        return [(child, c) for child in _children(n)]

    def _walk_lua_field(self, n: Any, c: str) -> _Visits:
        """Lua table-constructor field: `{x}` (positional), `{[k] = v}`
        (computed key), or `{name = v}` (named key). Only the named-key form
        has a label to exclude — `identifier '=' identifier`, structurally
        identical to a real assignment. Positional and computed-key forms
        have no label at all; every child there is a genuine read. Without
        this, `{timeout = timeout}` double-counted a READ of `timeout` (once
        for the label, once for the value) — found via real Kong source,
        kong/concurrency.lua's `resty_lock:new` call (BACK-431
        feature-breadth pass).
        """
        children = _children(n)
        if (
            len(children) == 3
            and children[0].type in ('identifier', 'name')
            and children[1].type == '='
        ):
            yield children[2], 'READ'
            return
        for child in children:
            yield child, c

    def _walk_arguments(self, n: Any, c: str) -> _Visits:
        """Call-argument list. Scala's named argument (`f(x = value)`) parses
        as `assignment_expression` — identical to a real reassignment
        statement — so the generic recursion would misread the argument
        label as a WRITE to a same-named local (found via real gitbucket
        source, WebHookService.scala's callIssuesWebHook: `repository =
        ApiRepository(repository, ...)` inside a constructor call looked
        like the `repository` parameter was being reassigned, producing a
        bogus "first write" line for BACK-431 feature-breadth pass's --deps).
        The label is neither a read nor a write; only the value expression
        is a READ.
        """
        for child in _children(n):
            if child.type == 'assignment_expression':
                right = child.child_by_field_name('right')
                if right is not None:
                    yield right, 'READ'
            else:
                yield child, c

    def _walk_zig_assignment(self, n: Any) -> _Visits:
        """Zig 1.25 assignment parsed as a keyword-less `variable_declaration`: the same
        target/value contract as _walk_assignment (the legacy `AssignExpr` path). The other
        children are the operator token."""
        target, value, augmented = _zig_assignment_parts(n)
        if target is not None:
            yield from self._walk_assignment_target(target, augmented)
        if value is not None:
            yield value, 'READ'
        processed = {_start_pos(part) for part in (target, value) if part is not None}
        for child in _children(n):
            if _start_pos(child) not in processed:
                yield child, 'READ'

    def _walk_assignment(self, n: Any, ntype: str, c: str) -> _Visits:
        left, right = resolve_assignment_sides(n, ntype)
        is_augmented = _is_augmented_assignment(n, ntype, self.get_text)
        if left:
            yield from self._walk_assignment_target(left, is_augmented)
        if right:
            yield right, 'READ'
        processed = {
            (left.start_byte, left.end_byte) if left else None,
            (right.start_byte, right.end_byte) if right else None,
        }
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, c

    def _walk_assignment_target(self, left: Any, is_augmented: bool) -> _Visits:
        """The target of an assignment: a WRITE, but for ``container[index] = v`` the
        container is read and mutated and the index is only read -- walking the whole
        target as a WRITE listed ``k`` as written and hid that ``_cache`` was needed
        and changed (BACK-1408)."""
        if left.type == 'expression_list':  # Go `a, m[k] = ...`: each target is its own
            for target in [c for c in _children(left) if c.is_named]:
                yield from self._walk_assignment_target(target, is_augmented)
            return
        parts = _fielded_subscript_parts(left)
        if parts is None:
            if is_augmented:
                yield left, 'READ'
            yield left, 'WRITE'
            return
        container, index = parts
        yield container, 'READ'
        yield container, 'WRITE'
        if index is not None:
            yield index, 'READ'

    def _walk_decl_shape(self, n: Any, shape: _DeclShape, c: str = 'READ') -> _Visits:
        """Declaration-with-initializer: declared name is a WRITE, initializer is a READ.

        Table-driven per _DECL_SHAPES (BACK-431 Issue C) — one method for
        every field-based grammar shape, plus dispatch to a positional
        fallback for grammars with no fields at all.
        """
        if shape.positional:
            yield from getattr(self, shape.positional)(n)
            return

        name = n.child_by_field_name(shape.write_field) if shape.write_field else None
        value = n.child_by_field_name(shape.read_field) if shape.read_field else None
        if name is None and shape.missing_name:
            name = getattr(self, shape.missing_name)(n)
        if value is None and shape.missing_value:
            value = getattr(self, shape.missing_value)(n, name)

        processed = {
            (name.start_byte, name.end_byte) if name else None,
            (value.start_byte, value.end_byte) if value else None,
        }
        if name:
            yield name, c if shape.name_follows_context else 'WRITE'
        if value:
            yield value, 'READ'
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, 'READ'

    def _walk_c_declaration(self, n: Any) -> _Visits:
        """C/C++ `int rv; char buf[6]; struct x h, *p;` — a bare declarator binds its name.

        Only `init_declarator` (`int x = f();`) was handled (_DECL_SHAPES), so a
        valueless declaration walked its identifier as a READ and every such local
        surfaced as a function INPUT / PARAM (BACK-1407). Like Java/C#'s valueless
        `variable_declarator`, the declared name is a WRITE; array-size
        expressions and the type stay READs. Function-pointer variables count;
        prototypes (`int g(void);`) and initialised declarators keep their
        existing handling.
        """
        for child in _children(n):
            if child.type in _C_BARE_DECLARATORS or self._is_fn_pointer_declarator(child):
                yield from self._walk_c_declarator(child)
            else:
                yield child, 'READ'

    @staticmethod
    def _is_fn_pointer_declarator(d: Any) -> bool:
        """`int (*fp)(int);` declares a pointer variable; `int g(void);` is a prototype."""
        if d.type != 'function_declarator':
            return False
        inner = d.child_by_field_name('declarator')
        return inner is not None and inner.type == 'parenthesized_declarator'

    def _walk_c_declarator(self, d: Any) -> _Visits:
        """Walk one bare declarator: the declared identifier is a WRITE, the rest READ."""
        kind = d.type
        if kind in ('identifier', 'field_identifier'):
            yield d, 'WRITE'
            return
        inner = d.child_by_field_name('declarator')
        if inner is None and kind == 'parenthesized_declarator':
            inner = next((c for c in _children(d) if c.is_named), None)
        inner_span = (inner.start_byte, inner.end_byte) if inner is not None else None
        for child in _children(d):
            if inner_span is not None and (child.start_byte, child.end_byte) == inner_span:
                yield from self._walk_c_declarator(child)
            else:
                yield child, 'READ'

    @staticmethod
    def _kotlin_missing_name(n: Any) -> Optional[Any]:
        """Kotlin's `property_declaration` (`val x = f()`) exposes no fields
        at all — unlike Swift's node of the same name, which has
        'name'/'value'. The declared identifier is wrapped in a positional
        `variable_declaration` child; without this, the name falls through
        to the generic "unprocessed children are READ" branch and every
        Kotlin declaration is silently mislabeled as a read instead of a
        write (BACK-431 Issue G smoke-tier audit)."""
        for child in _children(n):
            if child.type == 'variable_declaration':
                return child
        return None

    @staticmethod
    def _csharp_missing_value(n: Any, name: Optional[Any]) -> Optional[Any]:
        """C#'s variable_declarator has no 'value' field — the initializer
        is just the last named child that isn't the name (after '=')."""
        name_range = (name.start_byte, name.end_byte) if name else None
        value = None
        for child in _children(n):
            if not child.is_named:
                continue
            child_range = (child.start_byte, child.end_byte)
            if name_range is not None and child_range == name_range:
                continue
            value = child
        return value

    def _walk_dart_var_decl(self, n: Any) -> _Visits:
        """Dart `initialized_variable_definition` — no fields; the declared
        name is the first bare 'identifier' child, everything after '=' is
        the initializer."""
        children = list(_children(n))
        name = None
        eq_idx = None
        for i, child in enumerate(children):
            if child.type == '=':
                eq_idx = i
                break
            if child.type == 'identifier' and name is None:
                name = child
        processed = (
            {(name.start_byte, name.end_byte)} if name else set()
        )
        if name:
            yield name, 'WRITE'
        if eq_idx is not None:
            for child in children[eq_idx + 1:]:
                if (child.start_byte, child.end_byte) not in processed:
                    yield child, 'READ'

    def _walk_zig_var_decl(self, n: Any) -> _Visits:
        """Zig declaration — the legacy `VarDecl` or a declaring 1.25 `variable_declaration`
        (no name field in either); the name is the first identifier child."""
        name = None
        for child in _children(n):
            if child.type in ('IDENTIFIER', 'identifier'):
                name = child
                break
        processed = (
            {(name.start_byte, name.end_byte)} if name else set()
        )
        if name:
            yield name, 'WRITE'
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, 'READ'

    def _walk_scala_enumerator(self, n: Any) -> _Visits:
        """Scala for-comprehension `enumerator` — no fields at all. Three
        shapes share this node kind: `x <- expr` (generator binding), `x =
        expr` (value binding), and a bare boolean guard (`if cond`, wrapped
        in its own `guard` child) which binds nothing at all."""
        children = list(_children(n))
        if children and children[0].type == 'guard':
            yield children[0], 'READ'
            return
        name = None
        op_idx = None
        for i, child in enumerate(children):
            if child.type in ('<-', '='):
                op_idx = i
                break
            if child.type == 'identifier' and name is None:
                name = child
        if op_idx is None:
            for child in children:
                yield child, 'READ'
            return
        processed = (
            {(name.start_byte, name.end_byte)} if name else set()
        )
        if name:
            yield name, 'WRITE'
        for child in children[op_idx + 1:]:
            if (child.start_byte, child.end_byte) not in processed:
                yield child, 'READ'

    def _walk_import(self, n: Any) -> _Visits:
        """An import writes the names it binds and reads nothing: not its module path, not the name behind an alias
        (BACK-2970)."""
        for name in import_bound_names(n):
            yield name, 'WRITE'

    def _walk_named_expression(self, n: Any) -> _Visits:
        yield from self._walk_decl_shape(n, _DeclShape(write_field='name', read_field='value'))

    def _walk_for(self, n: Any, c: str, left_field: str = 'left', right_field: str = 'right') -> _Visits:
        left = n.child_by_field_name(left_field)
        right = n.child_by_field_name(right_field)
        body = n.child_by_field_name('body')
        declaration = n.child_by_field_name('kind')
        initializer = n.child_by_field_name('initializer')
        if (declaration is not None and declaration.type in ('let', 'const')) or (
                initializer is not None and initializer.type == 'lexical_declaration'):
            # JS/TS loop declarations own their body and captured reads, while
            # `var` declarations and assignment-only loops keep function scope.
            binding = initializer if initializer is not None else left
            parts = [child for child in _children(n)
                     if binding is None or _start_pos(child) != _start_pos(binding)]
            yield from self._walk_bound_body(n, [binding] if binding is not None else [], parts,
                                  bind_initial_reads=True)
            return
        processed: set = set()
        if left:
            processed.add((left.start_byte, left.end_byte))
            yield left, 'WRITE'
        if right:
            processed.add((right.start_byte, right.end_byte))
            yield right, 'READ'
        if body:
            processed.add((body.start_byte, body.end_byte))
            yield body, 'READ'
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, c

    def _walk_bound_body(self, n: Any, bindings: List[Any], body: List[Any],
                         *, bind_initial_reads: bool = False) -> _Visits:
        """Keep inner bindings distinct from same-named reads in the caller."""
        start = len(self.events)
        for binding in bindings:
            yield binding, 'WRITE'
        previous = self.binding_scope
        initial = [e for e in self.events[start:] if e.get('binding_scope') == previous]
        if any(e['kind'] == 'WRITE' for e in initial):
            self.binding_scope = (n.start_byte, n.end_byte)
            for event in initial:
                if event['kind'] == 'WRITE' or bind_initial_reads:
                    event['binding_scope'] = self.binding_scope
        for child in body:
            yield child, 'READ'
        self.binding_scope = previous

    def _walk_closure(self, n: Any) -> _Visits:
        """Parameters belong to the closure; captured reads keep their outer owner."""
        params = n.child_by_field_name('parameters')
        if params is None:
            params = n.child_by_field_name('parameter')
        if params is None:
            params = next((c for c in _children(n)
                           if c.type == 'lambda_parameters'), None)
        parts = [c for c in _children(n) if params is None or _start_pos(c) != _start_pos(params)]
        yield from self._walk_bound_body(n, [params] if params is not None else [], parts)

    def _walk_comprehension(self, n: Any) -> _Visits:
        """Generators bind before the result expression, despite source order."""
        previous = self.binding_scope
        for clause in _children(n):
            if clause.type != 'for_in_clause':
                continue
            right = clause.child_by_field_name('right')
            left = clause.child_by_field_name('left')
            if right is not None:
                yield right, 'READ'
            start = len(self.events)
            if left is not None:
                yield left, 'WRITE'
            if self.events[start:]:
                self.binding_scope = (n.start_byte, n.end_byte)
                for event in self.events[start:]:
                    event['binding_scope'] = self.binding_scope
        for child in _children(n):
            if child.type != 'for_in_clause':
                yield child, 'READ'
        self.binding_scope = previous

    def _walk_catch(self, n: Any) -> _Visits:
        """JS, Java and PHP expose the catch target in different fields."""
        binding = n.child_by_field_name('parameter')
        if binding is None:
            binding = n.child_by_field_name('name')
        if binding is None:
            parameter = next((c for c in _children(n)
                              if c.type == 'catch_formal_parameter'), None)
            binding = parameter.child_by_field_name('name') if parameter is not None else None
        body = n.child_by_field_name('body')
        yield from self._walk_bound_body(n, [binding] if binding is not None else [],
                              [body] if body is not None else [])

    def _walk_pattern_binding(self, n: Any, skip: Collection[Any] = ()) -> _Visits:
        """Java `x instanceof T name` / C# `x is T name`: `name` is a pattern
        binding (a WRITE at that site), not a read of an outer variable (BACK-1408)."""
        binding = n.child_by_field_name('name')
        for child in _children(n):
            if binding is not None and _start_pos(child) == _start_pos(binding):
                yield child, 'WRITE'
            elif _start_pos(child) not in skip:
                yield child, 'READ'

    def _walk_with(self, n: Any, c: str) -> _Visits:
        for child in _children(n):
            if child.type == 'with_clause':
                for item in _children(child):
                    if item.type == 'with_item':
                        value = item.child_by_field_name('value')
                        alias = item.child_by_field_name('alias')
                        if value:
                            yield value, 'READ'
                        if alias:
                            yield alias, 'WRITE'
                    else:
                        yield item, c
            elif child.type == 'as_pattern':
                children = _children(child)
                if children:
                    yield children[0], 'READ'
                    if len(children) > 2:
                        yield children[-1], 'WRITE'
            else:
                yield child, c

    def _walk_if_while(self, n: Any, c: str) -> _Visits:
        cond = n.child_by_field_name('condition')
        processed: set = set()
        if cond:
            processed.add((cond.start_byte, cond.end_byte))
            yield cond, 'READ/COND'
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, c

    def _walk_match(self, n: Any, c: str) -> _Visits:
        value = n.child_by_field_name('value')
        processed: set = set()
        if value:
            processed.add((value.start_byte, value.end_byte))
            yield value, 'READ'
        for child in _children(n):
            if (child.start_byte, child.end_byte) not in processed:
                yield child, c

    def _expand_dict_writes(self, dict_node: Any, via: str) -> _Visits:
        """Emit one WRITE event per key in a dict literal `{key: val, ...}`."""
        for pair in _children(dict_node):
            if pair.type == 'pair':
                key_node = pair.child_by_field_name('key')
                val_node = pair.child_by_field_name('value')
                if key_node:
                    key_text = self.get_text(key_node)
                    kline = key_node.start_point.row + 1
                    if self.from_line <= kline <= self.to_line:
                        self.events.append({
                            'kind': 'WRITE',
                            'line': kline,
                            'node': key_node,
                            'text': f'{self.var_name}[{key_text}]  ← {self.var_name}.{via}()',
                        })
                if val_node:
                    yield val_node, 'READ'
            elif pair.type not in ('{', '}', ','):
                yield pair, 'READ'

    def _walk_call(self, n: Any, c: str) -> _Visits:
        """Detect var_name.update({...}) and .setdefault(k, v) — expand to per-key WRITEs."""
        # Ruby also uses the 'call' node kind (shared label, unrelated
        # shape) — 'receiver'/'method'/'arguments' fields, not Python's
        # 'function'/'arguments'. Without this, a direct --varflow query
        # bypassing _collect_identifier_names's candidate pass would still
        # misread a Ruby method name as a read/write of a same-named local
        # (mirrors the Lua VarFlowWalker fix above, BACK-431 feature-breadth
        # pass).
        receiver = n.child_by_field_name('receiver')
        if receiver is not None:
            arguments = n.child_by_field_name('arguments')
            yield receiver, c
            if arguments is not None:
                yield arguments, c
            return

        func = n.child_by_field_name('function')
        args = n.child_by_field_name('arguments')

        if func and func.type == 'attribute':
            obj = func.child_by_field_name('object')
            attr = func.child_by_field_name('attribute')
            if obj and self.get_text(obj) == self.var_name and attr:
                method = self.get_text(attr)
                obj_line = obj.start_point.row + 1
                if self.from_line <= obj_line <= self.to_line:
                    self.events.append({'kind': 'READ', 'line': obj_line, 'node': obj})

                if method == 'update' and args:
                    for arg in _children(args):
                        if arg.type == 'dictionary':
                            yield from self._expand_dict_writes(arg, 'update')
                        elif arg.type not in (',', '(', ')'):
                            yield arg, 'READ'
                elif method == 'setdefault' and args:
                    arg_nodes = [
                        ch for ch in _children(args) if ch.type not in (',', '(', ')')
                    ]
                    if arg_nodes:
                        key_node = arg_nodes[0]
                        key_text = self.get_text(key_node)
                        kline = key_node.start_point.row + 1
                        if self.from_line <= kline <= self.to_line:
                            self.events.append({
                                'kind': 'WRITE',
                                'line': kline,
                                'node': key_node,
                                'text': f'{self.var_name}[{key_text}]  ← {self.var_name}.setdefault()',
                            })
                        for val_node in arg_nodes[1:]:
                            yield val_node, 'READ'
                else:
                    if args:
                        for child in _children(args):
                            yield child, 'READ'
                return

        for child in _children(n):
            yield child, c


def var_flow(
    func_node: Any,
    var_name: str,
    from_line: int,
    to_line: int,
    get_text: Callable,
) -> List[Dict[str, Any]]:
    """Return all reads and writes of var_name within a line range.

    Each event is a dict:
        kind  -- 'WRITE', 'READ/COND', or 'READ'
        line  -- 1-indexed line number of the identifier
        node  -- the identifier tree-sitter node
    """
    # A scope's own declaration-site name (`function checkThing() {...}`) is
    # never itself a read/write, even when the same scope legitimately
    # references its own name elsewhere for recursion (`setTimeout(checkThing,
    # 10)`) — a real, separate occurrence that must still count. This gap is
    # language-agnostic (reproduced in plain Python too, not just JS) since
    # var_flow()/VarFlowWalker never consulted _declared_name_node at all,
    # unlike _collect_identifier_names's skip_positions (BACK-431
    # feature-breadth pass, found via real three.js source,
    # WebGLRenderer.checkMaterialsReady).
    name_node = _declared_name_node(func_node)
    own_name_pos = (
        (name_node.start_point.row, name_node.start_point.column)
        if name_node is not None and get_text(name_node) == var_name
        else None
    )
    walker = VarFlowWalker(
        var_name=var_name, from_line=from_line, to_line=to_line, get_text=get_text,
        own_name_pos=own_name_pos,
    )
    walker.walk(func_node, 'READ')
    events = walker.events
    events.sort(key=lambda e: (e['line'], e['node'].start_point.column))
    seen: set = set()
    unique = []
    for ev in events:
        key = (ev['line'], ev['node'].start_point.column, ev['kind'])
        if key not in seen:
            seen.add(key)
            unique.append(ev)
    return unique


def render_var_flow(
    var_name: str,
    events: List[Dict[str, Any]],
    content_lines: List[str],
) -> str:
    """Render a var_flow result as text."""
    if not events:
        return f'No references to {var_name!r} found in range'

    lines = []
    for ev in events:
        kind = ev['kind']
        lineno = ev['line']
        if 'text' in ev:
            snippet = ev['text']
        else:
            snippet = content_lines[lineno - 1].strip() if lineno <= len(content_lines) else ''
            if len(snippet) > 80:
                snippet = snippet[:77] + '...'
        lines.append(f'{kind:<10}L{lineno}:  {snippet}')
    return '\n'.join(lines)


# Member/scoped-access node kinds where only the leftmost (base object) child
# is a real variable reference — the rightmost child is an attribute/field/
# member name, not an independent identifier. BACK-402. Promoted to
# node_taxonomy.MEMBER_ACCESS_NODES (BACK-478 move 1 step 2) — this used to
# be independently declared here, in nav_statewrites.py, and in nav_calls.py,
# with all three drifting out of sync; imported above as _MEMBER_ACCESS_KINDS
# to avoid renaming every call site in this file.

_JSX_TAG_KINDS = frozenset({
    'jsx_opening_element', 'jsx_closing_element', 'jsx_self_closing_element',
})


def _jsx_lowercase_tag_name_node(node: Any, get_text: Callable) -> Optional[Any]:
    """Return a JSX node's tag-name identifier, if it's a lowercase HTML
    intrinsic (`<div>`, `<fieldset>`) rather than a component reference.

    A lowercase tag is a string-like element name, not a variable — but it
    parses as a bare `identifier` with no distinguishing node kind, same as
    everything else. An uppercase tag (`<MyComp>`) IS a real component
    reference and must still be tracked; JSX's own lowercase/uppercase
    convention is the only signal. Found via real excalidraw source
    (Actions.tsx's SelectedShapeActions): `div`/`fieldset`/`legend` all read
    as bogus undefined variables (BACK-431 feature-breadth pass).
    """
    if node.type not in _JSX_TAG_KINDS:
        return None
    tag = next((c for c in _children(node) if c.type == 'identifier'), None)
    if tag is None:
        return None
    text = get_text(tag)
    return tag if text and text[0].islower() else None

_JAVA_ANNOTATION_KINDS = frozenset({'marker_annotation', 'annotation'})


def _java_annotation_name_node(node: Any) -> Optional[Any]:
    """Return a Java annotation's name identifier (`@Override` → `Override`),
    which is never a variable reference.

    `marker_annotation` (`@Override`) and `annotation` (`@SuppressWarnings(
    "unchecked")`) both parse as `['@', identifier, annotation_argument_list?]`
    — the identifier is the annotation type name, not a variable, but reads
    as one with no distinguishing signal from a real reference. Found via
    real Elasticsearch source (InternalEngine.java): `@Override` on the
    method under audit read as a bogus PARAM (BACK-431 feature-breadth
    pass). Any `annotation_argument_list` is left untouched by callers so
    its contents (rare, but possibly a real constant reference) still walk
    normally.
    """
    if node.type not in _JAVA_ANNOTATION_KINDS:
        return None
    return next((c for c in _children(node) if c.type == 'identifier'), None)


def _zig_suffix_expr_walkable_children(children: List[Any]) -> List[Any]:
    """Children of a Zig `SuffixExpr` that are real reads, not member names.

    `foo.bar.baz(x)` is one `SuffixExpr` node: [IDENTIFIER(foo),
    FieldOrFnCall(.bar), FieldOrFnCall(.baz, FnCallArguments(x))] — unlike
    every other language's single-base member access, a chain of any length
    lives inside ONE node's children rather than nesting. Keeps the base
    identifier and any call arguments (nested reads still matter); drops
    each `FieldOrFnCall`'s member-name IDENTIFIER, which is never an
    independent variable. Found via real Ghostty source (formatter.zig's
    cellStyle): `self.page.styles.get(...)` misread `page`/`styles`/`get`
    as three bogus undefined variables (BACK-431 feature-breadth pass).
    """
    result: List[Any] = []
    if children:
        result.append(children[0])
    for child in children[1:]:
        if child.type == 'FnCallArguments':
            result.append(child)
        elif child.type == 'FieldOrFnCall':
            for sub in _children(child):
                if sub.type == 'FnCallArguments':
                    result.append(sub)
    return result


def _declared_name_node(scope_node: Any) -> Optional[Any]:
    """Return the identifier node for scope_node's own declared name, if any.

    Most languages expose it directly via the 'name' field. C wraps it inside
    a chain of 'declarator' fields (function_declarator -> identifier).

    Kotlin's `function_declaration` (and similar fully fieldless grammars)
    exposes neither field, so without a fallback the function's own name
    reads as an ordinary identifier and every --deps/--boundary call reports
    it as an undefined "PARAM" of itself (BACK-431 feature-breadth pass,
    found via tivi's markSeasonWatched). Fall back to the first name-kind
    child, mirroring treesitter.py's `_get_node_name` PRIORITY 2b.
    """
    name = scope_node.child_by_field_name('name')
    if name is not None:
        return name
    node = scope_node.child_by_field_name('declarator')
    for _ in range(10):
        if node is None:
            break
        if node.type in (
            'identifier', 'variable_name', 'simple_identifier', 'IDENTIFIER'
        ):
            return node
        node = node.child_by_field_name('declarator') or node.child_by_field_name('name')
    # Zig wraps a function in a fieldless 'Decl' node containing 'FnProto'
    # (name + params) as a sibling of the body — the name is FnProto's
    # child directly following the 'fn' keyword. Without this, a Zig
    # function's own name reads as a dependency on itself (BACK-431
    # feature-breadth pass, found via Ghostty's cellStyle), mirroring
    # ZigAnalyzer._get_node_name's '_extract_function_name' but usable here
    # without an analyzer instance.
    if scope_node.type == 'Decl':
        for child in _children(scope_node):
            if child.type == 'FnProto':
                fn_children = _children(child)
                for i, fc in enumerate(fn_children):
                    if (fc.type == 'fn' and i + 1 < len(fn_children) and
                            fn_children[i + 1].type == 'IDENTIFIER'):
                        return fn_children[i + 1]
                break
    for child in _children(scope_node):
        if child.type in (
            'identifier', 'name', 'simple_identifier', 'property_identifier', 'IDENTIFIER'
        ):
            return child
    return None


# Pattern nodes whose `name` field declares a binding (Java instanceof, C# declaration pattern).
_PATTERN_BINDING_KINDS = frozenset({'instanceof_expression', 'declaration_pattern'})
# A type reference parses as a bare identifier-like node in a `type`/`returns` field
# (C#: `Widget w`, `new Widget()`, `(Gadget)x`, `typeof(Thing)`, `List<Widget>`, `A.B.C`).
_TYPE_REF_KINDS = frozenset({
    'identifier', 'generic_name', 'qualified_name', 'array_type', 'nullable_type',
})
_TYPE_REF_FIELDS = frozenset({'type', 'returns'})
# Scala string interpolators defined on StringContext; a custom one (`sql"..."`) resolves
# through an implicit in scope, so it stays a read.
_SCALA_STD_INTERPOLATORS = frozenset({'s', 'f', 'raw'})

_GO_STRUCT_TYPE_KINDS = frozenset({'type_identifier', 'qualified_type', 'generic_type'})


def _go_names_non_struct_type(literal_type: Any, get_text: Callable) -> bool:
    """True when a Go literal's type is a same-file named type that is not a
    struct (`type Names map[string]int`), whose keys are value expressions."""
    if literal_type.type != 'type_identifier':
        return False
    name = get_text(literal_type)
    root = literal_type
    while root.parent is not None:
        root = root.parent
    for decl in _children(root):
        if decl.type != 'type_declaration':
            continue
        for spec in _children(decl):
            spec_name = spec.child_by_field_name('name')
            spec_type = spec.child_by_field_name('type')
            if (spec_name is not None and spec_type is not None and get_text(spec_name) == name):
                return bool(spec_type.type != 'struct_type')
    return False


def _go_struct_literal_key_node(node: Any, get_text: Callable) -> Optional[Any]:
    """Return the key of a Go struct-literal element (`Opts{ResourceVersion: rv}`),
    which names a field, not a variable (BACK-1408).

    Only for a literal with an explicit named type that is not a same-file
    non-struct type: a map or slice literal's key is a value expression
    (`map[string]int{k: 1}` reads k), and a literal with an elided type
    (`{k: 1}` inside another literal) cannot be told apart without type
    information, so both keep their keys as reads."""
    if node.type != 'keyed_element':
        return None
    key = node.child_by_field_name('key')
    if key is None or key.type != 'literal_element':
        return None
    parts = _children(key)
    if len(parts) != 1 or parts[0].type != 'identifier':
        return None
    body = node.parent
    literal = body.parent if body is not None else None
    if literal is None or literal.type != 'composite_literal':
        return None
    literal_type = literal.child_by_field_name('type')
    if literal_type is None or literal_type.type not in _GO_STRUCT_TYPE_KINDS:
        return None
    if _go_names_non_struct_type(literal_type, get_text):
        return None
    return key


def _start_pos(node: Any) -> tuple:
    point = node.start_point
    return (point.row, point.column)


def _csharp_attribute_name_node(node: Any) -> Optional[Any]:
    """The `Obsolete` in C# `[Obsolete("x")]`. Python's member-access node is also
    called `attribute`, but it has `object`/`attribute` fields and no `name`."""
    if node.type != 'attribute':
        return None
    name = node.child_by_field_name('name')
    return name if name is not None and name.type == 'identifier' else None


def _scala_std_interpolator_node(node: Any, get_text: Callable) -> Optional[Any]:
    """The `s` / `f` / `raw` in `s"hello $name"`: a StringContext method, not a variable."""
    if node.type != 'interpolated_string_expression':
        return None
    interpolator = node.child_by_field_name('interpolator')
    if interpolator is not None and get_text(interpolator) in _SCALA_STD_INTERPOLATORS:
        return interpolator
    return None


def _type_reference_children(node: Any) -> List[Any]:
    """Children of `node` that are type references or type-argument lists (C#),
    which name types, not variables. `Foo<Bar>(a)`'s callee `Foo` is not among
    them: only the `<Bar>` list is."""
    # child_by_field_name, not field_name_for_child (missing on the tree-sitter-language-pack
    # 1.8.1 floor), and spans, not ==: the floor's vendored Node compares unequal to itself.
    typed = {(c.start_byte, c.end_byte)
             for c in (node.child_by_field_name(f) for f in sorted(_TYPE_REF_FIELDS))
             if c is not None and c.type in _TYPE_REF_KINDS}
    return [child for child in _children(node)
            if child.type == 'type_argument_list'
            or (child.start_byte, child.end_byte) in typed]


# Call-site named-argument labels name the callee's parameter and bind nothing in the
# caller, so they are neither reads nor writes: `requests.post(url, json=payload)` listed
# `json` as a --deps PARAM and a --boundary INPUT (BACK-2272). Python `keyword_argument` and
# C# `argument` hold the label in a `name` field (PHP 8's `argument` too, as a `name` leaf
# that is no variable anyway); Dart's `named_argument` in a `label` child; Swift's
# `value_argument` in `value_argument_label` children (several for `#selector(f(a:b:))`).
# Kotlin's `value_argument` has no field: the label is the child before `=`. Scala's
# `f(json = x)` is an `assignment_expression`, see VarFlowWalker._walk_arguments.
_NAMED_ARGUMENT_NAME_FIELD_KINDS = frozenset({'keyword_argument', 'argument'})
_NAMED_ARGUMENT_LABEL_KINDS = frozenset({'label', 'value_argument_label'})


def _named_argument_labels(node: Any) -> List[Any]:
    """The label(s) of a named call argument (`json` in `f(json=x)`), or []."""
    kind = node.type
    if kind in _NAMED_ARGUMENT_NAME_FIELD_KINDS:
        name = node.child_by_field_name('name')
        return [name] if name is not None else []
    if kind not in ('named_argument', 'value_argument'):
        return []
    children = _children(node)
    labels = [c for c in children if c.type in _NAMED_ARGUMENT_LABEL_KINDS]
    if labels or kind == 'named_argument':
        return labels
    return [label for label, after in zip(children, children[1:]) if after.type == '=']


# A `ns::name` / `std::cmp::Ordering` path names an item in a namespace, never a local: no segment is a
# variable (C++ `qualified_identifier`, Rust `scoped_identifier`) (BACK-1408).
_QUALIFIED_PATH_KINDS = frozenset({'qualified_identifier', 'scoped_identifier'})


def _non_variable_children(node: Any, get_text: Callable) -> List[Any]:
    """Children of `node` that look like identifiers but are not variables: a
    lowercase JSX tag name, a Java annotation name, a C# attribute name, a Go
    struct-literal field key, a Scala `s`/`f`/`raw` interpolator, C# type
    references and named-argument labels, and every segment of a qualified path. The one table both the candidate-name
    pass and the --varflow walker consult."""
    if node.type in _QUALIFIED_PATH_KINDS:
        return list(_children(node))
    skipped = _named_argument_labels(node)
    for found in (_jsx_lowercase_tag_name_node(node, get_text),
                  _java_annotation_name_node(node),
                  _csharp_attribute_name_node(node),
                  _go_struct_literal_key_node(node, get_text),
                  _scala_std_interpolator_node(node, get_text)):
        if found is not None:
            skipped.append(found)
    skipped.extend(_type_reference_children(node))
    return skipped


def _register_skip_positions(node: Any, skip_positions: set, get_text: Callable) -> None:
    """Record positions of names that look like identifiers but are not
    variables, so the terminal-identifier collector skips them: a parameter's
    Swift `external_name` (call-site argument label), a lowercase JSX tag, and a
    Java annotation's type name (BACK-431 feature-breadth pass)."""
    if node.type == 'parameter':
        external_name = node.child_by_field_name('external_name')
        if external_name is not None:
            point = external_name.start_point
            skip_positions.add((point.row, point.column))
    for skipped in _non_variable_children(node, get_text):
        skip_positions.update(_start_pos(part) for part in iter_tree(skipped))


def _member_access_children(node: Any) -> List[Any]:
    """Member bases and any embedded GDScript method-call arguments."""
    children = _children(node)
    out = children[:1]
    # GDScript puts a method call inside its attribute rather than a parent
    # call node. Its arguments remain reads; its name is a member.
    for child in children[1:]:
        if child.type == 'attribute_call':
            arguments = child.child_by_field_name('arguments')
            if arguments is not None:
                out.append(arguments)
    return out


def _member_access_descent(node: Any) -> Optional[List[Any]]:
    """For a member-access-shaped node, return exactly the children to descend
    into (excluding the non-base member/method name), or None when `node` is
    not such a shape and should be walked generically.

    This is the candidate-name (--deps/--boundary) mirror of the same
    per-language exclusions VarFlowWalker._walk_exclusions applies for direct
    --varflow queries. Every branch here was found via real-corpus dogfood
    (BACK-431 feature-breadth pass); see the original inline comments preserved
    below for the exact source each idiom came from."""
    kind = node.type
    if kind in _MEMBER_ACCESS_KINDS:
        # `obj.field` / `obj:method()` — only the base object is a variable.
        return _member_access_children(node)
    if kind in ('unconditional_assignable_selector', 'conditional_assignable_selector'):
        # Dart's member access (`.member`/`?.member`) holds only the trailing
        # selector; the base is a preceding sibling already visited. Descend
        # only into an `index_selector` (`[i]`, a real read target); a bare
        # `.`/`?.` + member-name is not a variable (real AppFlowy source,
        # `find.byWidgetPredicate(...)`).
        children = _children(node)
        if children and children[0].type == 'index_selector':
            return [children[0]]
        return []
    if kind == 'call' and node.child_by_field_name('receiver') is not None:
        # Ruby's `call` (`receiver.method(args)`) exposes receiver/method/
        # arguments fields; walk receiver + arguments but not the method name
        # (real Discourse source, `DB.query_single(...)[0].to_i`). A
        # receiver-less bare call falls through — its callee is itself a read.
        out = []
        receiver = node.child_by_field_name('receiver')
        arguments = node.child_by_field_name('arguments')
        if receiver is not None:
            out.append(receiver)
        if arguments is not None:
            out.append(arguments)
        return out
    if kind == 'method_invocation' and node.child_by_field_name('object') is not None:
        # Java's `method_invocation` — same shape as Ruby's `call`; skip the
        # `name` field only when a real `object` receiver is present (real
        # Elasticsearch source, `InternalEngine.refreshIfNeeded`). A bare call
        # has no object field and falls through, keeping its own name a read.
        out = []
        obj = node.child_by_field_name('object')
        arguments = node.child_by_field_name('arguments')
        if obj is not None:
            out.append(obj)
        if arguments is not None:
            out.append(arguments)
        return out
    if kind in ('prefix_expression', 'pattern'):
        # Swift's leading-dot implicit-member shorthand (`.someCase`) parses as
        # prefix_expression/pattern with a literal '.' first child — the name
        # after it is an enum case / static member, not a variable. Genuine
        # prefix operators (`!flag`, `-x`) have a named operator kind, and
        # `.some(let y)` has >2 children — both fall through to a generic walk.
        children = _children(node)
        if len(children) == 2 and children[0].type == '.':
            return []
        return None
    if kind == 'SuffixExpr':
        # Zig's flat member-access/call chain lives in one node's children.
        return _zig_suffix_expr_walkable_children(_children(node))
    return None


def _collect_identifier_names(
    scope_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
) -> frozenset:
    """Return the set of identifier names that appear in a line range.

    Excludes the enclosing scope's own declared name, the non-base segment
    of member/scoped-access expressions (BACK-402), and — BACK-431
    feature-breadth pass — two Swift-specific non-reads found via real-corpus
    dogfood (ios-oss AppDelegateViewModel.navigation): a parameter's
    `external_name` (the call-site argument label, e.g. `fromPushEnvelope` in
    `func f(fromPushEnvelope envelope: T)` — never bound inside the function
    body, only `envelope` is), and the bare-identifier form of Swift's
    leading-dot implicit-member shorthand (`.someCase`), which appears both
    as an enum-case switch pattern and as an inferred-type static member
    reference — neither is an independent variable.
    """
    names: set = set()
    name_node = _declared_name_node(scope_node)
    skip_positions: set = set()
    if name_node is not None:
        point = name_node.start_point
        skip_positions.add((point.row, point.column))
    stack = list(reversed(_children(scope_node)))
    while stack:
        node = stack.pop()
        line = node.start_point.row + 1
        if node.end_point.row + 1 < from_line or line > to_line:
            continue
        node_kind = node.type
        if node_kind in IMPORT_NODES:
            # Only the names an import binds are candidates; its module path is no variable (BACK-2970).
            names.update(get_text(name) for name in import_bound_names(node)
                         if from_line <= name.start_point.row + 1 <= to_line)
            continue
        if _is_variable_identifier(node, node_kind) and from_line <= line <= to_line:
            pos = (node.start_point.row, node.start_point.column)
            if pos not in skip_positions:
                text = get_text(node)
                if text:
                    names.add(text)
        _register_skip_positions(node, skip_positions, get_text)
        descent = _member_access_descent(node)
        if descent is not None:
            stack.extend(reversed(descent))
            continue
        stack.extend(reversed(_children(node)))
    return frozenset(names)


def all_var_flow(
    scope_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    full_from: int = 1,
    full_to: Optional[int] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Collect var_flow events for every identifier that appears in a line range."""
    if full_to is None:
        full_to = scope_node.end_point.row + 1

    names = _collect_identifier_names(scope_node, from_line, to_line, get_text)
    result: Dict[str, List[Dict[str, Any]]] = {}
    for name in sorted(names):
        events = var_flow(scope_node, name, full_from, full_to, get_text)
        if events:
            result[name] = events
    return result
