"""Filter matching logic for AST adapter."""

import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, cast, get_type_hints
from ...conventions import decorator_attributes, decorator_name
from ...registry import file_extension, get_analyzer_for_extension
from ...reveal_types import ASTElement
from ...utils.formatting import category_spellings
from ...utils.query_eval import NEGATIONS, compare_values, matches_wildcard, presence_matches
from .queries import (ALL_OP, BOOLEAN_FILTER_KEYS, NUMERIC_FILTER_KEYS, WHOLE_TERM, condition_pairs,
                      positive_condition)



def apply_filters(structures: List[Dict[str, Any]], query: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Apply query filters to collected structures.

    When a name= glob filter is used without an explicit type= filter, import
    declarations are excluded from results. Use type=import to find imports.

    Args:
        structures: List of file structures
        query: Query dict with filter conditions

    Returns:
        Filtered list of matching elements
    """
    # If name= glob is active but no type= filter, skip imports by default.
    # This avoids cluttering results with import declarations when the user
    # is searching for defs/calls (the common case).
    exclude_imports = 'type' not in query and any(
        key == 'name' and condition.get('op') == 'glob' for key, condition in condition_pairs(query)
    )

    results = []

    for structure in structures:
        for element in structure.get('elements', []):
            if exclude_imports and element.get('category') == 'imports':
                continue
            if matches_filters(element, query):
                results.append(element)

    return results


# Sort keys an outline element already carries; any other (complexity, calls, ...) needs the metrics.
OUTLINE_SORT_FIELDS = (None, '', 'name', 'line', 'file')


def outline_plan(query: Dict[str, Any], sort_field: Any) -> Tuple[bool, Any]:
    """``(eligible, needle)``: can *query* pick its files from an outline (BACK-1867)?

    An outline (``get_outline()``) locates every function, class and method by name but omits
    metrics, calls and imports, so a query is eligible only when nothing it asks for lives in
    what is omitted: filter keys limited to ``name`` and ``type``, no import in play, and no
    sort on a metric. Import elements are named by their text, so an untyped exact ``name==X``
    could still match one; *needle* is then X and a file whose text lacks it cannot. An address
    (``B.save``) needs no more: the outline has it for every definition, and an import has none. An
    untyped glob drops imports itself (``apply_filters``). Anything else is not eligible and
    takes the full path, so the answer never differs from it.
    """
    if sort_field not in OUTLINE_SORT_FIELDS or 'name' not in query or set(query) - {'name', 'type'}:
        return False, None
    if any(condition.get('op') == ALL_OP for condition in query.values()):
        return False, None  # a repeated name or type key takes the full path (BACK-2307)
    name = query['name']
    if 'type' in query:
        cond = normalize_type_condition(query['type'])
        return (cond['op'] == 'in' and 'imports' not in cond['value']), None
    if name.get('op') == 'glob':
        return True, None
    if name.get('op') == '==':
        return True, name['value']
    return False, None


def _calls_it_trait(path: str) -> bool:
    """Whether the language of the file at *path* has no interface but a trait, which its analyzer lists among ``interfaces``
    (Rust, Scala): the node that analyzer reads one from says so."""
    declared = getattr(get_analyzer_for_extension(file_extension(Path(path))), 'DECLARATION_CATEGORIES', {})
    return any(node.startswith('trait') for node in declared.get('interfaces', ()))


def kinds(element: ASTElement) -> List[str]:
    """What ``kind`` compares: the element's category, ``methods`` too for a member of a type, and ``traits`` too for an
    interface where the language's word for it is trait. PHP has both, and a trait there is no interface (BACK-3525).

    No analyzer emits a ``methods`` category (a method is a ``functions`` element whose
    ``owner`` is its class), so ``type=method`` matched nothing; ``type=function`` still
    matches methods (BACK-2213). An owned function marked ``method: False`` (a Rust ``mod``
    or namespace member, a function nested in a method) is not a method (BACK-2283).
    """
    category = str(element.get('category', ''))
    fields = cast(Dict[str, Any], element)
    if category == 'interfaces' and _calls_it_trait(fields.get('file', '')):
        return [category, 'traits']
    is_method = category == 'functions' and fields.get('owner') and fields.get('method') is not False
    return [category, 'methods'] if is_method else [category]


def _param_types(element: ASTElement) -> Optional[List[str]]:
    """The type of each annotated parameter, read from the ``: TYPE`` parts of a signature like
    ``(x: Dict[str, int]) -> bool``: as written, and without what stands in brackets (``Dict``). None when no parameter has one."""
    types = re.findall(r':\s*([A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])*)', element.get('signature', '').split(' -> ')[0])
    return [name for written in types for name in (written, written.split('[')[0])] or None


def _return_types(element: ASTElement) -> Optional[List[str]]:
    """The return type, read from the `` -> TYPE`` part of a signature: as written, and without what stands in brackets."""
    _, arrow, returned = element.get('signature', '').partition(' -> ')
    written = returned.strip().rstrip(':').strip()
    return [written, written.split('[')[0]] if arrow else None


# The filter keys that no element holds under their own name. One that reads a list meets a condition when any item does.
_FIELD_READERS: Dict[str, Callable[[ASTElement], Any]] = {
    'type': kinds,
    'lines': lambda element: element.get('line_count', 0),
    'decorator': lambda element: element.get('decorators') or None,
    'param_type': _param_types,
    'return_type': _return_types,
    'has_annotations': lambda element: _has_annotations(element.get('signature', '')),
    'callers': lambda element: len(element.get('called_by', [])),  # within the file
}


# The filter keys ast names itself: one of them on no scanned element (complexity, among classes) is no misspelling.
NAMED_FILTER_KEYS = _FIELD_READERS.keys() | NUMERIC_FILTER_KEYS | BOOLEAN_FILTER_KEYS
# Every key a row can hold when the filter and the sort read it, and every word ast adds: what both controls know.
KNOWN_FIELDS = get_type_hints(ASTElement).keys() | NAMED_FILTER_KEYS | {'kind'}


def sort_value(element: ASTElement, field: str) -> Any:
    """What ``--sort FIELD`` compares: the value ``--where FIELD`` reads, a list by its first item. None, which sorts last,
    for no value, an empty list and a field no row holds."""
    if field not in KNOWN_FIELDS:
        return None
    read = _FIELD_READERS.get('type' if field == 'kind' else field)
    value = read(element) if read else cast(Dict[str, Any], element).get(field)
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _dotted(name: Any) -> str:
    """*name* with ``::`` as a dot, the way an element address is read."""
    return str(name).replace('::', '.')


def _meets_as_address(element: ASTElement, condition: Dict[str, Any]) -> bool:
    """Whether a ``name`` condition that writes a dot (``B.save``, ``B.*``, the regex ``^B\\.``) names *element* by its address:
    ``Outer.B.save``, or the last parts of it, as ``reveal FILE B.save`` reads one. A term without a dot is the name alone, so
    ``name=B*`` does not list the members of ``B``. An import has no address."""
    op, value = condition['op'], condition['value']
    if op == '~=':
        terms = [value] if '\\.' in value else []
    elif op in ('==', 'in', 'glob'):
        op = 'in'
        terms = [term for term in map(_dotted, value if isinstance(value, list) else [value]) if '.' in term and '..' not in term]
    else:
        return False
    if not terms or element.get('category') == 'imports':
        return False
    parts = _dotted(element.get('qualified_name') or element.get('name', '')).split('.')
    addresses = ['.'.join(parts[start:]) for start in range(len(parts) - 1)]
    return any(compare_value(addresses, {'op': op, 'value': term}) for term in terms)


def _meets(element: ASTElement, key: str, condition: Dict[str, Any]) -> bool:
    """Whether *element* meets one condition of the filter that is no negation."""
    read = _FIELD_READERS.get(key)
    value = read(element) if read else cast(Dict[str, Any], element).get(key)  # arbitrary user-chosen key
    present = presence_matches(condition['op'], value)
    if present is not None:
        return present
    if key == 'type':
        condition = normalize_type_condition(condition)
    elif key == 'decorator' and value:
        return matches_decorator(value, condition)
    return compare_value(value, condition) or key == 'name' and _meets_as_address(element, condition)


def matches_filters(element: ASTElement, query: Dict[str, Any]) -> bool:
    """Whether *element* meets every filter condition; a repeated key has several, and each must hold. ``!=`` and ``!~``
    hold for exactly the elements that ``=`` and ``~=`` leave out, whatever the key reads (BACK-3225)."""
    for key, condition in condition_pairs(query):
        negated = condition['op'] in NEGATIONS
        if _meets(element, key, positive_condition(key, condition)) == negated:
            return False
    return True


def matches_decorator(decorators: List[str], condition: Dict[str, Any]) -> bool:
    """Check if any decorator matches the condition (BACK-1777 contract).

    Each captured decorator holds one or more attributes (``@foo(...)`` one,
    ``[HttpGet, Authorize]`` and ``#[Route("/a"), Deprecated]`` one per top-level comma,
    ``conventions.decorator_attributes``). A query term matches an attribute by name:

    - ``decorator=HttpGet`` matches ``[HttpGet]`` and ``[HttpGet("{id}")]``; the term may be
      spelled as in source (``[HttpGet]``, ``#[Route]``, ``@Override``).
    - A qualified term matches when its segments end the attribute's name (``::`` and ``\\``
      read as ``.``): ``Obsolete`` and ``System.Obsolete`` match ``[System.Obsolete]``,
      ``route`` matches ``@app.route``; never a prefix (``Http`` does not match ``HttpGet``).
    - A term with arguments (``lru_cache(maxsize=100)``) also needs equal arguments, ignoring
      whitespace.
    - A comma list (op ``in``) matches if any term does.
    - A glob (``*cache*``, ``Http*``) matches the decorator's source text, an attribute's text,
      or its qualified or bare name. Rust ``#[derive(Debug)]`` is one attribute named
      ``derive``: ``decorator=Debug`` does not match it, ``decorator=*Debug*`` does.
    - Any other operator reads the source text and each attribute's text and name (``~=`` is a regex search of them).

    Args:
        decorators: Decorator source strings (e.g., ['@property', '[HttpGet, Authorize]'])
        condition: Condition dict with 'op' and 'value'

    Returns:
        True if any decorator matches
    """
    op = condition['op']
    value = condition['value']
    if op not in ('==', 'in', 'glob'):
        return compare_value(_decorator_texts(decorators), condition)
    raw = ','.join(str(v) for v in value) if isinstance(value, list) else str(value)
    terms = decorator_attributes(raw)
    return any(_decorator_matches_terms(dec, terms, op, raw) for dec in decorators)


def _decorator_texts(decorators: List[str]) -> List[str]:
    """Every text an operator other than ``=`` reads: each decorator's source, attributes and names."""
    texts: List[str] = []
    for dec in decorators:
        texts.append(dec)
        for attribute in decorator_attributes(dec):
            texts.extend((attribute, decorator_name(attribute)))
    return texts


def _decorator_matches_terms(dec: str, terms: List[str], op: str, raw: str) -> bool:
    """True when one captured decorator matches any query term (a glob term or a name term)."""
    attributes = decorator_attributes(dec)
    for term in terms:
        if op == 'glob' or (op == 'in' and '*' in term):
            if _decorator_glob_matches(dec, attributes, term, raw):
                return True
        elif any(_decorator_term_matches(term, attribute) for attribute in attributes):
            return True
    return False


def _decorator_args(attribute: str) -> str:
    """An attribute's argument text from its first ``(``, whitespace removed ('' when it has none)."""
    _, paren, args = attribute.partition('(')
    return ''.join((paren + args).split())


def _decorator_term_matches(term: str, attribute: str) -> bool:
    """True when *term*'s name segments end *attribute*'s name, and its arguments (if any) are equal."""
    wanted = decorator_name(term).split('.')
    have = decorator_name(attribute).split('.')
    if not wanted[-1] or len(wanted) > len(have) or have[-len(wanted):] != wanted:
        return False
    return '(' not in term or _decorator_args(term) == _decorator_args(attribute)


def _decorator_glob_matches(dec: str, attributes: List[str], pattern: str, raw: str) -> bool:
    """Glob over the source text (as before BACK-1777, ``*cache*`` / ``@lru*``) or any attribute's text or names."""
    if matches_wildcard(dec, raw, True) or matches_wildcard(dec, f'@{raw}', True):
        return True
    for attribute in attributes:
        name = decorator_name(attribute)
        if any(matches_wildcard(text, pattern, True) for text in (attribute, name, name.rsplit('.', 1)[-1])):
            return True
    return False


# What a kind is called in a query -> the category elements hold. These are the kinds ast itself names, so one that the scan
# lacks is no misspelling; an analyzer may emit more (``enums``, ``sections``), known only by the elements that have them.
KIND_CATEGORIES = {
    'function': 'functions',
    'class': 'classes',
    'method': 'methods',
    'struct': 'structs',
    'import': 'imports',
    'interface': 'interfaces',
    'trait': 'traits',  # Rust's and Scala's are stored as interfaces, and are both (kinds)
    'module': 'modules',  # Rust mod (BACK-1636)
    'namespace': 'namespaces',  # PHP, C#, TypeScript
    'test': 'tests',
}


def _kind_categories(word: str) -> Tuple[str, ...]:
    """The categories a kind *word* names, in any case: the one the table gives it, or the word itself and its plural
    (``category_spellings``).

    An analyzer names its categories in the plural (``enums``, ``rpcs``) or has one name for them (``data``), so the
    two spellings reach every category without a list of them, and no category is the singular of another (BACK-3521)."""
    if word.lower() in KIND_CATEGORIES:
        return (KIND_CATEGORIES[word.lower()],)
    return category_spellings(word)


def normalize_type_condition(condition: Dict[str, Any]) -> Dict[str, Any]:
    """*condition* on ``kind`` with each word it is equal to as the categories the word names, a word beside a wildcard
    (``enu*|struct``) too; a wildcard and any other operator read the categories as they are."""
    op, value = condition['op'], condition['value']
    if op not in ('==', 'in', 'glob'):
        return condition
    return {'op': 'glob' if op == 'glob' else 'in',
            'value': [category for word in (value if isinstance(value, list) else [value])
                      for category in ((word,) if '*' in word else _kind_categories(word))]}


def kind_terms(query: Dict[str, Any]) -> Iterator[Tuple[bool, str, Dict[str, Any]]]:
    """``(negated, name, condition)`` for each value *query* compares ``kind`` with, one per alternative, its *name* in a
    message and as it is compared: ``kind!=class|functoin`` gives ``classes`` and ``functoin``, both negated. A presence
    term and ``null`` name no kind."""
    for key, condition in condition_pairs(query):
        positive = positive_condition(key, condition)
        op, value = positive['op'], positive['value']
        if key != 'type' or op in ('?', '!'):
            continue
        for part in value if isinstance(value, list) else [value]:
            if part.lower() == 'null':
                continue
            name = part.lower() if op == 'in' else part
            if op in ('==', 'in', 'glob'):
                name = KIND_CATEGORIES.get(name.lower(), name)
            yield condition['op'] in NEGATIONS, name, normalize_type_condition({'op': op, 'value': part})


def compare_value(value: Any, condition: Dict[str, Any]) -> bool:
    """Whether *value* meets *condition*, by the one operator table of ``--where`` (``compare_values``). ``in`` and
    ``glob`` may hold a list, the alternatives of ``kind=class|function`` and ``name=*run*|*process*``, which only ast
    has: one of them must match, or the whole term, which is a type as it is written in ``return_type=int|str``."""
    op, target = condition['op'], condition['value']
    if op in ('in', 'glob'):
        op = '='
    # names in code are case-sensitive
    return any(compare_values(value, op, wanted, case_sensitive=True)
               for wanted in (*(target if isinstance(target, list) else [target]),
                              *([condition[WHOLE_TERM]] if WHOLE_TERM in condition else [])))


def _has_annotations(signature: str) -> bool:
    """Return True if the signature contains any type annotation.

    Checks for return annotation (->) or param annotations (: inside parens).
    """
    if not signature:
        return False
    if '->' in signature:
        return True
    paren_open = signature.find('(')
    paren_close = signature.rfind(')')
    if paren_open == -1 or paren_close == -1:
        return False
    params = signature[paren_open + 1:paren_close]
    return ':' in params
