"""PHP imports: ``use`` declarations and ``require``/``include`` targets.

The generic tree-sitter extractor reads and resolves the statements; what is PHP's own is here: an include target
built by concatenation (``__DIR__ . '/x.php'``, ``ABSPATH . WPINC . '/version.php'``) and the ``define()``d constants
such a target names.
"""

from pathlib import Path
from typing import Any, ClassVar, Dict, FrozenSet, List, Optional, Tuple

from ...core import node_children as _children
from ...core.node_taxonomy import edge_scope
from .base import register_extractor
from .generic import _GenericTreeSitterImportExtractor, _ImportSpec
from .spelling import is_plain_string
from .types import ImportStatement

# BACK-564: sentinel distinguishing "this node's target isn't a concatenation
# expression, fall back to the ordinary text-based `_build` path" from a
# genuine `None` result ("this concatenation was classified and honestly
# skipped — do not fabricate an edge, do not fall back to text parsing
# either, since text parsing would produce a *worse*, garbage module_name").
_NOT_CONCAT = object()


class _RecordedLookups(dict):
    """A constant index that counts the names a concatenation found in it, so the statement
    can say its target came through a project constant (the edge's via, BACK-1054)."""

    def __init__(self, index: Dict[str, Tuple[str, str]]):
        super().__init__(index)
        self.hits = 0

    def get(self, key: Any, default: Any = None) -> Any:
        if key in self:
            self.hits += 1
        return super().get(key, default)


_PHP_SPEC = _ImportSpec(
    import_node_types=frozenset({
        'namespace_use_declaration',
        'require_expression',
        'require_once_expression',
        'include_expression',
        'include_once_expression',
    }),
    keywords=frozenset({
        'use', 'function', 'const',
        'require', 'require_once', 'include', 'include_once',
    }),
    module_separator='\\',  # `use App\Models\User`
    source_extensions=frozenset({'.php'}),
    # BACK-547 scale-out: `namespace_definition` → `namespace_name` (PSR-4
    # `namespace App\Models;`) feeds the same honest-decline inventory as
    # Java/Kotlin. (No nested_member_fallback: `\` namespace components are
    # StudlyCaps, so the Uppercase gate can't tell package from type.)
    package_node_types=frozenset({'namespace_definition'}),
    # BACK-564: real PHP require/include targets are almost never a bare
    # string literal — they're built by concatenation (`__DIR__ . '/x.php'`,
    # `ABSPATH . WPINC . '/version.php'`). See `_concat_to_import` and the
    # `_ImportSpec.concat_relative_node_types` docstring for the resolution
    # rules (only the `__DIR__`/`dirname(__FILE__)` idiom resolves; framework
    # constants like ABSPATH are an honest skip, not a fabricated edge).
    concat_relative_node_types=frozenset({
        'require_expression', 'require_once_expression',
        'include_expression', 'include_once_expression',
    }),
    # BACK-565: the ABSPATH/WPINC-family residual left after BACK-564 —
    # WordPress bootstraps these via `define('ABSPATH', __DIR__ . '/')` in
    # wp-load.php/wp-settings.php/wp-admin/*.php. See extract_constant_defines
    # and _resolve_concat_operand for the resolution rules (only a constant
    # proven to have exactly one absolute value project-wide substitutes;
    # multiple distinct values or an unrecognized expression shape is an
    # honest skip, never fabricated).
    constant_define_call_names=frozenset({'define'}),
)


@register_extractor
class PhpImportExtractor(_GenericTreeSitterImportExtractor):
    extensions = {'.php'}
    language_name = 'PHP'
    spec = _PHP_SPEC

    def _node_to_import(
        self, node, analyzer, file_path: Path,
        constant_index: Optional[Dict[str, Tuple[str, str]]] = None,
    ) -> Optional[ImportStatement]:
        target: Any = _NOT_CONCAT
        if node.type in self.spec.concat_relative_node_types:
            target = self._concat_to_import(node, analyzer, file_path, constant_index)
        statement: Optional[ImportStatement] = (
            super()._node_to_import(node, analyzer, file_path, constant_index) if target is _NOT_CONCAT else target)
        if statement is not None:
            statement.scope = edge_scope(node)
            statement.dynamic = True
        return statement

    # BACK-564: PHP require/include targets built by string concatenation
    # (`__DIR__ . '/x.php'`) are the dominant real-world idiom (0/387 WordPress
    # core edges use a bare literal) and the text-based `_build` path below
    # cannot parse them — it only strips characters off the ends of the whole
    # remainder string, leaving operator/constant text embedded in
    # `module_name`. These three helpers walk the AST structurally instead,
    # the same approach `_call_to_import` already uses for Ruby/Lua.

    _DIR_RELATIVE_NAME: ClassVar[str] = '__DIR__'
    _DIRNAME_CALLEE: ClassVar[str] = 'dirname'
    _FILE_CONST_NAME: ClassVar[str] = '__FILE__'

    def _node_to_imports(
        self, node, analyzer, file_path: Path,
        constant_index: Optional[Dict[str, Tuple[str, str]]] = None,
    ) -> List[ImportStatement]:
        """One statement per name a ``use`` declares (BACK-3197): ``use A, B;`` and ``use P\\{A, B};`` are one import
        each, and keep the declaration's line and source text, as Scala's selector lists do."""
        if node.type != 'namespace_use_declaration':
            return super()._node_to_imports(node, analyzer, file_path, constant_index)
        source_line, scope = analyzer._get_node_text(node).strip(), edge_scope(node)
        statements = []
        for name, alias in self._use_targets(node, analyzer):
            statement = self._build(name, node, file_path)
            if statement is not None:
                statement.alias, statement.source_line = alias, source_line
                statement.scope, statement.dynamic = scope, False
                statements.append(statement)
        return statements

    @staticmethod
    def _use_targets(node, analyzer) -> List[Tuple[str, Optional[str]]]:
        """``(qualified name, alias)`` for each clause of a ``use`` declaration, a group's prefix joined on."""
        children = _children(node)
        group = next((child for child in children if child.type == 'namespace_use_group'), None)
        prefix = ''
        if group is not None:
            prefix = next((analyzer._get_node_text(c).strip('\\') + '\\' for c in children if c.type == 'namespace_name'), '')
            children = _children(group)
        targets: List[Tuple[str, Optional[str]]] = []
        for clause in children:
            if clause.type != 'namespace_use_clause':
                continue
            names = [analyzer._get_node_text(c) for c in _children(clause) if c.type in ('name', 'qualified_name')]
            if names and names[0]:  # the grammar reads an empty name after a group's trailing comma
                targets.append((prefix + names[0], names[1] if len(names) > 1 else None))
        return targets

    def _concat_to_import(
        self, node, analyzer, file_path: Path,
        constant_index: Optional[Dict[str, Tuple[str, str]]] = None,
    ):
        """Structural extraction for a require/include node whose target is a
        concatenation expression (``binary_expression`` chained on ``.``).

        Returns:
          * an :class:`ImportStatement` when the concatenation resolves —
            either BACK-564's single-operand ``__DIR__``/``dirname(__FILE__)``
            idiom (``module_name`` is the trailing fragment, ``is_relative=
            True``, resolved file-relative exactly as before), or BACK-565's
            constant-substitution chain (``module_name`` is the fully
            resolved absolute path, ``is_relative=False`` — see
            :meth:`_resolve_concat_operand`).
          * ``None`` (honest skip, never a fabricated edge) when neither
            shape applies — an unknown/ambiguous framework constant, a
            variable, or any shape this doesn't recognize.
          * the module-level ``_NOT_CONCAT`` sentinel when the node's target
            is some other shape this method doesn't recognize at all (should
            not occur for well-formed PHP require/include — a defensive
            fallback to the old text-based ``_build`` path, not a designed
            case).

        BACK-680 (second-corpus overfit guard, osCommerce): a bare string
        literal target written PHP's call-style way — ``require('includes/
        foo.php');`` (the dominant real-world form: 534/544 of this corpus's
        require/include statements use parens, vs. only 10/1,521 in
        WordPress's oracle corpus) — was, before this fix, left for the
        caller's ``_NOT_CONCAT`` fallback to ``_build()``, whose keyword-
        stripping tokenizer splits the raw statement text on spaces
        (``text.split(' ')``) and pops leading tokens matching
        ``self.spec.keywords`` exactly. ``require('includes/foo.php')`` has
        no space between the ``require`` keyword and its opening paren, so
        the *entire* raw text is one token — it never equals the bare
        keyword ``'require'``, the strip loop does nothing, and
        ``module_name`` ends up as the literal garbage string
        ``"require('includes/foo.php')"``. That string still contains a
        ``/`` (from the real path inside it), so ``_looks_like_path``
        (checked later in ``_resolve_module``) still says yes and a real
        resolution is attempted — against the garbage text, which of course
        never matches a real file. **Zero edges for every parenthesized
        bare-literal require/include in the corpus, never a wrong edge, just
        silently nothing** — the same "detects the node, mis-derives what's
        inside it" failure shape BACK-564 already found for concatenation
        targets, one syntactic form later. WordPress's own oracle corpus is
        both near-parenthesis-free AND has zero bare-literal statements, so
        neither the paren-unwrapping gap nor this one ever surfaced there;
        osCommerce's parenthesized-bare-literal idiom hits both at once.
        Fixed here by handling the bare-``string`` target explicitly and
        structurally — the same AST-walk approach the concatenation idioms
        above already use — instead of ever routing a require/include target
        through ``_build()``'s text tokenizer.

        Also unwraps a ``parenthesized_expression`` wrapper before dispatch
        (tree-sitter nests a parenthesized target one level deeper than the
        unparenthesized ``require EXPR;`` form): before this fix,
        ``_first_child_of_kind(node, 'binary_expression')`` only ever checked
        *direct* children of the require/include node, so a parenthesized
        concatenation target (``require(OSCOM_BASE_DIR . 'x.php');``) also
        silently missed the concat idiom above and fell through to the same
        broken tokenizer path.
        """
        target = self._require_target_node(node)
        if target is None:
            return _NOT_CONCAT

        if is_plain_string(target):
            # Bare string literal — PHP's `require`/`include` semantics
            # resolve an unqualified relative path against the importing
            # file's own directory (never a project root), same as Ruby's
            # `require_relative` — hence `is_relative=True` unconditionally,
            # not gated on a leading `.` the way `_build()`'s generic path
            # requires.
            content = self._first_descendant_text(target, analyzer, ('string_content',))
            if not content:
                return None
            module_name = content.lstrip('/')
            if not module_name:
                return None
            return ImportStatement(
                file_path=file_path,
                line_number=node.start_point.row + 1,
                module_name=module_name,
                imported_names=[],
                is_relative=True,
                import_type='include',
                alias=None,
                source_line=analyzer._get_node_text(node).strip(),
                skip_unused=True,
            )

        if target.type != 'binary_expression':
            # A variable (`$file`), a method/static call
            # (`$tpl->getFile(...)`, `OSCOM::getConfig(...)`), or anything
            # else this doesn't recognize — genuinely dynamic or unknown.
            # Honest skip: never fabricate an edge for it.
            return None

        concat = target

        # BACK-564 idiom, tried first and unchanged: a single-operand
        # `__DIR__ . 'x.php'` / `dirname( __FILE__ ) . 'x.php'` concatenation
        # resolves file-relative via the same machinery as Ruby's
        # `require_relative`. Checked structurally exactly as before this
        # session so this path's output (module_name/is_relative) is
        # byte-identical for every case it already handled.
        fragment = self._trailing_string_fragment(concat, analyzer)
        leading = self._leading_operand(concat)
        if fragment is not None and leading is not None and self._is_dir_relative_operand(leading, analyzer):
            module_name = fragment.lstrip('/')
            if not module_name:
                return None
            return ImportStatement(
                file_path=file_path,
                line_number=node.start_point.row + 1,
                module_name=module_name,
                imported_names=[],
                is_relative=True,
                import_type='include',
                alias=None,
                source_line=analyzer._get_node_text(node).strip(),
                skip_unused=True,
            )

        # BACK-565: not the single-operand idiom above (e.g. a 3-operand
        # `ABSPATH . WPINC . '/version.php'` chain, whose leading operand is
        # itself a nested `binary_expression`) — try resolving the whole
        # chain against `constant_index`, substituting any operand that
        # names a project constant proven to have exactly one absolute
        # value. Still never a guess: any operand that doesn't reduce to a
        # literal, the magic-constant idiom, or an indexed constant fails
        # the whole statement.
        known = _RecordedLookups(constant_index or {})
        resolved = self._resolve_concat_operand(concat, analyzer, file_path, known)
        if resolved is None:
            return None
        anchor, tail = resolved
        if anchor is None:
            # Every operand in the chain reduced to plain text with no
            # absolute anchor anywhere (e.g. two unrecognized/ambiguous
            # constants) — nothing to resolve a file against, and this is a
            # different idiom than the file-relative one above, so don't
            # guess base_path here either.
            return None
        remainder = tail.lstrip('/')
        if not remainder:
            return None
        module_name = str(anchor / remainder)

        return ImportStatement(
            file_path=file_path,
            line_number=node.start_point.row + 1,
            module_name=module_name,
            imported_names=[],
            is_relative=False,
            import_type='include',
            alias=None,
            source_line=analyzer._get_node_text(node).strip(),
            skip_unused=True,
            through_constant=known.hits > 0,
        )

    _REQUIRE_KEYWORD_KINDS: ClassVar[FrozenSet[str]] = frozenset({
        'require', 'require_once', 'include', 'include_once',
    })

    @classmethod
    def _require_target_node(cls, node):
        """The actual target expression of a require/include node — the
        first non-keyword child, unwrapping one ``parenthesized_expression``
        wrapper (PHP's ``require(EXPR);`` call-style, tree-sitter nests the
        real target one level deeper than the unparenthesized ``require
        EXPR;`` form). Returns ``None`` only for a malformed/unrecognized
        node shape (no non-keyword child, or an empty parenthesized
        expression) — the caller treats that as "don't know", not "dynamic".
        """
        for child in _children(node):
            if child.type in cls._REQUIRE_KEYWORD_KINDS:
                continue
            if child.type == 'parenthesized_expression':
                inner = [c for c in _children(child) if c.type not in ('(', ')')]
                return inner[0] if inner else None
            return child
        return None

    @staticmethod
    def _trailing_string_fragment(binary_expr, analyzer) -> Optional[str]:
        """The rightmost operand of a (possibly chained) ``.`` concatenation,
        if it is a plain string literal — the last-appended path fragment in
        e.g. ``ABSPATH . WPINC . '/version.php'`` (the trailing ``string``
        node, tree-sitter's PHP grammar being left-associative so the
        outermost ``binary_expression``'s direct children are the *last*
        two operands). Returns ``None`` if the rightmost operand isn't a bare
        string (a variable, a call, ...).
        """
        children = _children(binary_expr)
        if not children:
            return None
        last = children[-1]
        if not is_plain_string(last):
            return None
        content = PhpImportExtractor._first_descendant_text(
            last, analyzer, ('string_content',)
        )
        return content

    @staticmethod
    def _leading_operand(binary_expr):
        """The operand left of the final ``.`` in a concatenation chain — for
        ``__DIR__ . '/x.php'`` that's the ``__DIR__`` name node; for
        ``ABSPATH . WPINC . '/version.php'`` that's the nested
        ``binary_expression`` for ``ABSPATH . WPINC`` (deliberately NOT
        unwrapped further — a multi-segment leading chain never reduces to
        the single-operand ``__DIR__``/``dirname(__FILE__)`` idiom, so
        :meth:`_is_dir_relative_operand` correctly rejects it as-is).
        """
        children = _children(binary_expr)
        if len(children) < 2:
            return None
        return children[0]

    @classmethod
    def _is_dir_relative_operand(cls, operand, analyzer) -> bool:
        """True when ``operand`` is PHP's directory-relative magic-constant
        idiom: the bare ``__DIR__`` constant, or a ``dirname( __FILE__ )``
        call. Anything else (a framework constant like ``ABSPATH``, a
        variable, a nested concatenation) returns False — the caller treats
        that as an honest skip, not a guess.
        """
        kind = operand.type
        if kind == 'name':
            return bool(analyzer._get_node_text(operand).strip() == cls._DIR_RELATIVE_NAME)
        if kind == 'function_call_expression':
            callee = cls._first_child_of_kind(operand, 'name')
            if callee is None or analyzer._get_node_text(callee).strip() != cls._DIRNAME_CALLEE:
                return False
            args = cls._first_child_of_kind(operand, 'arguments')
            if args is None:
                return False
            arg_text = cls._first_descendant_text(args, analyzer, ('name',))
            return arg_text is not None and arg_text.strip() == cls._FILE_CONST_NAME
        return False

    # BACK-565: PHP framework-constant substitution (`ABSPATH`, `WPINC`, ...).
    # WordPress's own corpus defines these via `define()` at each bootstrap
    # file's top level, anchored at *that file's own location* — never a
    # single universal value guessed from the constant name. These three
    # helpers build (extract_constant_defines) and consume
    # (_resolve_concat_operand/_resolve_leaf_operand) a project-wide index of
    # such constants, reusing _leading_operand/_trailing_string_fragment's
    # single-level shape one level deeper for arbitrary-length chains.

    @classmethod
    def _operand_anchor(cls, operand, analyzer, file_path: Path) -> Optional[Path]:
        """The absolute directory PHP's ``__DIR__``/``dirname(__FILE__)``/
        ``dirname(__DIR__)`` magic-constant idiom names when used as a
        concatenation operand, anchored at ``file_path``'s own location —
        ``None`` when ``operand`` isn't one of these shapes (a framework
        constant, a variable, or anything else :meth:`_resolve_leaf_operand`
        must instead try against the constant index).

        ``dirname(__DIR__)`` (one directory above the current file, real
        WordPress idiom: ``wp-admin/load-scripts.php`` defines ``ABSPATH``
        this way) is new relative to :meth:`_is_dir_relative_operand`, which
        only ever needed the single-level ``__DIR__``/``dirname(__FILE__)``
        case for a *require target* directly. Both are equally derivable
        from the file's own path — no guessing involved — so recognizing it
        here is a strict widening, never a fabrication risk.

        Also handles PHP's ``dirname($path, $levels)`` two-argument form
        (real WordPress idiom: ``wp-admin/maint/repair.php`` requires
        ``dirname( __DIR__, 2 ) . '/wp-load.php'``) — ``$levels`` is a
        literal integer applying ``dirname()`` that many times, so it's
        exactly as derivable as the single-level form, just walking that
        many extra parents.
        """
        kind = operand.type
        if kind == 'name':
            if analyzer._get_node_text(operand).strip() == cls._DIR_RELATIVE_NAME:
                return file_path.parent
            return None
        if kind == 'function_call_expression':
            callee = cls._first_child_of_kind(operand, 'name')
            if callee is None or analyzer._get_node_text(callee).strip() != cls._DIRNAME_CALLEE:
                return None
            args = cls._first_child_of_kind(operand, 'arguments')
            if args is None:
                return None
            arg_nodes = [c for c in _children(args) if c.type == 'argument']
            if not arg_nodes:
                return None
            arg_text = cls._first_descendant_text(arg_nodes[0], analyzer, ('name',))
            if arg_text is None:
                return None
            arg_text = arg_text.strip()
            if arg_text == cls._FILE_CONST_NAME:
                base = file_path.parent
            elif arg_text == cls._DIR_RELATIVE_NAME:
                base = file_path.parent.parent
            else:
                return None
            levels = 1
            if len(arg_nodes) >= 2:
                levels_text = cls._first_descendant_text(arg_nodes[1], analyzer, ('integer',))
                if levels_text is None or not levels_text.strip().isdigit():
                    # A non-literal levels argument (a variable, an
                    # expression) can't be resolved without guessing.
                    return None
                levels = int(levels_text.strip())
                if levels < 1:
                    return None
            for _ in range(levels - 1):
                base = base.parent
            return base
        return None

    def _resolve_leaf_operand(
        self, node, analyzer, file_path: Path,
        known_constants: Dict[str, Tuple[str, str]],
    ) -> Optional[Tuple[Optional[Path], str]]:
        """Resolve a single (non-``.``-chained) concatenation operand.

        Returns ``(anchor, fragment)`` — ``anchor`` is the absolute
        directory the operand names (``__DIR__``-family idiom or an indexed
        ``('absolute', ...)`` constant), or ``None`` when the operand
        contributes only relative text (a bare string literal, or an
        indexed ``('literal', ...)`` constant). Returns ``None`` (not a
        tuple) when the operand can't be classified at all — a variable, an
        unrecognized call, or an identifier absent from (or ambiguous in,
        see :meth:`extract_constant_defines`) ``known_constants``: the
        caller must treat that as an honest skip of the whole statement.
        """
        kind = node.type
        if is_plain_string(node):
            content = self._first_descendant_text(node, analyzer, ('string_content',))
            if content is None:
                return None
            return (None, content)
        anchor = self._operand_anchor(node, analyzer, file_path)
        if anchor is not None:
            return (anchor, '')
        if kind == 'name':
            name = analyzer._get_node_text(node).strip()
            if name in (self._DIR_RELATIVE_NAME, self._FILE_CONST_NAME):
                # A bare __DIR__/__FILE__ that _operand_anchor already
                # rejected (e.g. bare __FILE__ names a whole file path, not
                # a directory) — not the idiom, and not a constant lookup
                # either.
                return None
            value = known_constants.get(name)
            if value is None:
                return None
            value_kind, value_data = value
            if value_kind == 'literal':
                return (None, value_data)
            return (Path(value_data), '')
        return None

    def _resolve_concat_operand(
        self, node, analyzer, file_path: Path,
        known_constants: Dict[str, Tuple[str, str]],
    ) -> Optional[Tuple[Optional[Path], str]]:
        """Resolve a (possibly chained) ``.`` concatenation expression to
        ``(anchor, fragment)`` by walking it structurally, substituting any
        operand found in ``known_constants``.

        ``anchor`` is ``None`` when nothing in the chain set an absolute
        base (pure literal/constant text — the caller decides what, if
        anything, to resolve that relative to); otherwise it's the single
        absolute directory the chain is anchored to. ``fragment`` is the
        concatenation of every operand's text, in order, with the anchor's
        own contribution folded to ``''`` (the anchor names a directory, not
        text to append). A second anchor appearing anywhere but the very
        start of the chain is a shape this doesn't model (which operand
        actually applies is ambiguous) — honest skip, ``None``.
        """
        if node.type != 'binary_expression':
            return self._resolve_leaf_operand(node, analyzer, file_path, known_constants)
        children = _children(node)
        if len(children) < 2:
            return None
        left, right = children[0], children[-1]
        left_result = self._resolve_concat_operand(left, analyzer, file_path, known_constants)
        if left_result is None:
            return None
        anchor, fragment = left_result
        right_result = self._resolve_leaf_operand(right, analyzer, file_path, known_constants)
        if right_result is None:
            return None
        right_anchor, right_fragment = right_result
        if right_anchor is not None:
            if anchor is not None:
                # Two anchors in one chain (e.g. `ABSPATH . WP_CONTENT_DIR`)
                # — which one the resulting path is actually relative to is
                # ambiguous. Never guess.
                return None
            anchor = right_anchor
        return (anchor, fragment + right_fragment)

    @staticmethod
    def _first_argument_value(argument_node):
        """The real expression a PHP ``argument`` wrapper node holds — tree-
        sitter's grammar wraps each call argument in its own ``argument``
        node (e.g. ``define('X', __DIR__ . '/')``'s ``arguments`` node has
        two ``argument`` children, each with exactly one meaningful child:
        the ``string``/``binary_expression``/... the caller actually wants).
        """
        for child in _children(argument_node):
            return child
        return None

    def extract_constant_defines(
        self, file_path: Path,
        known_constants: Optional[Dict[str, Tuple[str, str]]] = None,
    ) -> List[Tuple[str, Tuple[str, str]]]:
        """``(name, ('literal', str) | ('absolute', str))`` pairs for every
        ``define('NAME', <expr>)`` call in this file (BACK-565), feeding the
        project-wide constant index :meth:`_resolve_concat_operand` looks up
        to resolve WordPress-style framework-constant require/include
        concatenations (``ABSPATH . WPINC . '/version.php'``).

        ``<expr>`` is classified the same way :meth:`_resolve_concat_operand`
        classifies any concatenation operand:
          * a bare string literal (``'wp-includes'``) → ``('literal', ...)``,
            a relative fragment anchored nowhere;
          * ``__DIR__``/``dirname(__FILE__)``/``dirname(__DIR__)``, alone or
            concatenated onto a literal tail → ``('absolute', ...)``,
            anchored at *this defining file's own location* (never a
            universal value guessed from the constant's name — the real
            corpus defines ``ABSPATH`` differently in different files, see
            BACK-565's backlog writeup);
          * a further constant reference already present in
            ``known_constants`` (real WordPress shape:
            ``WP_CONTENT_DIR = ABSPATH . 'wp-content'``,
            ``WP_PLUGIN_DIR = WP_CONTENT_DIR . '/plugins'``) → substituted
            and folded in, so the caller's fixed-point re-scan (constants
            are declared in file-walk order, not dependency order) converges
            on multi-level chains too.

        Anything else (a variable, a function call other than ``dirname``,
        a ternary, ...) is skipped for that one ``define()`` — no entry is
        produced, never a guessed one.
        """
        analyzer = self._get_analyzer(file_path)
        if analyzer is None:
            return []
        known = known_constants or {}
        results: List[Tuple[str, Tuple[str, str]]] = []
        for node in analyzer._find_nodes_by_type('function_call_expression'):
            callee = self._first_child_of_kind(node, 'name')
            if callee is None:
                continue
            if analyzer._get_node_text(callee).strip() not in self.spec.constant_define_call_names:
                continue
            args_node = self._first_child_of_kind(node, 'arguments')
            if args_node is None:
                continue
            arg_wrappers = [c for c in _children(args_node) if c.type == 'argument']
            if len(arg_wrappers) < 2:
                continue
            name_expr = self._first_argument_value(arg_wrappers[0])
            value_expr = self._first_argument_value(arg_wrappers[1])
            if name_expr is None or value_expr is None or not is_plain_string(name_expr):
                continue
            const_name = self._first_descendant_text(name_expr, analyzer, ('string_content',))
            if not const_name:
                continue
            resolved = self._resolve_concat_operand(value_expr, analyzer, file_path, known)
            if resolved is None:
                continue
            anchor, fragment = resolved
            if anchor is not None:
                value: Tuple[str, str] = ('absolute', str(anchor / fragment.lstrip('/')))
            else:
                if not fragment:
                    continue
                value = ('literal', fragment)
            results.append((const_name, value))
        return results
