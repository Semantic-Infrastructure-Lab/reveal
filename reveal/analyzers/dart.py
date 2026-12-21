"""Dart analyzer using tree-sitter."""

from typing import Callable, Dict, List, Optional

from ..core import node_children as _children
from ..core import node_next_sibling as _next_sibling
from ..core import node_prev_sibling as _prev_sibling
from ..core.callees.dart import cascade_sites, selector_sites, site_at
from ..core.node_taxonomy import DART_SIGNATURE_NODES
from ..registry import register
from ..treesitter import TreeSitterAnalyzer


def _dart_cascade_callee(cascade_section, get_text: Callable) -> Optional[str]:
    for sib in _children(cascade_section):
        if sib.type == 'cascade_selector':
            text = get_text(sib).strip()
            return text or None
    return None


def _dart_selector_index(siblings, target_start) -> Optional[int]:
    # Node equality isn't reliable across the tree-sitter 1.x binding
    # (BACK-573), so locate a selector's position among its own siblings
    # by matching start_byte instead of identity/`in`.
    for i, sib in enumerate(siblings):
        if sib.type == 'selector' and sib.start_byte == target_start:
            return i
    return None


def _dart_is_bang_selector(node) -> bool:
    kids = _children(node)
    return len(kids) == 1 and kids[0].type == '!'


def _dart_skip_bang_backward(siblings, start_idx: int) -> int:
    j = start_idx
    while j >= 0 and siblings[j].type == 'selector':
        if not _dart_is_bang_selector(siblings[j]):
            break
        j -= 1
    return j


def _dart_qualifier_identifier(qual_node, get_text: Callable) -> Optional[str]:
    for sub in _children(qual_node):
        if sub.type == 'identifier':
            return get_text(sub).strip()
    return None


def _dart_qualifier_in(node, get_text: Callable, depth: int = 0) -> Optional[str]:
    # A `.foo`/`?.foo` qualifier is USUALLY wrapped in its own 'selector'
    # node (the common case, siblings of a plain identifier/this primary
    # at container top level) -- but `super.foo` puts it as a BARE direct
    # sibling with no 'selector' wrapper at all (verified live:
    # `super.plainInit()` has NO 'selector' around its
    # 'unconditional_assignable_selector'), and any unary-prefixed call
    # (`await x.foo()`/`await super.foo()`) nests the WHOLE receiver+
    # qualifier chain one level deeper inside the unary node
    # (`await_expression`'s own children are `[await, super,
    # unconditional_assignable_selector]` -- no 'selector' wrapper there
    # either). Both found via the Dart calls-recall-oracle measurement
    # (BACK-730): `super.initialize(...)`/`await super.initialize(...)`
    # (a common override-delegation idiom) were silently dropped, not
    # just misattributed. Recurses into a wrapper node's LAST child
    # (bounded depth) to find a nested qualifier, matching Dart's actual
    # "primary + trailing selector-like suffixes, sometimes nested one
    # level under a prefix keyword" shape rather than assuming one fixed
    # depth.
    if depth > 4:
        return None
    kind = node.type
    if kind in ('unconditional_assignable_selector', 'conditional_assignable_selector'):
        return _dart_qualifier_identifier(node, get_text)
    if kind == 'selector':
        kids = _children(node)
        if len(kids) == 1:
            return _dart_qualifier_in(kids[0], get_text, depth + 1)
        return None
    if kind in ('argument_part', 'arguments', 'identifier', 'this', 'super'):
        return None
    kids = _children(node)
    return _dart_qualifier_in(kids[-1], get_text, depth + 1) if kids else None


def _dart_qualifier_and_receiver(
    qualifier_node, siblings, j: int, get_text: Callable,
) -> Optional[str]:
    method = _dart_qualifier_identifier(qualifier_node, get_text)
    if not method:
        return None
    k = _dart_skip_bang_backward(siblings, j - 1)
    if k >= 0 and siblings[k].type in ('identifier', 'this', 'super'):
        receiver = get_text(siblings[k]).strip()
        if receiver:
            return f"{receiver}.{method}"
    return method


@register('.dart', name='Dart', icon='🎯')
class DartAnalyzer(TreeSitterAnalyzer):
    """Analyze Dart source files.

    Extracts classes, functions, widgets automatically using tree-sitter.
    Supports Flutter and Dart-based applications.
    """
    language = 'dart'
    # BACK-1409: mixins, extensions, enums and typedefs were absent from the
    # outline (AppFlowy: 196 extensions, 166 enums).
    DECLARATION_CATEGORIES = {
        'mixins': ('mixin_declaration',),
        'extensions': ('extension_declaration',),
        'enums': ('enum_declaration',),
        'types': ('type_alias',),
    }

    def _extract_decorators(self, node) -> List[str]:
        """Dart metadata: a class's annotations are its children; a function's or method's are the siblings before its
        signature, or before the member node that wraps the signature (BACK-1087)."""
        if node.type not in DART_SIGNATURE_NODES:
            return [self._get_node_text(child) for child in _children(node)
                    if child.type == 'annotation']
        while node.parent is not None and node.parent.type in ('method_signature', 'declaration'):
            node = node.parent
        annotations: List[str] = []
        sibling = _prev_sibling(node)
        while sibling is not None and (sibling.type == 'annotation' or 'comment' in sibling.type):
            if sibling.type == 'annotation':
                annotations.insert(0, self._get_node_text(sibling))
            sibling = _prev_sibling(sibling)
        return annotations

    def _get_node_name(self, node) -> Optional[str]:
        # A legacy function typedef (`typedef int Legacy(int x);`) puts its
        # return type first, so the first type_identifier is `int`. The alias
        # is the last type_identifier before `=` or the parameter list.
        if node.type == 'type_alias':
            name = None
            for child in _children(node):
                kind = child.type
                if kind in ('=', 'formal_parameter_list'):
                    break
                if kind == 'type_identifier':
                    name = self._get_node_text(child)
            return name
        return super()._get_node_name(node)

    # ── Class bases (BACK-645) ──────────────────────────────────────────────
    # `class Foo extends Bar implements Baz, Qux { ... }` previously fell
    # through to the base class's Python-shaped _extract_class_bases dispatch
    # (looks for an 'argument_list' child — Dart's grammar has none), silently
    # returning []. Real shape (verified via `reveal file.dart --show-ast`):
    # Dart's 'class_definition' node kind collides with Python's/Scala's (all
    # three use the same tree-sitter node name), so this only fires for
    # actual Dart files via the per-analyzer language dispatch. Two separate
    # wrapper children — 'superclass' (extends) and 'interfaces' (implements)
    # — each hold direct 'type_identifier' children; a generic superclass
    # like 'extends Bar<T>' still exposes 'Bar' as a direct child with 'T'
    # nested one level deeper inside 'type_arguments', so the direct-children
    # filter naturally excludes the type parameter.

    def _extract_class_bases(self, node) -> List[str]:
        if node.type != 'class_definition':
            return super()._extract_class_bases(node)
        bases = []
        for child in _children(node):
            if child.type in ('superclass', 'interfaces'):
                for item in _children(child):
                    if item.type == 'type_identifier':
                        text = self._get_node_text(item).strip()
                        if text:
                            bases.append(text)
        return bases

    # ── Signature-adjacent calls (BACK-760/BACK-764) ─────────────────────────
    def _dart_merge_signature_extra_calls(self, node, calls: List[str],
                                          call_lines: Dict[str, List[int]]) -> List[str]:
        """Merge calls found in a Dart signature node's OWN
        signature-adjacent children into its calls list: a constructor's
        initializer list (`: super(...), x = y, assert(cond)`) and ANY
        signature's `formal_parameter_list` DEFAULT VALUES (`{int x =
        paramDefault()}`) -- see `_build_function_dict`'s call site for
        why both live outside `body_node` entirely (BACK-760/BACK-764).
        The same walk adds their lines to ``call_lines`` (BACK-2714; a
        re-walked line is filed once).

        Safe to call unconditionally (including when `body_node` already
        equals `node` itself, e.g. a bodyless `const` constructor): the
        `seen`-based dedup below makes a redundant re-walk of already-
        included calls harmless, and the kind check up front makes this a
        no-op for every non-Dart-signature node.
        """
        if node.type not in DART_SIGNATURE_NODES:
            return calls
        extra: List[str] = []
        for child in _children(node):
            if child.type == 'formal_parameter_list':
                _, _, param_calls = self._complexity_depth_and_calls(child, call_lines)
                extra.extend(param_calls)
        sibling = _next_sibling(node)
        if sibling is not None and sibling.type == 'initializers':
            _, _, init_calls = self._complexity_depth_and_calls(sibling, call_lines)
            extra.extend(init_calls)
        if not extra:
            return calls
        seen = set(calls)
        merged = list(calls)
        for name in extra:
            if name not in seen:
                merged.append(name)
                seen.add(name)
        return merged

    # ── Constructor naming (BACK-760) ────────────────────────────────────────
    def _dart_constructor_name(self, node) -> Optional[str]:
        """Dart `ClassName(...)` / `ClassName.named(...)` /
        `factory ClassName.make(...)` -- 'constructor_signature'/
        'factory_constructor_signature'. Kids are a flat
        [('factory')?, identifier(Class), ('.', identifier(named))?,
        formal_parameter_list]. Dart's 'formal_parameter_list' isn't a
        member of `_PARAM_LIST_KINDS` (BACK-413's set is JS/Go/Java/C#-
        shaped, never audited against Dart), so PRIORITY-2's param-adjacent
        strategy never applies here, and PRIORITY-2b's first-identifier scan
        (`_name_via_identifier_kind`) would grab ONLY the class name --
        `Dog.named` and `Dog.fromJson` would both collapse to bare "Dog",
        indistinguishable from the unnamed default constructor and from
        each other. Returns 'Class' for the unnamed/default form or
        'Class.named' when a named/factory segment is present (BACK-760).
        """
        idents = [c for c in _children(node) if c.type == 'identifier']
        if not idents:
            return None
        if len(idents) == 1:
            return self._get_node_text(idents[0])
        return f"{self._get_node_text(idents[0])}.{self._get_node_text(idents[1])}"

    CALLEE_KIND_HOOKS = {'argument_part': '_callee_name_argument_part'}

    def _callee_name_argument_part(self, call_node) -> Optional[str]:
        """Dart `foo()` / `obj.method()` / `this.foo()` / `Class.static()` /
        `obj?.method()` / `obj!.method()` / cascaded `..method()` --
        'argument_part' (the '(args)' selector that marks a call site).

        Unlike every other dotted-call node in this program (Java's
        method_invocation, Ruby's/GDScript's receiver-qualified nodes),
        Dart's grammar has NO node that wraps "receiver + call" together at
        all: a call is just the primary expression (identifier/`this`)
        followed by a flat run of SIBLING 'selector' nodes -- one per `.foo`
        segment, one per `(args)` call, one per bare `!`/`?.` operator. This
        node (the 'argument_part') only ever holds its own arguments; the
        qualifier, if any, is the selector immediately preceding this one's
        wrapping 'selector' in that flat sibling list, and the ultimate base
        (`obj`/`this`/`Class`) is whatever precedes that.

        Reconstructs one level of "receiver.method" (enough for
        `_bare_callee_name`'s last-segment split to resolve correctly for
        chains of any depth, matching every prior language's precedent that
        a full multi-segment reconstruction isn't required for recall).
        `!` (null-assertion) selectors are transparently skipped when
        walking backward for the receiver, since they carry no name.
        A cascade (`..method()`) has no adjacent receiver at all (the cascade
        target is the base expression of the whole cascade chain, not a
        structurally-local sibling) -- returns the bare method name only,
        same "no receiver available, bare name still resolves" convention
        as BACK-732's Python IIFE quirk. (BACK-760)
        """
        parent = call_node.parent
        if parent is None:
            return None
        parent_kind = parent.type
        get_text = self._get_node_text
        start = call_node.start_byte

        if parent_kind == 'cascade_section':
            site = site_at(cascade_sites(parent, get_text), start)
            if site is not None and site.member:
                return site.member
            return _dart_cascade_callee(parent, get_text)

        if parent_kind != 'selector':
            return None

        container = parent.parent
        if container is None:
            return None
        siblings = _children(container)

        # One decoder shared with nav (core/callees/dart.py). A call on the result of a
        # previous call (`a.b().c()`) has no receiver of its own: name just the member
        # (nav spells it `.c`). Anything the enumerator cannot name (`await x.foo()` nests the receiver
        # one level down) falls through to the sibling walk below.
        site = site_at(selector_sites(siblings, get_text), start)
        if site is not None and site.dotted:
            return site.member if site.dotted.startswith('.') else site.dotted

        target_start = parent.start_byte
        idx = _dart_selector_index(siblings, target_start)
        if idx is None or idx == 0:
            return None

        j = _dart_skip_bang_backward(siblings, idx - 1)
        if j < 0:
            return None

        prior = siblings[j]
        prior_kind = prior.type

        if prior_kind == 'selector':
            prior_kids = _children(prior)
            if len(prior_kids) == 1 and prior_kids[0].type in (
                'unconditional_assignable_selector', 'conditional_assignable_selector',
            ):
                return _dart_qualifier_and_receiver(prior_kids[0], siblings, j, get_text)
            # Some other selector shape precedes this call (e.g. the call is
            # invoked on the result of a preceding call, `compute()?.process()`
            # -- `compute`'s own 'argument_part' selector sits here, not a
            # property qualifier) -- no clean receiver, structural precedent
            # (BACK-732) says a bare name is the right fallback, not a miss.
            return None

        if prior_kind in ('unconditional_assignable_selector', 'conditional_assignable_selector'):
            # `super.foo()` -- the qualifier is a BARE sibling, no 'selector'
            # wrapper (see `_dart_qualifier_in`'s comment above).
            return _dart_qualifier_and_receiver(prior, siblings, j, get_text)

        if prior_kind in ('identifier', 'this'):
            text = get_text(prior).strip()
            return text or None

        # `await x.foo()` / `await super.foo()` -- the receiver+qualifier
        # chain is nested one level inside the unary `await_expression`
        # (or a similar prefix-operator node), not a flat sibling of this
        # call's own selector at all. No clean receiver reconstruction
        # attempted here (the base is nested too, not a plain adjacent
        # sibling) -- bare method name only, same "no receiver available,
        # bare name still resolves" convention as the cascade/computed-
        # target cases above.
        return _dart_qualifier_in(prior, get_text)
