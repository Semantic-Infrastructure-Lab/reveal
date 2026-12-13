"""TypedDict definitions for reveal's Output Contract.

These types document the shape of data flowing through the system:
- Contract envelope: RevealResult, RevealMeta, WarningEntry
- AST element shapes: StructureItem (analyzer output), ASTElement (adapter
  record built from it), VarFlowEvent

RevealResult is the return type of get_structure() and ResultBuilder.create().
The envelope fields (contract_version, type, source, source_type) are always
present. meta is optional — only emitted for v1.1 contracts with parse metadata.

Adapter-specific data fields are spread at the top level via result.update(data),
so RevealResult is a minimum contract, not an exhaustive schema.
"""

from typing import Any, Dict, List, NamedTuple, Optional, TypedDict


# Current Output Contract version emitted by adapters/analyzers that opt into
# v1.1 fields (meta/parse_mode/confidence/...). ResultBuilder.create()'s own
# `contract_version` default stays '1.0' (the baseline contract, still valid
# for callers that don't pass v1.1 metadata) — this constant is for the ~150
# call sites that were duplicating the '1.1' string literal (BACK-910).
CONTRACT_VERSION = '1.1'


class _FailureRecordRequired(TypedDict):
    path: Optional[str]
    cause: str


class FailureRecord(_FailureRecordRequired, total=False):
    """One subject of a capped warning (``failure_records``, BACK-2659): its path as the warning's
    ``files`` spells it, its cause class, and the full per-subject reason when one was recorded."""
    reason: str


class _DiagnosticFields(TypedDict, total=False):
    code: str
    message: str
    file: str
    fallback: str
    # A disclosure about a set of files ('parse_recovered', BACK-1598): its size
    # and the first few, relative to the target.
    count: int
    files: List[str]
    # Directory enumeration failures have an unknown missing file population.
    unit: str
    directories: List[str]
    causes: List[str]
    unknown_directory_events: int
    # Every subject a capped list counts, uncapped, with its cause and reason (BACK-2659).
    failures: List[FailureRecord]
    # What a walk hid by cause and how to show it ('scope_hidden', BACK-2065).
    hidden: Dict[str, int]
    suggestion: str
    # Fields/input names the diagnostic concerns: unmatched --fields selections
    # (BACK-1607), or ignored flags/query parameters (BACK-1998).
    fields: List[str]
    # The check rule whose scan produced the warning. Stats' rule-scan disclosures (BACK-2042) were
    # its only producer and ended with BACK-1884; compose(omit_warnings=) can still filter on it.
    rule: str


class WarningEntry(_DiagnosticFields):
    """A warning always names its kind; a catalog code is optional."""
    type: str


class ErrorEntry(_DiagnosticFields, total=False):
    """Error diagnostics retain their separate, optionally typed contract."""
    type: str


class RevealMeta(TypedDict, total=False):
    parse_mode: str
    confidence: float
    warnings: List[WarningEntry]
    errors: List[ErrorEntry]
    # What stats:// and hotspots count as issues: the counting rule, the rule set
    # (count, id, codes) and any plugin rule left out for declaring no scope (BACK-1884).
    issue_count: Dict[str, Any]
    # Plan rule-8 capability x language tier summary (gated / measured / structure-only, BACK-1900).
    capability_tier: Dict[str, Any]


class _RevealResultRequired(TypedDict):
    contract_version: str
    type: str
    source: str
    source_type: str


class RevealResult(_RevealResultRequired, total=False):
    """Output Contract envelope returned by all get_structure() implementations.

    The four required fields are always present. meta is present only for
    v1.1 results that include parse-quality metadata.

    Adapter-specific data fields (e.g. 'functions', 'imports', 'results') are
    spread into the dict by ResultBuilder.create() via result.update(data) —
    they are not captured here. Use a RevealResult subclass TypedDict for
    adapter-specific return shapes.
    """
    meta: RevealMeta
    error: str
    # Set by an analyzer whose parser recovered from malformed input (BACK-1084/
    # BACK-1404); `check` reads it as "results may be incomplete", not clean.
    _has_errors: bool


# ---------------------------------------------------------------------------
# AST element TypedDicts
# These document the shapes produced at module boundaries in the ast adapter.
# ---------------------------------------------------------------------------

class ASTElement(TypedDict, total=False):
    """Element dict produced by analysis.create_element_dict().

    All fields are present for functions/methods. category='imports' and
    category='classes' omit complexity, depth, calls, called_by.
    """
    file: str
    category: str
    name: str
    line: int
    line_count: int
    signature: str
    parameters: Optional[List[str]]  # native syntax bindings; None = unavailable, [] = known empty
    decorators: List[str]
    bases: List[str]
    # A member only (absent otherwise): the definition it belongs to, and the address that reads it
    owner: str
    qualified_name: str  # Owner.name, as the outline labels it (BACK-2719)
    method: bool
    # Optional flags propagated from the analyzer (absent unless true):
    is_abstract: bool
    is_test_callback: bool
    accessor: str
    trait_impl: bool
    # Functions/methods only:
    complexity: int
    depth: int
    calls: List[str]
    called_by: List[str]


class StructureItem(TypedDict, total=False):
    """One entry of an analyzer's get_structure() lists (functions, classes,
    imports, ...): the input create_element_dict() turns into an ASTElement.

    Line-range keys are `line` (start) and `line_end` (inclusive end); the
    extract_element() records use `line_start`/`line_end`. `end_line` is not
    a key of either record -- it only names local variables and the parsed
    `:N-M` element syntax (BACK-1292).
    """
    name: str
    line: int
    line_start: int
    line_end: int
    line_count: int
    code_line_count: int
    signature: str
    parameters: Optional[List[str]]  # native binding names; None = unqualified shape
    decorators: List[str]
    bases: List[str]
    is_abstract: bool
    is_test_callback: bool
    accessor: str
    trait_impl: bool
    complexity: int
    depth: int
    calls: List[str]
    called_by: List[str]
    content: str  # imports carry their text here instead of `name`
    visibility: str  # Zig `pub`
    members: List[str]  # Zig struct/enum/union member names
    type: str  # PowerShell class entries
    owner: str  # dotted name of the enclosing definition, from the tree (BACK-1632)
    owner_body_line: int  # 1-based line of an unnamed class body (enum constant, anonymous class, Kotlin object) (BACK-2495)
    method: bool  # False on an owned function that is not a method: namespace member, nested function (BACK-2283)


class VarFlowEvent(TypedDict, total=False):
    """Single event in a varflow trace produced by VarFlowWalker.

    kind is one of: ENTRY, READ, WRITE, RETURN, CALL, ASSIGN.
    node is the tree-sitter Node — stripped by the renderer before output.
    text is only present on synthetic events (e.g. dict.update() expansions).
    """
    kind: str
    line: int
    node: Any
    text: str


class PathFailure(NamedTuple):
    """One filesystem failure as ``(path, cause)``: the shape every traversal and read loss is recorded in
    and ``traversal_failed_warning`` consumes (BACK-2249). ``path`` is the failing path as a ``/`` string
    (``None`` when the error names none); ``cause`` never contains it, so the consumer's relative spelling
    of ``path`` is the only spelling of it in the output."""
    path: Optional[str]
    cause: str
