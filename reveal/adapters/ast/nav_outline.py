"""Outline and scope-chain navigation: element_outline, scope_chain, renderers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple
from ...core import node_children as _children
from ...core.treesitter_compat import _zero_arg
from ...core import node_prev_sibling as _prev_sibling
from .node_taxonomy import (  # noqa: F401 — re-exported for nav.py/back-compat
    SCOPE_NODES,
    ALTERNATIVE_NODES,
    FUNCTION_TYPES,
    EXIT_NODES,
    GATE_NODES,
    KEYWORD_LABEL,
    RUBY_BLOCK_NODES,
    RUBY_ITERATOR_METHODS,
    RUBY_LOOP_METHODS,
    exit_label,
    opens_scope,
    scope_label,
    zig_catch_parts,
)
from reveal.utils.lines import split_lines


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _between(node: Any, first: Any, stop: Any, get_text: Callable) -> str:
    """Source of ``node`` from ``first``'s start up to ``stop``'s start (both descendants)."""
    base = _zero_arg(node, 'start_byte')
    source: bytes = str(get_text(node)).encode('utf-8')
    return source[_zero_arg(first, 'start_byte') - base:_zero_arg(stop, 'start_byte') - base].decode('utf-8')


def _node_label(node: Any, get_text: Callable, keyword: Optional[str] = None) -> str:
    """Return 'KEYWORD  condition_text' for a scope or exit node.

    ``keyword`` overrides the KEYWORD_LABEL lookup for nodes whose kind alone
    doesn't name their role (Ruby block-iterator calls — see _make_item).
    """
    if keyword is None:
        keyword = scope_label(node, _zero_arg(node, 'kind'))
    catch = zig_catch_parts(node)
    # A Zig catch reads from its header up to the handler (`catch |err|`): the legacy
    # header node holds the payload, the 1.25 grammar's payload is the header's sibling.
    text = _between(node, catch[0], catch[1], get_text) if catch is not None else get_text(node)
    first_line = split_lines(text)[0].strip().rstrip(':').rstrip('{').strip()
    lower = first_line.lower()
    kw_lower = keyword.lower()
    if lower.startswith(kw_lower):
        condition = first_line[len(kw_lower):].strip()
    else:
        condition = first_line
    if len(condition) > 80:
        condition = condition[:77] + '...'
    if condition:
        return f'{keyword}  {condition}'
    return keyword


def _end_line(node: Any, get_text: Callable) -> int:
    """1-based last line holding the node's own text, not trailing whitespace.

    Some tree-sitter-language-pack versions (Scala case_clause on 1.12.x-1.14.x) end a node
    after the newline and indent that follow its last token, so the raw end row names the
    next line and the same source gives a different span per pack. Trimming that whitespace
    makes the record identical on every supported pack.
    """
    row: int = _zero_arg(node, 'end_position').row
    text = get_text(node)
    trailing = text[len(text.rstrip()):]
    start_row: int = _zero_arg(node, 'start_position').row
    if text.strip() and '\n' in trailing:
        row = max(start_row, row - trailing.count('\n'))
    return int(row) + 1


def _make_item(
    node: Any,
    depth: int,
    get_text: Callable,
    is_exit: bool = False,
    keyword: Optional[str] = None,
) -> Dict[str, Any]:
    # keyword override: for nodes whose kind alone does not name their role --
    # a Ruby block-iterator `call` (the caller derives FOR/LOOP from the method
    # name) or a Kotlin/Swift jump wrapper (exit_label names it by its keyword).
    node_kind = _zero_arg(node, 'kind')
    resolved = keyword or scope_label(node, node_kind)
    catch = zig_catch_parts(node)
    start_node = catch[0] if catch is not None else node
    return {
        'type': _zero_arg(node, 'kind'),
        'keyword': resolved,
        'label': _node_label(node, get_text, keyword=resolved),
        'line_start': _zero_arg(start_node, 'start_position').row + 1,
        'line_end': _end_line(node, get_text),
        'depth': depth,
        'is_exit': is_exit,
    }


def _block_loop_keyword(node: Any, get_text: Callable) -> Optional[str]:
    """Ruby block-iterator recognizer (BACK-477).

    A ``call`` node carrying a do/brace ``block`` whose called method is a
    known iterator (`.each do`, `.map { }`, `3.times do`) reads as a loop
    even though Ruby gives it no dedicated loop AST node; Kernel#`loop do`
    is a genuine unconditional loop. Returns 'FOR' / 'LOOP' or None.

    The ``block`` field requirement (kind in RUBY_BLOCK_NODES) is what keeps
    this Ruby-scoped and false-positive-free: no other supported grammar's
    `call` node exposes a `do_block`/`block` child, and the no-block
    callsites of the same method names (`Model.find(id)`) carry no block so
    never match — see the taxonomy comment on RUBY_ITERATOR_METHODS.
    """
    if _zero_arg(node, 'kind') != 'call':
        return None
    block = node.child_by_field_name('block')
    if block is None or _zero_arg(block, 'kind') not in RUBY_BLOCK_NODES:
        return None
    method = node.child_by_field_name('method')
    if method is None:
        return None
    name = get_text(method)
    if name in RUBY_LOOP_METHODS:
        return 'LOOP'
    if name in RUBY_ITERATOR_METHODS:
        return 'FOR'
    return None


# ---------------------------------------------------------------------------
# Feature 1: element_outline
# ---------------------------------------------------------------------------

@dataclass
class OutlineDepth:
    """Request-local evidence of recognized subtrees not inspected beyond a depth limit.

    Spans are source bounds, not a count of findings in any selector projection.
    """
    pruned_spans: List[Tuple[int, int]] = field(default_factory=list)

    def record(self, node: Any, start_node: Any = None) -> None:
        start = node if start_node is None else start_node
        self.pruned_spans.append((_zero_arg(start, 'start_position').row + 1,
                                  _zero_arg(node, 'end_position').row + 1))

    def overlaps(self, from_line: int, to_line: int) -> bool:
        return any(start <= to_line and end >= from_line for start, end in self.pruned_spans)


def element_outline(
    func_node: Any,
    get_text: Callable,
    max_depth: int = 3,
    *,
    depth_evidence: Optional[OutlineDepth] = None,
) -> List[Dict[str, Any]]:
    """Return the skeleton within logical depth; optionally record uninspected subtrees."""
    items: List[Dict[str, Any]] = []
    _collect_outline(func_node, depth=1, items=items, get_text=get_text,
                     max_depth=max_depth, depth_evidence=depth_evidence)
    return items


def _collect_outline(
    node: Any,
    depth: int,
    items: List[Dict[str, Any]],
    get_text: Callable,
    max_depth: int,
    depth_evidence: Optional[OutlineDepth] = None,
) -> None:
    """Walk transparent children at one logical depth."""
    for child in _children(node):
        _collect_outline_child(child, depth, depth, items, get_text, max_depth, depth_evidence)


def _collect_scope_interior(
    scope_node: Any,
    scope_depth: int,
    items: List[Dict[str, Any]],
    get_text: Callable,
    max_depth: int,
    depth_evidence: Optional[OutlineDepth] = None,
) -> None:
    """Handlers/alternatives stay at their scope's depth; its body is one level deeper."""
    for child in _children(scope_node):
        _collect_outline_child(child, scope_depth + 1, scope_depth, items, get_text,
                               max_depth, depth_evidence)


def _outline_role(node: Any, get_text: Callable) -> Tuple[Optional[str], Optional[str]]:
    kind = _zero_arg(node, 'kind')
    if kind in ALTERNATIVE_NODES:
        return 'alternative', None
    if kind in FUNCTION_TYPES or opens_scope(node, kind):
        return 'scope', None
    if (keyword := _block_loop_keyword(node, get_text)) is not None:
        return 'scope', keyword
    if (keyword := exit_label(node, kind)) is not None:
        return 'exit', keyword
    return None, None


def _collect_outline_child(
    node: Any, depth: int, alternative_depth: int, items: List[Dict[str, Any]],
    get_text: Callable, max_depth: int, depth_evidence: Optional[OutlineDepth],
) -> None:
    if not _zero_arg(node, 'is_named'):
        return
    if _collect_zig_catch(node, depth, items, get_text, max_depth, depth_evidence):
        return
    role, keyword = _outline_role(node, get_text)
    if role is None:
        _collect_outline(node, depth, items, get_text, max_depth, depth_evidence)
        return
    logical_depth = alternative_depth if role == 'alternative' else depth
    if logical_depth > max_depth:
        if depth_evidence is not None:
            depth_evidence.record(node)
        return
    items.append(_make_item(node, logical_depth, get_text, is_exit=role == 'exit', keyword=keyword))
    # Inspect the boundary once, even at max_depth: a scope's own handlers can
    # be peers, while recognized deeper subtrees stop here without a second walk.
    if role == 'alternative':
        _collect_outline(node, logical_depth + 1, items, get_text, max_depth, depth_evidence)
    elif role == 'scope':
        _collect_scope_interior(node, logical_depth, items, get_text, max_depth, depth_evidence)


def _collect_zig_catch(
    node: Any, depth: int, items: List[Dict[str, Any]], get_text: Callable, max_depth: int,
    depth_evidence: Optional[OutlineDepth] = None,
) -> bool:
    """Keep the normal operand outside the catch scope in the existing walk."""
    catch = zig_catch_parts(node)
    if catch is None:
        return False
    header, handler = catch
    for child in _children(node):
        if _zero_arg(child, 'end_byte') <= _zero_arg(header, 'start_byte'):
            _collect_outline(child, depth, items, get_text, max_depth, depth_evidence)
    if depth > max_depth:
        if depth_evidence is not None:
            depth_evidence.record(node, header)
        return True
    items.append(_make_item(node, depth, get_text))
    _collect_outline(handler, depth + 1, items, get_text, max_depth, depth_evidence)
    return True


# ---------------------------------------------------------------------------
# Feature 2: scope_chain
# ---------------------------------------------------------------------------

def scope_chain(
    root_node: Any,
    line_no: int,
    get_text: Callable,
    unit_start: Optional[Callable[[Any], Optional[int]]] = None,
) -> List[Dict[str, Any]]:
    """Return the ancestor scope chain for a specific line (outermost first).

    `unit_start(node)` is the first line of `node`'s element span when the node is an
    element (its doc comment or decorator, COMMAND_MODEL rule 9), else None; a definition's
    entry starts there, so `--scope` and the element read agree on the unit (BACK-2836).
    """
    chain: List[Dict[str, Any]] = []
    _find_ancestors(root_node, line_no, get_text, chain, depth=0, unit_start=unit_start)
    return chain


def _entry_start(node: Any, default: int, unit_start: Optional[Callable[[Any], Optional[int]]]) -> int:
    start = unit_start(node) if unit_start is not None else None
    return default if start is None else start


def _dart_signature_for_body(body_node: Any) -> Any:
    """Return the `function_signature` node paired with a Dart `function_body`.

    BACK-463: Dart's grammar makes `function_signature` (name + params) and
    `function_body` DISJOINT siblings, not parent/child — so the enclosing
    function's *name* lives in a node that does NOT contain the body's lines.
    `_find_ancestors`' containment walk therefore never visits the signature
    for any line inside the body, silently dropping the DEF from `--scope`'s
    ancestor chain (the IF-but-no-DEF symptom). This resolves the signature
    from the body — the inverse of `treesitter.py:_function_end_node`, which
    resolves the body from the signature for line-range purposes.

    Two shapes (both confirmed via --show-ast):
      top-level:  program → function_signature, function_body        (siblings)
      method:     class_body → method_signature(function_signature), function_body
    """
    prev = _prev_sibling(body_node)
    if prev is None:
        return None
    if _zero_arg(prev, 'kind') == 'function_signature':
        return prev
    if _zero_arg(prev, 'kind') == 'method_signature':
        for child in _children(prev):
            if _zero_arg(child, 'kind') == 'function_signature':
                return child
    return None


def _find_ancestors(
    node: Any,
    line_no: int,
    get_text: Callable,
    chain: List[Dict[str, Any]],
    depth: int,
    unit_start: Optional[Callable[[Any], Optional[int]]] = None,
) -> None:
    """Recursively find scope nodes that contain line_no."""
    start = _zero_arg(node, 'start_position').row + 1
    end = _zero_arg(node, 'end_position').row + 1
    if not (start <= line_no <= end):
        return

    # BACK-463: Dart's function_body is the node that contains the body's
    # lines, but it isn't itself a DEF node — the name lives in a disjoint
    # sibling signature. Synthesize the DEF entry from that signature, spanning
    # signature-start → body-end, before descending into the body's scopes.
    if _zero_arg(node, 'kind') == 'function_body':
        sig = _dart_signature_for_body(node)
        # Only synthesize when the line is purely inside the body. If it falls
        # on the signature itself, the normal DEF_NODES walk already visits
        # function_signature (a sibling subtree) and adds the DEF — synthesizing
        # too would double it.
        if sig is not None and not (
            _zero_arg(sig, 'start_position').row + 1
            <= line_no
            <= _zero_arg(sig, 'end_position').row + 1
        ):
            chain.append({
                'type': 'function_signature',
                'keyword': KEYWORD_LABEL.get('function_signature', 'DEF'),
                'label': _node_label(sig, get_text),
                'line_start': _entry_start(sig, _zero_arg(sig, 'start_position').row + 1, unit_start),
                'line_end': end,
                'depth': depth,
                'condition': None,
            })
            depth += 1

    node_kind = _zero_arg(node, 'kind')
    catch = zig_catch_parts(node)
    catch_start = _zero_arg(catch[0], 'start_position').row + 1 if catch is not None else start
    if (_zero_arg(node, 'is_named') and catch_start <= line_no and
            (opens_scope(node, node_kind) or node_kind in FUNCTION_TYPES)):
        condition = None
        if _zero_arg(node, 'kind') in GATE_NODES:
            from .nav_exits import _get_condition  # noqa: PLC0415 — avoid import-time cost for non-JSON callers
            cond = _get_condition(node, get_text)
            condition = cond['text'] if cond else None
        chain.append({
            'type': _zero_arg(node, 'kind'),
            'keyword': scope_label(node, node_kind),
            'label': _node_label(node, get_text),
            'line_start': _entry_start(node, catch_start, unit_start),
            'line_end': end,
            'depth': depth,
            'condition': condition,
        })
        depth += 1

    for child in _children(node):
        _find_ancestors(child, line_no, get_text, chain, depth, unit_start)


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------

def render_outline(
    func_name: str,
    func_start: int,
    func_end: int,
    items: List[Dict[str, Any]],
    depth: int = 3,
) -> str:
    """Render an element_outline result as text."""
    lines = [f'DEF {func_name}  L{func_start}→L{func_end}']
    for item in items:
        if item['depth'] > depth:
            continue
        indent = '  ' * item['depth']
        lrange = f'L{item["line_start"]}→L{item["line_end"]}' if item['line_start'] != item['line_end'] else f'L{item["line_start"]}'
        lines.append(f'{indent}{item["label"]}  {lrange}')
    return '\n'.join(lines)


def render_scope_chain(line_no: int, chain: List[Dict[str, Any]], line_text: str = '',
                       read_command: str = '') -> str:
    """Render a scope_chain result as text. *read_command* names the command that reads
    the innermost unit when its label alone does not (a repeated markdown heading, BACK-2839)."""
    if not chain:
        suffix = f': {line_text}' if line_text else ' is at module/function top level (no enclosing scope blocks)'
        return f'▶ L{line_no}{suffix}'

    MAX_CHAIN = 8
    lines = []
    truncated = len(chain) > MAX_CHAIN
    if truncated:
        hidden = len(chain) - MAX_CHAIN
        outer = chain[:2]
        inner = chain[-(MAX_CHAIN - 2):]
        for item in outer:
            indent = '  ' * item['depth']
            lrange = f'L{item["line_start"]}→L{item["line_end"]}'
            lines.append(f'{indent}{item["keyword"]:<8}{lrange:<16}{item["label"]}')
        lines.append(f'  ... ({hidden} more levels)')
        for item in inner:
            indent = '  ' * item['depth']
            lrange = f'L{item["line_start"]}→L{item["line_end"]}'
            lines.append(f'{indent}{item["keyword"]:<8}{lrange:<16}{item["label"]}')
    else:
        for item in chain:
            indent = '  ' * item['depth']
            lrange = f'L{item["line_start"]}→L{item["line_end"]}'
            lines.append(f'{indent}{item["keyword"]:<8}{lrange:<16}{item["label"]}')

    innermost_depth = chain[-1]['depth'] + 1
    indent = '  ' * innermost_depth
    lines.append('')
    if line_text:
        lines.append(f'{indent}▶ L{line_no}: {line_text}')
    else:
        lines.append(f'{indent}▶ L{line_no} is here')
    if read_command:
        lines.extend(['', f'Read the section: {read_command}'])
    return '\n'.join(lines)


def render_branchmap(
    items: List[Dict[str, Any]],
    from_line: int,
    to_line: int,
) -> str:
    """Render filtered element_outline items as a branch/exception map."""
    if not items:
        return f'No branch nodes found in L{from_line}→L{to_line}'
    lines: List[str] = []
    for item in items:
        indent = '  ' * item['depth']
        if item['line_start'] != item['line_end']:
            lrange = f'L{item["line_start"]}→L{item["line_end"]}'
        else:
            lrange = f'L{item["line_start"]}'
        lines.append(f'{indent}{item["label"]}  {lrange}')
    return '\n'.join(lines)
