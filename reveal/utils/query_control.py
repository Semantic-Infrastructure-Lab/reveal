"""Result control: sorting, pagination, budget limits — ResultControl dataclass."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Tuple

from .query_eval import read_number
from .query_parser import ParamSpec, ParamValueError, QueryParams, peek_query_items, query_key_recorder

@dataclass(frozen=True)
class BudgetAccounting:
    """A count for one stage, never conflating scan, matching, pages or text."""
    scope: Literal['scan', 'match', 'page', 'text']
    total: int
    returned: int
    exact: bool = True

    def __post_init__(self) -> None:
        if not 0 <= self.returned <= self.total:
            raise ValueError('Budget counts require 0 <= returned <= total')

    @property
    def remaining(self) -> int:
        return self.total - self.returned


@dataclass(frozen=True)
class ScanBudget:
    """A source-scan ceiling, distinct from page/text presentation limits.

    None is unlimited; zero admits no candidates. Consumers retain ownership of
    their defaults and overrides while sharing validation and count semantics.
    """
    limit: Optional[int]

    def __post_init__(self) -> None:
        if self.limit is not None and self.limit < 0:
            raise ValueError('Scan limit must be nonnegative')

    def accounting(self, returned: int, capped: bool = False) -> BudgetAccounting:
        """A stopped walk knows at least one additional candidate, not the full total."""
        return BudgetAccounting('scan', returned + int(capped), returned, exact=not capped)


# The query key behind each field, for the flag ledger (BACK-1537).
_FIELD_KEYS = {'sort_field': 'sort', 'sort_descending': 'sort', 'limit': 'limit', 'offset': 'offset',
               'uncapped': 'limit'}


@dataclass
class ResultControl:
    """Control parameters for result formatting.

    Attributes:
        sort_field: Field to sort by (None = no sorting)
        sort_descending: Sort in descending order
        limit: Maximum number of results (None = no limit)
        offset: Number of results to skip (default: 0)
        uncapped: the request asked for every row (limit=0 on a cap whose zero is uncapped, the Caps row), so a
            noun's default cap does not apply either; ``limit`` is then None

    One from ``parse_result_control`` counts its query key as used when a field is read, not
    when it is parsed: git:// parses ?limit= for every view and the file view never reads it.
    """
    sort_field: Optional[str] = None
    sort_descending: bool = False
    limit: Optional[int] = None
    offset: int = 0
    uncapped: bool = False

    def any_set(self) -> bool:
        """Whether any control was asked for, without counting it as read (BACK-1542).

        A check before applying is not an application: json:// validated ``?limit=`` on an
        object, which it never limits, and the ledger took that for a use.
        """
        fields = object.__getattribute__(self, '__dict__')
        return (fields.get('sort_field', type(self).sort_field) is not None
                or fields.get('limit', type(self).limit) is not None
                or fields.get('uncapped', type(self).uncapped)
                or (fields.get('offset', type(self).offset) or 0) > 0)

    def page_start(self) -> int:
        """The ``?offset=`` the adapter's page starts at, without counting it as read.

        The router asks it to continue a page it cut further (``meta.budget.next_cursor``,
        BACK-2276); asking is not applying, as with ``any_set``.
        """
        fields = object.__getattribute__(self, '__dict__')
        return fields.get('offset', type(self).offset) or 0

    def __getattribute__(self, name: str) -> Any:
        key = _FIELD_KEYS.get(name)
        if key is not None:
            reads = object.__getattribute__(self, '__dict__').get('_reads')
            if reads is not None:
                reads.add(key)
        return object.__getattribute__(self, name)


def declared_result_control(params: QueryParams) -> ResultControl:
    """Build from validated bindings; track application instead of normalization."""
    values = dict(peek_query_items(params))
    sort = values.get('sort')
    descending = bool(sort and sort.startswith('-'))
    field = sort[1:] if isinstance(sort, str) and sort.startswith('-') else sort
    limit = values.get('limit')
    declaration = params.declaration('limit') if isinstance(params, QueryParams) else None
    uncapped = declaration is not None and limit is not None and declaration.row_cap(limit) is None
    control = ResultControl(sort_field=field,
                            sort_descending=descending,
                            limit=None if uncapped else limit, offset=values.get('offset', 0), uncapped=uncapped)
    vars(control)['_reads'] = params._reads
    return control


def _apply_sort_param(control: ResultControl, sort_field: str) -> None:
    """Apply a sort=field or sort=-field value to the control object."""
    if sort_field.startswith('-'):
        control.sort_descending = True
        control.sort_field = sort_field[1:]
    else:
        control.sort_descending = False
        control.sort_field = sort_field


def _apply_control_param(control: ResultControl, part: str) -> bool:
    """Apply one query control parameter to control object. Returns True if consumed."""
    if part.startswith('sort='):
        _apply_sort_param(control, part[5:])
    elif part.startswith(('limit=', 'offset=')):
        key, raw = part.split('=', 1)
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f'{key} must be a non-negative integer: {raw!r}') from exc
        if value < 0:
            raise ValueError(f'{key} must be a non-negative integer: {raw!r}')
        setattr(control, key, value)
    else:
        return False
    return True


def parse_result_control(query: str) -> Tuple[str, ResultControl]:
    """Parse result control parameters from query string.

    Extracts sort=field, sort=-field, limit=N, offset=M parameters.

    Returns:
        Tuple of (cleaned_query, ResultControl)
    """
    if not query:
        return '', ResultControl()

    control = ResultControl()
    remaining_parts = []

    applied = []
    for part in query.split('&'):
        part = part.strip()
        if not part:
            continue
        if _apply_control_param(control, part):
            applied.append(part)
        else:
            remaining_parts.append(part)

    vars(control)['_reads'] = query_key_recorder(*applied)  # set last: parsing is not reading
    return '&'.join(remaining_parts), control


def current_sort_field(text: str, where: ParamSpec) -> str:
    """*text*, the value of ``--sort``, refused under the retired words *where* refuses in a term (its ``field_words``):
    left alone such a word names no key of a row, and the rows come back unsorted (BACK-3498)."""
    word = text.removeprefix('-')
    current = dict(where.field_words).get(word)
    if current:
        raise ParamValueError(f"sort field '{word}' was removed; use --sort={text.replace(word, current)}")
    return text


def _scalar_keys(items: List[Any]) -> set[str]:
    """The keys the first 200 *items* hold a number or text under: what a sort can order them by."""
    return {k for item in items[:200] if isinstance(item, dict) for k, v in item.items()
            if isinstance(v, (int, float, str)) and not k.startswith('_')}


def unknown_sort_field_warning(field: Optional[str], items: List[Any],
                               get: Optional[Callable[[Any, str], Any]] = None,
                               sortable: Optional[Iterable[str]] = None) -> Optional[Dict[str, Any]]:
    """The warning for a ``?sort=`` field that no item carries, or None.

    Sorting by a missing field leaves every key equal, so the list comes back in its
    original order and reads as sorted (ast:// BACK-1423; stats://, git://, markdown://
    and json:// until BACK-1644). Every adapter that sorts asks this one question.

    ``get(item, field)`` reads a field the way the adapter's sort does (dotted paths,
    aliases); by default a field is a key of the item. ``sortable`` names the fields to
    suggest; by default, the scalar keys of the items. One of those, or a key that is null in
    every item, is a field of the results and only has no value in these.
    """
    if not field or not items:
        return None
    if get is None:
        if any(isinstance(item, dict) and field in item for item in items):
            return None
    elif any(get(item, field) is not None for item in items):
        return None
    sortable = _scalar_keys(items) if sortable is None else set(sortable)
    if field in sortable or any(isinstance(item, dict) and field in item for item in items):
        message = f"no result has a value for '{field}', so results are unsorted"
    else:
        message = (f"sort field '{field}' is not a field of any result, so results are "
                   f"unsorted. Sortable: {', '.join(sorted(sortable))}")
    return {'type': 'unknown_sort_field', 'field': field, 'message': message}


def sort_nulls_last(items: List[Any], value: Callable[[Any], Any], descending: bool = False) -> List[Any]:
    """``items`` ordered by ``value(item)``; an item whose value is None (null or missing) goes
    last in either direction, and such items keep their source order.

    The one ``?sort=`` null rule (json:// and ast:// BACK-2276, markdown:// and metrics://
    BACK-2298). Values that do not compare with each other raise TypeError: ``sort_rows`` orders them by kind.
    """
    keyed = [(value(item), item) for item in items]
    valued = [pair for pair in keyed if pair[0] is not None]
    valued.sort(key=lambda pair: pair[0], reverse=descending)
    return [item for _, item in valued] + [item for key, item in keyed if key is None]


def sort_failed_warning(field: str, error: TypeError) -> Dict[str, Any]:
    """The ``sort_failed`` warning for a ``?sort=`` whose values have no order (the
    TypeError ``sort_nulls_last`` raises): the list keeps its source order and must not read
    as sorted (json:// BACK-1614, metrics:// BACK-2308). It is one of the
    RESULT_CONTROL_WARNINGS, which the output seam prints once after the render."""
    return {'type': 'sort_failed', 'message': f"Not sorted by '{field}': {error}"}


_NO_ORDER = 'values that have no order'


def _kind_and_key(value: Any, beside_numbers: bool) -> Tuple[str, Any]:
    """The kind *value* sorts with, and what it is compared by. Text that is a number is one beside numbers, as ``--where p>9``
    reads it, and a date is its ISO text, so a quoted date and an unquoted one share an order."""
    if isinstance(value, (str, date)):
        number = read_number(value) if beside_numbers else None
        return ('text', str(value)) if number is None else ('numbers', number)
    return ('numbers', value) if isinstance(value, (int, float)) else (_NO_ORDER, None)


def sort_rows(items: List[Any], value: Callable[[Any], Any], field: str,
              descending: bool = False) -> Tuple[List[Any], Optional[Dict[str, Any]]]:
    """``items`` in the one order of ``--sort FIELD``, and a warning when that is not one order: ``sort_mixed`` for rows
    sorted kind by kind, ``sort_failed`` for rows left in source order (BACK-3517).

    Values of one kind compare as they are. Where they do not compare, numbers come first and text after them, each in
    the direction asked for, then the values that have no order (a mapping), then nulls, in either direction; the
    warning names the kinds (BACK-3445). When nothing has an order the list keeps its source order.
    """
    try:
        return sort_nulls_last(items, value, descending), None
    except TypeError as failure:
        error = failure
    keyed = [(value(item), item) for item in items]
    beside_numbers = any(isinstance(found, (int, float)) for found, _ in keyed)
    groups: Dict[str, List[Tuple[Any, Any]]] = {'numbers': [], 'text': [], _NO_ORDER: []}
    for found, item in keyed:
        if found is not None:
            kind, key = _kind_and_key(found, beside_numbers)
            groups[kind].append((key, item))
    kinds = [kind for kind, pairs in groups.items() if pairs]
    if kinds == [_NO_ORDER]:
        return list(items), sort_failed_warning(field, error)
    for kind in ('numbers', 'text'):
        groups[kind].sort(key=lambda pair: pair[0], reverse=descending)
    rows = [item for pairs in groups.values() for _, item in pairs] + [item for found, item in keyed if found is None]
    return rows, mixed_sort_warning(field, kinds) if len(kinds) > 1 else None


def mixed_sort_warning(field: str, kinds: List[str]) -> Dict[str, Any]:
    """The ``sort_mixed`` warning for a field that holds several *kinds* of value: sorted, but one kind after another."""
    return {'type': 'sort_mixed', 'message': f"'{field}' holds {' and '.join(kinds)}, which do not compare: "
                                             f"sorted as {', then '.join(kinds)}"}


def _apply_sorting(items: List[Dict[str, Any]], field: str, descending: bool) -> List[Dict[str, Any]]:
    """Sort items by ``field`` with ``sort_rows``, for the nouns whose sort fields each hold one kind of value."""
    return sort_rows(items, lambda item: item.get(field), field, descending)[0]


def _apply_offset_and_limit(items: List[Dict[str, Any]], offset: int, limit: Optional[int]) -> List[Dict[str, Any]]:
    """Apply offset and limit to items list."""
    if offset > 0:
        items = items[offset:]
    if limit is not None:
        items = items[:limit]
    return items


def apply_result_control(items: List[Dict[str, Any]], control: ResultControl) -> List[Dict[str, Any]]:
    """Apply result control to a list of items."""
    result = items[:]

    if control.sort_field:
        result = _apply_sorting(result, control.sort_field, control.sort_descending)

    result = _apply_offset_and_limit(result, control.offset, control.limit)

    return result


def apply_budget_limits(
    items: List[Dict[str, Any]],
    max_items: Optional[int] = None,
    truncate_strings: Optional[int] = None,
    offset: int = 0
) -> Dict[str, Any]:
    """Apply budget constraints to results and track truncation.

    ``offset`` is where ``items`` starts in the whole answer (the request's ``?offset=``):
    the cut's ``next_cursor`` continues from there, not from 0 (BACK-2276).

    Returns:
        Dictionary with 'items' and 'meta' keys containing truncation metadata
    """
    truncated = False
    truncation_reason = None
    total_available = len(items)
    result_items = items.copy()

    if max_items is not None and len(result_items) > max_items:
        result_items = result_items[:max_items]
        truncated = True
        truncation_reason = 'max_items_exceeded'

    if truncate_strings is not None:
        result_items = _truncate_string_values(result_items, truncate_strings)

    accounting = BudgetAccounting('page', total_available, len(result_items))
    meta = {
        'truncated': truncated,
        'reason': truncation_reason,
        'total_available': accounting.total,
        'returned': accounting.returned
    }

    if truncated:
        meta['next_cursor'] = f'offset={offset + len(result_items)}'

    return {
        'items': result_items,
        'meta': meta
    }


def _truncate_string_values(items: List[Dict[str, Any]], max_length: int) -> List[Dict[str, Any]]:
    """Truncate long string values in items."""
    result = []
    for item in items:
        truncated_item: Dict[str, Any] = {}
        for key, value in item.items():
            if isinstance(value, str) and len(value) > max_length:
                truncated_item[key] = value[:max_length] + '...'
            elif isinstance(value, dict):
                truncated_item[key] = _truncate_dict_strings(value, max_length)
            elif isinstance(value, list):
                truncated_item[key] = [
                    _truncate_dict_strings(v, max_length) if isinstance(v, dict)
                    else v[:max_length] + '...' if isinstance(v, str) and len(v) > max_length
                    else v
                    for v in value
                ]
            else:
                truncated_item[key] = value
        result.append(truncated_item)
    return result


def _truncate_dict_strings(d: Dict[str, Any], max_length: int) -> Dict[str, Any]:
    """Recursively truncate strings in a dictionary."""
    result: Dict[str, Any] = {}
    for key, value in d.items():
        if isinstance(value, str) and len(value) > max_length:
            result[key] = value[:max_length] + '...'
        elif isinstance(value, dict):
            result[key] = _truncate_dict_strings(value, max_length)
        elif isinstance(value, list):
            result[key] = [
                _truncate_dict_strings(v, max_length) if isinstance(v, dict)
                else v[:max_length] + '...' if isinstance(v, str) and len(v) > max_length
                else v
                for v in value
            ]
        else:
            result[key] = value
    return result


def omitted_line(total: int, shown: int, indent: str = '  ') -> str:
    """The "... and N more" footer for a text list cut at *shown* of *total*; '' when
    nothing was cut. JSON carries every item, so the footer says where to find them
    (BACK-1550)."""
    remaining = total - shown
    if remaining <= 0:
        return ''
    return f"{indent}... and {remaining} more (--format json lists all)"
