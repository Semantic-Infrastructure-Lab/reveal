"""Ratchet: shared infrastructure is called through its seam, never re-implemented.

Reliability program (BACK-1512), phase 1. Each rule below is a concern that should have
one home. Copies of it outside that home are where recurring bug classes come from:
24+ directory walkers each apply ``--exclude``/``REVEAL_IGNORE``/dot-dir skipping their
own way; direct ``get_parser`` calls skip the parse cache and the missing-grammar check;
``sys.exit`` and ``print`` outside the CLI/rendering layer force ``mcp_server`` to
capture stdout under a global lock and catch ``SystemExit`` as control flow.

Existing offenders are frozen per rule and per file in ``scripts/boundary_baseline.json``.
A file may not rise above its count (a regression) or sit below it without the baseline
being lowered (``--update-baseline``), so each count only ever falls. The removal task
behind each rule drives its count to zero.

Rules (home = where the concern is allowed to live):

``walker`` (BACK-1515 -> BACK-1223)
    ``os.walk``, ``.rglob()``, ``.glob()`` / ``glob.glob()`` with ``**`` or
    ``recursive=True``, and a one-level listing (``iterdir``/``scandir``/``listdir``) in a
    function that recurses (directly or through other functions in the module), in a
    helper such a function calls, or in a ``while`` loop that grows a worklist (BACK-1573).
    Home: ``reveal/utils/path_utils.py`` (``_walk_code_files``, ``walk_tree``,
    ``list_dir``). A walk over something that is not the user's target (reveal's own
    package, its cache, ~/.claude) is legitimate: mark it ``# boundary-ok: walker -- <why>``.
``tree-sitter-import`` (BACK-1046 -> BACK-1045)
    ``import tree_sitter*`` / ``from tree_sitter* import``. Home:
    ``reveal/core/treesitter*.py``. Imports under ``if TYPE_CHECKING:`` are exempt.
``exit`` (BACK-1368 -> BACK-916)
    ``sys.exit``, ``os._exit``, builtin ``exit()``/``quit()``, ``raise SystemExit``.
    Home: ``reveal/cli/`` and the console-script entry points (``main.py``,
    ``__main__.py``, ``mcp_server.py``).
``print`` (BACK-1368 -> BACK-916)
    ``print()``, ``sys.stdout.write``, ``sys.stderr.write``. Home: the rendering layer --
    ``reveal/cli/``, ``reveal/rendering/``, ``reveal/display/``, ``render*.py`` modules,
    ``*Renderer`` classes -- and ``main.py``/``__main__.py``. (BACK-916 merges those
    rendering homes and retires the print-based contract; this rule only keeps print out
    of analysis code meanwhile.) ``mcp_server.py`` is NOT a home: stdout is its JSON-RPC
    stream.
``argv`` (BACK-1058)
    ``sys.argv`` (and ``from sys import argv``). Home: ``reveal/main.py::main``, which parses
    it once into a ``reveal.cli.invocation.Invocation``; everything else asks
    ``current_invocation()``. A raw re-read is how ``reveal --format json overview`` missed
    the subcommand, ``-qc`` copied nothing, and MCP provenance named the server as the command.
``subcommand-output`` (BACK-1544 -> BACK-1059)
    ``add_cli_contract_fields()``: a ``reveal <name>`` result's JSON envelope. Home:
    ``reveal/cli/routing/subcommand.py::emit_subcommand_result``, which also acts on the
    result's outcome (a failed result exits 1, a cut list is printed), and the envelope
    builder it prints, ``subcommand_json`` (also what check's ``--also-json`` writes). A
    runner that built its own envelope never acted on the outcome, which is how ``reveal
    overview`` lost its cut line.

``display-path`` (BACK-1635)
    An f-string field in the rendering layer whose expression is a bare path
    (``{path}``, ``{file_path}``, ``{x.path}``). ``str(Path)`` prints ``\\`` on Windows, and
    ``--matrix`` is Linux-only, so nothing else catches it. Scope: ``reveal/display/`` and
    ``reveal/cli/routing/``, the file views that print a ``Path`` they were handed. Adapter
    renderers print a ``path`` out of a result dict, which the router already spells with ``/``
    (BACK-1530 path pass), so they are out of scope. Write the path
    with ``to_posix()``/``as_spelled()`` (``reveal/utils/path_utils.py``); a field that is
    already a ``/`` string (a URI, a relative name built with ``as_posix()``) takes
    ``# boundary-ok: display-path -- <why>``.

``oserror-cause`` (BACK-2249)
    An f-string that interpolates an ``OSError``-family exception bound by ``except`` or annotated on a
    parameter (``{error}``, ``{type(error).__name__}: {error}``). ``str(OSError)`` embeds the absolute
    filename (``[Errno 13] Permission denied: '/abs/dir'``), so the host path reached ``causes`` and
    ``message`` beside a path field spelled relative. Home: ``reveal/utils/path_utils.py::failure_of``,
    which records an exception as a ``PathFailure`` (path field apart, cause = class and ``strerror``).
    A logging call is not output (the log is a debugging sink), and ``reveal/rules/validation/`` holds
    reveal's own source self-checks, which run on a maintainer's checkout and have no path argument to
    carry the file apart, so both are out of scope. An f-string holding both ``{type(X).__name__}`` and
    ``{X}`` is checked whatever bound ``X`` (BACK-2948). A failure record (a dict literal holding ``type(X).__name__``)
    is checked whatever bound ``X``: its ``str(X)``, ``repr(X)`` or ``f'{X}'`` is flagged, and its message is
    ``reveal/utils/causes.py::failure_message(X)`` (BACK-2925). ``except Exception`` catches an OSError too, so a record
    field (a dict value, ``record['reason'] = ...``, a keyword argument) holding the text of a name a broad handler or
    annotation bound is flagged as well (BACK-3165); its text elsewhere (a printed line, a raise) is not. A site whose error has no filename to leak (a network socket, a DNS lookup) takes
    ``# boundary-ok: oserror-cause -- <why>``.

``silent-except`` (BACK-1638 -> BACK-1059)
    Uses B006's Python handler policy for broad catches, including computed fallbacks,
    assignments and debug-only logs. Required failures must be re-raised, returned as
    explicit diagnostics, or logged at WARNING or above. Narrow expected exceptions.
    Documented intentional fallbacks and deferred visible signals follow the same
    B006 policy. Bare catches and optional-import probes retain boundary-specific
    handling; boundary-ok markers require a concrete reason.

``broad-except`` (BACK-1059)
    A handler that catches ``Exception``/``BaseException`` (alone or in a tuple) with no stated
    reason. A broad catch is legitimate only at a boundary that must not take the run down
    (a rule over a hostile file, optional telemetry, a plugin import); there it names why:
    ``# boundary-ok: broad-except -- <why>`` or ``# noqa: BLE001 - <why>`` on the ``except``
    line. Everywhere else, narrow it to the expected errors and surface the failure through
    the outcome seam. ``silent-except`` (above) stays the stricter gate on handlers that
    hide the failure; this one counts the handlers nobody justified.

``splitlines`` (BACK-1722)
    ``.splitlines()`` on anything. ``str.splitlines()`` ends a line at form feed, vertical tab,
    FS/GS/RS, NEL and U+2028/U+2029 as well as at ``\\n``, so every line number after a GNU C
    ``^L`` page break was one too high against tree-sitter, ``grep -n`` and editors. File content
    is split with ``reveal.utils.lines.split_lines``. A site that splits something that is not
    file content (subprocess output, a rendered or help string) is marked
    ``# boundary-ok: splitlines -- <why>``.

``bare-get-structure-kwargs`` (BACK-2214; Surface pilot BACK-2344)
    Class-body get_structure methods with one positional receiver and bare **kwargs,
    regardless of receiver spelling. Includes base/demo adapters, excludes module-level
    functions, and uses the existing per-file baseline for the remaining owners.

``lazy-cycle`` (BACK-2215)
    A function-level import that closes an import cycle among reveal's own files. The load-time
    graph has no cycles; every cycle closes through a deferred ``from ..cli.x import y`` inside a
    function, the habit of hiding an upward import instead of moving the function down a layer
    (one such import grew the largest group from 99 to 155 files in a day). Unlike the other rules
    it is read from reveal's own import graph (``service.analyze``, lazy edges included), not one
    file at a time: a site is the import line of each lazy edge inside a cycle group, counted per
    importing file. Fix it by importing the other way round or moving the function down a layer;
    a deliberate one takes ``# boundary-ok: lazy-cycle -- <why>`` on the import line.

Code under ``if __name__ == '__main__':`` is exempt from ``exit`` and ``print``.
Suppress one deliberate site with ``# boundary-ok: <rule> -- <why>`` on any line of the
call, or on a comment line directly above it.
Not detected: aliased callables (``w = os.walk``), ``Path.walk`` (3.12+, and reveal
supports 3.11), and recursion across modules.

Run:
    python scripts/check_boundaries.py                   # exits 1 on regression or stale baseline
    python scripts/check_boundaries.py -v                # list every site
    python scripts/check_boundaries.py --update-baseline # lower the baseline after a fix
"""

import ast
import json
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from reveal.rules.bugs.B006 import B006

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / 'scripts' / 'boundary_baseline.json'
TREE = 'reveal'

# A home is ('prefix', path-prefix), ('func', file, function) -- the site is anywhere inside
# that function --, ('basename', glob) or ('class', glob on an enclosing class name).
Home = Tuple[str, ...]
_ENTRY_POINTS: Tuple[Home, ...] = (('prefix', 'reveal/main.py'), ('prefix', 'reveal/__main__.py'))

RULES: Dict[str, Dict[str, Any]] = {
    'bare-get-structure-kwargs': {
        'task': 'BACK-2214 (pilot BACK-2344)',
        'fix': 'bind declared controls before analysis and use get_structure(self)',
        'home': (),
        'scope': (('prefix', 'reveal/adapters/'),),
    },
    'transport-second-route': {
        'task': 'BACK-2921',
        'fix': 'route MCP tools through _run_command(argv) rather than binding outside the CLI argv owner',
        'home': (),
        'scope': (('prefix', 'reveal/mcp_server.py'),),
    },
    'walker': {
        'task': 'BACK-1515 (removal: BACK-1223)',
        'fix': 'walk through reveal.utils.path_utils (_walk_code_files, walk_tree, walk_with_causes, list_dir)',
        'home': tuple(('func', 'reveal/utils/path_utils.py', f)
                      for f in ('_walk_code_files', 'walk_tree', 'walk_with_causes',
                                'list_dir')),
    },
    'tree-sitter-import': {
        'task': 'BACK-1046 (removal: BACK-1045)',
        'fix': 'go through reveal.core.treesitter_compat (ts_parse / the parser seam)',
        'home': (('prefix', 'reveal/core/treesitter'),),
    },
    'exit': {
        'task': 'BACK-1368 (removal: BACK-916)',
        'fix': 'raise an exception or return an error result; let the CLI choose the exit code',
        'home': (('prefix', 'reveal/cli/'), ('prefix', 'reveal/mcp_server.py')) + _ENTRY_POINTS,
    },
    'argv': {
        'task': 'BACK-1058',
        'fix': 'ask reveal.cli.invocation.current_invocation() (the command line, parsed once)',
        'home': (('func', 'reveal/main.py', 'main'),),
    },
    'subcommand-output': {
        'task': 'BACK-1544 (removal: BACK-1059)',
        'fix': 'print the result through reveal.cli.routing.subcommand.emit_subcommand_result',
        'home': (('func', 'reveal/cli/routing/subcommand.py', 'emit_subcommand_result'),
                 ('func', 'reveal/cli/routing/subcommand.py', 'subcommand_json')),
    },
    'display-path': {
        'task': 'BACK-1635',
        'fix': 'write the path with to_posix()/as_spelled() (reveal.utils.path_utils); '
               'str(Path) prints backslashes on Windows',
        'home': (),
        'scope': (('prefix', 'reveal/display/'), ('prefix', 'reveal/cli/routing/')),
    },
    'oserror-cause': {
        'skip': (('prefix', 'reveal/rules/validation/'),),
        'task': 'BACK-2249',
        'fix': 'record the failure with reveal.utils.path_utils.failure_of(error) (a PathFailure: the path '
               "apart, the cause without it), or give a {'cause': type(exc).__name__, ...} record the message "
               'reveal.utils.causes.failure_message(exc); str(OSError) embeds the absolute filename',
        'home': (('func', 'reveal/utils/path_utils.py', 'failure_of'),),
    },
    'silent-except': {
        'task': 'BACK-1614 (removal: BACK-1059)',
        'fix': 'log it (logger.debug), narrow the exception type, or return a result marker -- '
               'a swallowed failure reads as a clean empty result',
        'home': (),
    },
    'broad-except': {
        'task': 'BACK-1059',
        'fix': 'narrow to the expected errors and surface the failure as an outcome; at a real '
               'boundary state why: # boundary-ok: broad-except -- <why>',
        'home': (),
    },
    'splitlines': {
        'task': 'BACK-1722',
        'fix': 'split file content with reveal.utils.lines.split_lines (a line ends at \\n only); '
               'mark non-file text # boundary-ok: splitlines -- <why>',
        'home': (),
    },
    'lazy-cycle': {
        'task': 'BACK-2215',
        'fix': 'a function-level import closes an import cycle: import the other way round, or move the '
               'function down a layer (utils < core < analyzers < rules < rendering < adapters < cli)',
        'home': (),
        'graph': True,  # read from the import graph in scan(), not by the per-file AST scanner
    },
    'print': {
        'task': 'BACK-1368 (removal: BACK-916)',
        'fix': 'return data and print it from a renderer (reveal/rendering, reveal/display, '
               'an adapter *Renderer)',
        'home': (('prefix', 'reveal/cli/'), ('prefix', 'reveal/rendering/'),
                 ('prefix', 'reveal/display/'), ('basename', 'render*.py'),
                 ('class', '*Renderer')) + _ENTRY_POINTS,
    },
}

Sites = Dict[str, List[int]]  # rule -> sorted line numbers


def _is_home(rule: str, rel: str, funcs: List[str], classes: List[str]) -> bool:
    for kind, *spec in RULES[rule]['home']:
        if kind == 'prefix' and rel.startswith(spec[0]):
            return True
        if kind == 'func' and rel == spec[0] and spec[1] in funcs:
            return True
        if kind == 'basename' and fnmatch(rel.rsplit('/', 1)[-1], spec[0]):
            return True
        if kind == 'class' and any(fnmatch(c, spec[0]) for c in classes):
            return True
    return False


def _in_scope(rule: str, rel: str) -> bool:
    if any(kind == 'prefix' and rel.startswith(spec[0]) for kind, *spec in RULES[rule].get('skip', ())):
        return False
    scope = RULES[rule].get('scope')
    if scope is None:
        return True
    return any((kind == 'prefix' and rel.startswith(spec[0]))
               or (kind == 'basename' and fnmatch(rel.rsplit('/', 1)[-1], spec[0]))
               for kind, *spec in scope)


_PATH_NAMES = frozenset({'path', 'file_path', 'filepath', 'target_path'})
_LOGGER_NAMES = frozenset({'logger', 'logging', 'log', '_logger'})
_OSERROR_NAMES = frozenset({
    'OSError', 'IOError', 'EnvironmentError', 'PermissionError', 'FileNotFoundError', 'FileExistsError',
    'NotADirectoryError', 'IsADirectoryError', 'InterruptedError', 'BlockingIOError', 'TimeoutError',
})


def _type_name_operand(node: Optional[ast.AST]) -> Optional[str]:
    """``X`` of ``type(X).__name__`` (``X`` a plain name), else None."""
    if (isinstance(node, ast.Attribute) and node.attr == '__name__' and isinstance(node.value, ast.Call)
            and _dotted(node.value.func) == 'type' and len(node.value.args) == 1
            and isinstance(node.value.args[0], ast.Name)):
        return node.value.args[0].id
    return None


def _text_operands(node: Optional[ast.AST]) -> Set[str]:
    """Each ``X`` of ``str(X)``, ``repr(X)`` or an f-string holding ``{X}`` (``X`` a plain name)."""
    if (isinstance(node, ast.Call) and _dotted(node.func) in ('str', 'repr') and len(node.args) == 1
            and isinstance(node.args[0], ast.Name)):
        return {node.args[0].id}
    if isinstance(node, ast.JoinedStr):
        return {part.value.id for part in node.values
                if isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Name)}
    return set()


def _names_oserror(node: Optional[ast.AST], extra: Set[str] = frozenset()) -> bool:  # type: ignore[assignment]
    """Whether an ``except`` type, tuple constant or annotation names an OSError-family class."""
    if isinstance(node, ast.Name):
        return node.id in _OSERROR_NAMES or node.id in extra
    if isinstance(node, ast.Tuple):
        return any(_names_oserror(element, extra) for element in node.elts)
    if isinstance(node, ast.Starred):
        return _names_oserror(node.value, extra)
    return False


def _module_oserror_tuples(body: List[ast.stmt]) -> Set[str]:
    """Module-level names assigned a tuple (or name) containing an OSError-family class (BACK-2923)."""
    bindings: List[Tuple[str, ast.AST]] = []
    for stmt in body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            bindings.append((stmt.targets[0].id, stmt.value))
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            bindings.append((stmt.target.id, stmt.value))
    found: Set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, value in bindings:
            if name not in found and _names_oserror(value, found):
                found.add(name)
                changed = True
    return found


def _is_bare_path(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _PATH_NAMES
    return isinstance(node, ast.Attribute) and node.attr in _PATH_NAMES


def _dotted(node: ast.AST) -> str:
    """'os.walk' for os.walk, 'sys.stdout.write' for sys.stdout.write, '' otherwise."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return '.'.join(reversed(parts))
    return ''


def _has_double_star(arg: ast.AST) -> bool:
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return '**' in arg.value
    if isinstance(arg, ast.JoinedStr):
        return any(_has_double_star(v) for v in arg.values)
    return False


def _kw_true(call: ast.Call, name: str) -> bool:
    return any(k.arg == name and isinstance(k.value, ast.Constant) and k.value.value is True
               for k in call.keywords)


def _names_broad(node: Optional[ast.AST]) -> bool:
    """Whether an ``except`` type or an annotation names ``Exception`` or ``BaseException``."""
    named = node.elts if isinstance(node, ast.Tuple) else [node]
    return any(isinstance(t, ast.Name) and t.id in ('Exception', 'BaseException') for t in named)


def _is_broad(handler: ast.ExceptHandler) -> bool:
    return _names_broad(handler.type)


def _is_type_checking(test: ast.AST) -> bool:
    return _dotted(test) in ('TYPE_CHECKING', 'typing.TYPE_CHECKING')


def _is_main_guard(test: ast.AST) -> bool:
    return (isinstance(test, ast.Compare) and _dotted(test.left) == '__name__'
            and len(test.comparators) == 1 and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == '__main__')


class _Scanner(ast.NodeVisitor):
    def __init__(self, rel: str, lines: List[str]):
        self.rel = rel
        self.lines = lines
        self.sites: Dict[str, Set[int]] = {rule: set() for rule in RULES}
        self.func_stack: List[str] = []
        self.class_stack: List[str] = []
        self.type_checking = 0
        self.main_guard = 0
        self.from_os: Dict[str, str] = {}
        self.from_sys: Dict[str, str] = {}
        self.walk_listings: Set[int] = set()
        self.parent_map: Dict[ast.AST, ast.AST] = {}
        self.silent_rule = B006()
        self.oserror_names: List[str] = []
        self.oserror_tuples: Set[str] = set()
        self.broad_names: List[str] = []
        self.logging_calls = 0

    def visit_Module(self, node: ast.Module) -> None:
        self.oserror_tuples = _module_oserror_tuples(node.body)
        self.generic_visit(node)

    # -- bookkeeping --------------------------------------------------------
    def _add(self, rule: str, node: Any) -> None:
        if rule in ('exit', 'print') and self.main_guard:
            return
        if not _in_scope(rule, self.rel):
            return
        if _is_home(rule, self.rel, self.func_stack, self.class_stack):
            return
        first, last = node.lineno, getattr(node, 'end_lineno', None) or node.lineno
        span = self.lines[first - 1:last]
        above = self.lines[first - 2].strip() if first >= 2 else ''
        if above.startswith('#'):
            span.append(above)
        if any(f'boundary-ok: {rule}' in line for line in span):
            return
        self.sites[rule].add(node.lineno)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.class_stack.append(node.name)
        for method in node.body:
            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name == 'get_structure':
                args = method.args
                positional = [*args.posonlyargs, *args.args]
                if (len(positional) == 1 and args.kwarg is not None
                        and args.vararg is None and not args.kwonlyargs):
                    self._add('bare-get-structure-kwargs', method)
        self.generic_visit(node)
        self.class_stack.pop()

    def _visit_func(self, node) -> None:
        if (self.rel == 'reveal/mcp_server.py'
                and any(isinstance(d, ast.Call) and _dotted(d.func) == 'mcp_tool' for d in node.decorator_list)
                and not any(_calls_name(n, '_run_command') for n in ast.walk(node) if isinstance(n, ast.Call))):
            self._add('transport-second-route', node)
        self.func_stack.append(node.name)
        bound = [a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
                 if _names_oserror(a.annotation)]
        broad = [a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
                 if _names_broad(a.annotation)]
        self.oserror_names.extend(bound)
        self.broad_names.extend(broad)
        self.generic_visit(node)
        del self.oserror_names[len(self.oserror_names) - len(bound):]
        del self.broad_names[len(self.broad_names) - len(broad):]
        self.func_stack.pop()

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_If(self, node: ast.If) -> None:
        if _is_type_checking(node.test):
            self.type_checking += 1
            for child in node.body:
                self.visit(child)
            self.type_checking -= 1
            for child in node.orelse:
                self.visit(child)
            return
        if _is_main_guard(node.test):
            self.main_guard += 1
            self.generic_visit(node)
            self.main_guard -= 1
            return
        self.generic_visit(node)

    # -- rules --------------------------------------------------------------
    def visit_Import(self, node: ast.Import) -> None:
        if not self.type_checking and any(a.name.split('.')[0].startswith('tree_sitter')
                                          for a in node.names):
            self._add('tree-sitter-import', node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ''
        if module.split('.')[0].startswith('tree_sitter') and not node.level:
            if not self.type_checking:
                self._add('tree-sitter-import', node)
        elif module == 'os':
            for a in node.names:
                if a.name in ('walk', '_exit'):
                    self.from_os[a.asname or a.name] = f'os.{a.name}'
        elif module == 'sys':
            for a in node.names:
                if a.name == 'exit':
                    self.from_sys[a.asname or a.name] = 'sys.exit'
                elif a.name == 'argv':
                    self._add('argv', node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if _dotted(node) == 'sys.argv':
            self._add('argv', node)
        self.generic_visit(node)

    def visit_Try(self, node: ast.Try) -> None:
        probe = all(isinstance(s, (ast.Import, ast.ImportFrom)) for s in node.body)
        for handler in node.handlers:
            if not probe and (handler.type is None or
                              self.silent_rule.is_silent_handler(handler, self.lines, self.parent_map)):
                self._add('silent-except', handler)
            if not probe and _is_broad(handler) and 'BLE001 -' not in self.lines[handler.lineno - 1]:
                self._add('broad-except', handler)
        self.generic_visit(node)

    visit_TryStar = visit_Try

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        bound = bool(node.name) and _names_oserror(node.type, self.oserror_tuples)
        names = self.oserror_names if bound else self.broad_names if node.name and _is_broad(node) else None
        if names is not None:
            names.append(str(node.name))
        self.generic_visit(node)
        if names is not None:
            names.pop()

    def _names_bound_oserror(self, node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id in self.oserror_names

    def visit_FormattedValue(self, node: ast.FormattedValue) -> None:
        if _is_bare_path(node.value):
            self._add('display-path', node)
        if self._names_bound_oserror(node.value) and not self.logging_calls:
            self._add('oserror-cause', node)
        self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        # '...%s' % error and '...%s' % (path, error): the printf spelling of the same text (BACK-2920).
        if isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) and not self.logging_calls:
            operands = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
            if any(self._names_bound_oserror(operand) for operand in operands):
                self._add('oserror-cause', node)
        self.generic_visit(node)

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:
        # f'{type(e).__name__}: {e}' is the failure-record spelling in one string: the pair says ``e`` is an
        # exception whatever bound it, so ``except Exception as e`` no longer hides it (BACK-2948).
        if not self.logging_calls:
            values = [part.value for part in node.values if isinstance(part, ast.FormattedValue)]
            typed = {name for name in map(_type_name_operand, values) if name}
            for value in values:
                if isinstance(value, ast.Name) and value.id in typed and value.id not in self.oserror_names:
                    self._add('oserror-cause', value)
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        # {'cause': type(exc).__name__, 'message': str(exc)}: a failure record names its exception's class, so the
        # message is the exception's text whatever bound the name (a tuple list, an unannotated parameter), which
        # the except/annotation tracking cannot see (BACK-2925: eight records leaked the host path this way).
        # A name already known to be an OSError is flagged at the str()/f-string itself.
        if not self.logging_calls:
            typed = {name for name in map(_type_name_operand, node.values) if name}
            for value in node.values:
                self._check_record_field(value, typed)
        self.generic_visit(node)

    def _check_record_field(self, value: Optional[ast.AST], typed: Set[str] = frozenset()) -> None:  # type: ignore[assignment]
        """A record field (a dict value, ``record['reason'] = ...``, ``Record(reason=...)``) holding the text of a
        name in *typed*, or of one a broad handler bound: ``except Exception`` catches an OSError too (BACK-3165)."""
        names = _text_operands(value) & typed.union(self.broad_names)
        if names - set(self.oserror_names) and not self.logging_calls:
            self._add('oserror-cause', value)

    def visit_Assign(self, node: ast.Assign) -> None:
        if any(isinstance(target, ast.Subscript) for target in node.targets):
            self._check_record_field(node.value)
        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:
        exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
        if exc is not None and _dotted(exc) == 'SystemExit':
            self._add('exit', node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        if isinstance(node.func, ast.Name):
            name = self.from_os.get(name) or self.from_sys.get(name) or name
        attr = node.func.attr if isinstance(node.func, ast.Attribute) else ''

        if name == 'os.walk' or attr == 'rglob' or id(node) in self.walk_listings:
            self._add('walker', node)
        elif name in ('glob.glob', 'glob.iglob') and _kw_true(node, 'recursive'):
            self._add('walker', node)
        elif attr == 'glob' and node.args and _has_double_star(node.args[0]):
            self._add('walker', node)

        if name in ('sys.exit', 'os._exit', 'exit', 'quit'):
            self._add('exit', node)
        if name in ('print', 'sys.stdout.write', 'sys.stderr.write'):
            self._add('print', node)
        if attr == 'splitlines':
            self._add('splitlines', node)
        if name.rsplit('.', 1)[-1] == 'add_cli_contract_fields':
            self._add('subcommand-output', node)
        # str(error) / repr(error) / '...'.format(error) carry the same text as f'{error}' (BACK-2920: the f-string
        # alone was checked, and BACK-2777's leak was a str() call).
        if not self.logging_calls and (
                (name in ('str', 'repr') and node.args and self._names_bound_oserror(node.args[0]))
                or (attr == 'format' and any(self._names_bound_oserror(arg) for arg in node.args))):
            self._add('oserror-cause', node)
        logging_call = name.split('.', 1)[0] in _LOGGER_NAMES and '.' in name
        self.logging_calls += logging_call
        for keyword in node.keywords:
            self._check_record_field(keyword.value)
        self.generic_visit(node)
        self.logging_calls -= logging_call


def _calls_name(call: ast.Call, name: str) -> bool:
    """Does `call` invoke `name` directly or as self./cls. method?"""
    f = call.func
    if isinstance(f, ast.Name):
        return f.id == name
    return isinstance(f, ast.Attribute) and f.attr == name \
        and isinstance(f.value, ast.Name) and f.value.id in ('self', 'cls')


_LISTING = ('iterdir', 'scandir', 'listdir')
_WORKLIST_GROW = ('append', 'appendleft', 'extend', 'put')


def _is_listing(node: ast.AST) -> bool:
    """``p.iterdir()``, ``os.scandir(d)``, ``os.listdir(d)`` (or a bare imported name)."""
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    return (isinstance(f, ast.Attribute) and f.attr in _LISTING) or \
        (isinstance(f, ast.Name) and f.id in ('scandir', 'listdir'))


def _walk_listings(tree: ast.AST) -> Set[int]:
    """``id()`` of every one-level listing call that is really a recursive walk (BACK-1573).

    A listing call walks a tree when it sits in a function that recurses -- itself, or
    through other functions in the module (tree_view's renderer recursed through
    ``_process_dir_entry``) -- or in a helper such a function calls (``_get_sorted_entries``),
    or in a ``while`` loop that grows a worklist (D005's ``scandir`` stack).
    """
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    names = {f.name for f in funcs}
    calls: Dict[str, Set[str]] = {}
    for f in funcs:
        calls.setdefault(f.name, set()).update(
            name for n in ast.walk(f) if isinstance(n, ast.Call)
            for name in names if _calls_name(n, name))

    def recursive(name: str) -> bool:
        seen, todo = set(), list(calls.get(name, ()))
        while todo:
            callee = todo.pop()
            if callee == name:
                return True
            if callee not in seen:
                seen.add(callee)
                todo.extend(calls.get(callee, ()))
        return False

    walkers = {n for n in names if recursive(n)}
    walkers |= {callee for n in walkers for callee in calls.get(n, ())}
    found = {id(n) for f in funcs if f.name in walkers for n in ast.walk(f) if _is_listing(n)}
    for loop in ast.walk(tree):
        if isinstance(loop, ast.While):
            inner = [n for n in ast.walk(loop) if isinstance(n, ast.Call)]
            if any(isinstance(n.func, ast.Attribute) and n.func.attr in _WORKLIST_GROW
                   for n in inner):
                found.update(id(n) for n in inner if _is_listing(n))
    return found


def find_sites(source: str, rel: str) -> Sites:
    """Rule -> sorted line numbers of every out-of-home site in one file."""
    scanner = _Scanner(rel, source.splitlines())
    tree = ast.parse(source)
    scanner.walk_listings = _walk_listings(tree)
    scanner.parent_map = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    scanner.visit(tree)
    return {rule: sorted(lines) for rule, lines in scanner.sites.items()}


def scan() -> Dict[str, Dict[str, List[int]]]:
    """Rule -> {file: lines} across the package."""
    found: Dict[str, Dict[str, List[int]]] = {rule: {} for rule in RULES}
    for path in sorted((ROOT / TREE).rglob('*.py')):
        rel = path.relative_to(ROOT).as_posix()
        try:
            sites = find_sites(path.read_text(encoding='utf-8'), rel)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for rule, lines in sites.items():
            if lines:
                found[rule][rel] = lines
    found['lazy-cycle'] = lazy_cycle_sites(ROOT / TREE, ROOT)
    return found


def lazy_cycle_sites(package: Path, base: Path) -> Dict[str, List[int]]:
    """{importing file: import lines} for every function-level import that closes a cycle among
    *package*'s files, paths relative to *base* (BACK-2215).

    One site per lazy edge inside a cycle group, at the line of the statement that resolved to it.
    The graph is reveal's own (lazy edges included); a statement marked
    ``# boundary-ok: lazy-cycle -- <why>`` is skipped."""
    from reveal.analyzers.imports import service, resolution

    base = base.resolve()
    inside = package.resolve()
    root = resolution.choose_scan_root(package).root
    graph = service.analyze(service.path_scope(root, focus=None if root == package else package)).analysis.graph
    sites: Dict[str, List[int]] = {}
    for group in graph.find_cycle_groups():
        members = set(group)
        for importer in group:
            if not Path(importer).resolve().is_relative_to(inside):
                continue  # a test fixture's deliberate cycle (graph_invariants_back1096) is not reveal's
            for imported in graph._cycle_successors(importer):
                if imported not in members or not graph.is_lazy_edge(importer, imported):
                    continue
                stmts = [st for st in graph.files.get(importer, []) if st.scope == 'local'
                         and st.resolved_path and Path(st.resolved_path).resolve() == Path(imported).resolve()]
                if any('boundary-ok: lazy-cycle' in st.source_line for st in stmts):
                    continue
                rel = Path(importer).resolve().relative_to(base).as_posix()
                sites.setdefault(rel, []).append(min((st.line_number for st in stmts), default=0))
    return {rel: sorted(lines) for rel, lines in sorted(sites.items())}


def compare(baseline: Dict[str, Dict[str, int]], counts: Dict[str, Dict[str, int]]
            ) -> Tuple[List[Tuple[str, str, int, int]], List[Tuple[str, str, int, int]]]:
    """(regressions, stale) as (rule, file, baseline, now) tuples."""
    regressions, stale = [], []
    for rule in RULES:
        base, now = baseline.get(rule, {}), counts.get(rule, {})
        for f in sorted(set(base) | set(now)):
            b, n = base.get(f, 0), now.get(f, 0)
            if n > b:
                regressions.append((rule, f, b, n))
            elif n < b:
                stale.append((rule, f, b, n))
    return regressions, stale


def _counts(found: Dict[str, Dict[str, List[int]]]) -> Dict[str, Dict[str, int]]:
    return {rule: {f: len(v) for f, v in files.items()} for rule, files in found.items()}


def _totals(counts: Dict[str, Dict[str, int]]) -> str:
    return ', '.join(f'{rule} {sum(files.values())} in {len(files)} files'
                     for rule, files in counts.items())


def main(argv: List[str]) -> int:
    found = scan()
    counts = _counts(found)
    baseline = json.loads(BASELINE.read_text(encoding='utf-8')) if BASELINE.exists() else {}
    regressions, stale = compare(baseline, counts)

    if '-v' in argv:
        for rule, files in found.items():
            for f, lines in files.items():
                print(f'{rule:20} {f}: {lines}')

    if '--update-baseline' in argv:
        if regressions and baseline:
            print('refusing to raise the baseline; fix these or mark a deliberate site '
                  '# boundary-ok: <rule> -- <why>:')
            for rule, f, b, n in regressions:
                print(f'  {rule}: {f}: {b} -> {n}  lines {found[rule][f]}')
            return 1
        BASELINE.write_text(json.dumps(counts, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        print(f'baseline written: {_totals(counts)}')
        return 0

    if regressions:
        print('New code re-implements shared infrastructure outside its seam:')
        for rule, f, b, n in regressions:
            meta = RULES[rule]
            print(f"  [{rule}] {f}: {b} -> {n}  lines {found[rule][f]}\n"
                  f"      fix: {meta['fix']}  ({meta['task']})")
        print('A deliberate exception takes # boundary-ok: <rule> -- <why>. '
              'See scripts/check_boundaries.py.')
    if stale:
        print('Sites were removed but the baseline still allows them (it must only fall):')
        for rule, f, b, n in stale:
            print(f'  [{rule}] {f}: {b} -> {n}')
        print('Lock in the improvement: python scripts/check_boundaries.py --update-baseline')
    if regressions or stale:
        return 1
    print(f'boundary ratchet OK ({_totals(counts)})')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
