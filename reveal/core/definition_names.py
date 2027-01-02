"""How a queried name matches a definition's name -- one rule for every lookup.

C++ out-of-line definitions carry their qualified name (`FileAccess::get_bytes`,
`ns::Outer::f`); every other language stores the bare name (Lua `M.foo` is
`foo`, Ruby `def self.foo` is `foo`). A query names such a definition by its
full name or by any trailing `::` segments, so `get_bytes`,
`FileAccess::get_bytes` and `ns::FileAccess::get_bytes` all find it.

BACK-1400: element extraction, `calls://?callees=` and `trace://` each matched
the stored name exactly, so `reveal io.cpp get_bytes`, `?callees=get_bytes`
and `trace --from get_bytes` all answered "not found" while
`calls://?target=get_bytes` (which bare-names call sites) found every caller.
"""

from typing import Any, Mapping, Optional, Tuple


def name_matches(definition_name: Optional[str], wanted: str) -> bool:
    """`wanted` names this definition: exactly, or as its trailing `::` segments."""
    if not definition_name:
        return False
    return definition_name == wanted or definition_name.endswith('::' + wanted)


def member_matches(definition_name: Optional[str], owner: Optional[str], wanted: str) -> bool:
    """`wanted` names this definition by its own name (`name_matches`) or through its class, as `element_label` spells
    it: `Other.save`, `Outer.Inner.save` or its trailing `Inner.save`. `::` and `.` name the owner alike, since a C++
    method is `K::m` where it is written out of line and a member `m` of `K` where it is not (BACK-3236)."""
    if name_matches(definition_name, wanted):
        return True
    path = wanted.replace('::', '.')
    if not definition_name or '.' not in path:
        return False
    label = element_label({'name': definition_name, 'owner': owner}).replace('::', '.')
    return label == path or label.endswith('.' + path)


def lookup_keys(definition_name: str) -> Tuple[str, ...]:
    """Index keys for a definition in a name -> definitions map: its full name,
    plus its bare last segment when qualified, so a bare call or query finds it.
    (Middle segments, `Outer::f` for `ns::Outer::f`, match through
    name_matches but are not keyed.)"""
    if '::' not in definition_name:
        return (definition_name,)
    return (definition_name, definition_name.rsplit('::', 1)[1])


def bare_callee_name(callee: str) -> str:
    """Strip a qualified callee down to its final bare segment.

    Handles PHP `$this->validate` -> `validate`, dotted `obj.method` /
    `pkg.Func` -> `method`/`Func`, and C++ `ClassName::get_singleton` ->
    `get_singleton` (BACK-414: `::` was never handled, so the overwhelming
    majority of real-world C++ call sites — which use scope-qualified static
    calls like `Engine::get_singleton()` — were never indexed under the bare
    name callers/callees actually search for). Whichever separator occurs
    last in the string wins, so mixed forms resolve to the final segment.

    Also strips PHP's "new ClassName" constructor-call prefix (from
    `core/callees/php.py:object_creation`) and a leading backslash fully-qualified-namespace
    marker (PHP's "resolve from the global namespace, not the current one"
    syntax, e.g. sprintf() written as "\\sprintf", common after any
    namespaced file that references a global-namespace builtin). Neither is
    a real-vs-bare distinction any other language has, so both were passed
    through unbroken — the calls-recall-oracle PHP measurement (BACK-730,
    seventh language) found real corpus misses this caused: "new
    Walker_Nav_Menu_Checklist()" and "throw new WP_HTML_Unsupported_Exception"
    never matched a target lookup for the bare class name, and "\\sprintf"/
    "\\in_array"/"\\fopen" (PSR-7 vendor code, this corpus) never matched
    "sprintf"/"in_array"/"fopen".

    Also strips a trailing C# explicit generic-argument suffix
    (`List<Video>`, `Method<string>`, `Class<T>.Static<U>` -> `List`/
    `Method`/`Static`) -- the calls-recall-oracle C# measurement (BACK-730,
    eighth language) found `new List<T>()`/`new NullLogger<T>()`/
    `new GenericEventArgs<T>()` (Jellyfin's dominant generic-constructor
    idiom) and explicit generic-method invocations never matched a bare
    `?target=List`/`?target=Method` lookup, same bug *class* as BACK-733's
    Rust turbofish gap: the raw callee text keeps everything from the type/
    method name's own extraction, unlike Rust where the fix already lives
    in the extraction layer (`_callee_name_from_node`'s `generic_function`
    case) -- C#'s `object_creation_expression`/`invocation_expression`
    extraction has no such node-shape special case, so the suffix survives
    to this bare-name layer instead. Cut from the first `<` to end-of-string
    (mirrors the C# oracle's own `SimpleTypeName`-adjacent stripping) --
    safe because no separator this function handles (`.`, `->`, `::`) is
    ever legally followed by a bare `<` in a real callee.

    Also strips leading/trailing whitespace from the final bare segment --
    a fluent call chain split across lines for readability (e.g. Moq's
    `_mockUserManager.\n    Setup(...)`, a common C# test idiom) makes the
    raw callee text literally `"_mockUserManager.\n    Setup"`: separator
    splitting on the `.` correctly isolates the method name but leaves the
    newline+indentation between it and the separator attached to the bare
    segment (`"\n    Setup"` != `"Setup"`), so it never matched a bare
    `?target=Setup` lookup (calls-recall-oracle C# measurement, BACK-730,
    eighth language). Identifiers can never legally contain whitespace, so
    a plain `.strip()` on the final segment is always safe.

    Also handles Lua's single-colon method-call idiom (`db:init_connector`,
    `self:check_version_compat`) -- Lua's DOMINANT OOP method-call syntax
    (calls-recall-oracle Lua measurement, BACK-730, sixteenth language).
    `_extract_callee` leaves colon-calls receiver-qualified same as dotted
    calls (by design, see nav_calls.py), but this function never split on a
    bare single `:` -- only `->`/`.`/`::` -- so every colon-method call's
    bare callee stayed the full "receiver:method" string and never matched
    a bare `?target=method` lookup. Adding a plain `rfind(':')` to the same
    `max(...)` is safe for `::`-using languages too: for an actual `::`
    occurrence, `rfind(':')` can only land one character to the right of
    `rfind('::')` (the second colon of the same pair), and both branches
    below resolve to the identical split point (either the literal `::`
    branch consumes 2 chars from the `::` start, or the single-`:` branch
    consumes 1 char from one position later) -- so C++'s
    `Engine::get_singleton` and PHP/Java's `Class::method` are unaffected.
    """
    if callee.startswith('new '):
        callee = callee[4:]
    if callee.startswith('\\'):
        callee = callee[1:]
    idx = max(callee.rfind('->'), callee.rfind('.'), callee.rfind('::'), callee.rfind(':'))
    if idx == -1:
        bare = callee
    elif callee[idx:idx + 2] in ('->', '::'):
        bare = callee[idx + 2:]
    else:
        bare = callee[idx + 1:]
    gidx = bare.find('<')
    bare = bare[:gidx] if gidx != -1 else bare
    return bare.strip()


def element_label(element: Mapping[str, Any]) -> str:
    """The name a definition is addressed by: ``Owner.name`` for a member (``Outer.Inner.deep``, a Go receiver's
    ``Heap.Pop``, a Rust impl's ``Foo.bar``), else its own name (a C++ out-of-line ``ns::A::f`` already carries its
    qualification). It is the outline's member label and the address ``reveal FILE Owner.name`` reads (BACK-1652).

    Two classes in one file may each have a method ``m``; keyed by bare name the second
    silently replaced the first, and ``diff://a.py:b.py/K.m`` found nothing (BACK-2213).
    """
    name = str(element.get('name') or '')
    owner = element.get('owner')
    # A Dart named constructor's own name already says its class (`Data.fromJson`).
    return f'{owner}.{name}' if owner and name and not name.startswith(f'{owner}.') else name
