"""Query and filtering functions for JSON adapter."""

from typing import Any, List, Dict, Optional

from ...utils.query import ResultControl, unknown_sort_field_warning
from ...utils.query_control import sort_failed_warning, sort_nulls_last
from ...utils.query_eval import MISSING, matches_all_filters


def get_field_value(obj: Any, field: str, missing: Any = None) -> Any:
    """Get field value from JSON object, supporting nested paths.

    Args:
        obj: JSON object (dict)
        field: Field name, supports dot notation (e.g., 'user.name')
        missing: The answer when the object has no such field

    Returns:
        Field value or *missing* if not found
    """
    if not isinstance(obj, dict):
        return missing

    # Support nested field access with dot notation
    parts = field.split('.')
    current = obj

    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return missing

    return current


def filter_array(arr: List[Any], query_filters: list) -> List[Any]:
    """The elements of *arr* that match every filter; a field is read as ``get_field_value`` reads it."""
    def read(item: Any, field: str) -> Any:
        return get_field_value(item, field, missing=MISSING)
    return [item for item in arr if matches_all_filters(item, query_filters, read)]


def apply_result_control(
    arr: List[Any],
    result_control: ResultControl,
    get_field_value_func
) -> tuple[List[Any], Dict[str, Any]]:
    """Apply result control (sort, limit, offset) to array.

    Args:
        arr: Array to control
        result_control: Result control configuration
        get_field_value_func: Function to extract field values for sorting

    Returns:
        Tuple of (controlled array, metadata dict)
    """
    metadata: Dict[str, Any] = {}
    total_matches = len(arr)
    controlled = arr

    # Sort. A field no item has sorts nothing, and the array reads as sorted (BACK-1644).
    unknown = unknown_sort_field_warning(result_control.sort_field, arr, get_field_value_func)
    if unknown:
        metadata['warnings'] = [unknown]
    elif result_control.sort_field:
        try:
            field = result_control.sort_field
            # Null and missing values go last in either direction, in source order. They
            # were keyed (0, '') when descending and compared with (0, 30) (BACK-2276).
            controlled = sort_nulls_last(controlled, lambda item: get_field_value_func(item, field),
                                         result_control.sort_descending)
        except TypeError as e:
            # Values of types that don't compare (a number and a string): the array
            # stays in source order, and the result says it is not sorted (BACK-1614).
            metadata['warnings'] = [sort_failed_warning(result_control.sort_field, e)]

    # Offset
    if result_control.offset is not None and result_control.offset > 0:
        controlled = controlled[result_control.offset:]

    # Limit
    if result_control.limit is not None:
        controlled = controlled[:result_control.limit]

    # The counts of a cut; the adapter records the cut itself (note_truncation, BACK-1059)
    displayed = len(controlled)
    if displayed < total_matches:
        metadata['displayed_results'] = displayed
        metadata['total_matches'] = total_matches

    return controlled, metadata


def _step(node: Any, key: str | int) -> Any:
    """One level down *node* by *key* (a dict key, or a list index in range), or ``_ABSENT``."""
    if isinstance(node, dict):
        return node.get(str(key), _ABSENT)
    index = int(key) if str(key).lstrip('-').isdigit() else None
    if isinstance(node, list) and index is not None and -len(node) <= index < len(node):
        return node[index]
    return _ABSENT


_ABSENT = object()


def slash_spelling(data: Any, json_path: List[str | int]) -> Optional[List[str]]:
    """The path spelled with slashes where *json_path* has a missing key written with dots (``service.mode`` for
    ``service/mode``), or None when it names none: the walk is ``navigate_to_path``'s, and the dotted key must be missing
    at its level and every part of it present, one level under the other (BACK-3006). The path means what it did."""
    current = data
    for index, key in enumerate(json_path):
        below = _step(current, key)
        if below is not _ABSENT:
            current = below
            continue
        parts = str(key).split('.')
        node = current
        for part in parts:
            node = _step(node, part) if isinstance(current, dict) else _ABSENT
            if node is _ABSENT:
                return None
        return [str(item) for item in (*json_path[:index], *parts, *json_path[index + 1:])] if len(parts) > 1 else None
    return None


def navigate_to_path(data: Any, json_path: List[str | int], slice_spec: tuple | None) -> Any:
    """Navigate to the specified JSON path.

    Args:
        data: Root JSON data
        json_path: List of path components (keys and indices)
        slice_spec: Optional tuple of (start, end) for array slicing

    Returns:
        Value at the specified path

    Raises:
        KeyError: If key not found
        IndexError: If array index out of range
        TypeError: If cannot navigate into value type
    """
    current = data
    for key in json_path:
        if isinstance(current, dict):
            if str(key) not in current:
                raise KeyError(f"Key not found: {key}")
            current = current[str(key)]
        elif isinstance(current, list):
            if not isinstance(key, int):
                raise TypeError(f"Array index must be integer, got: {key}")
            if key >= len(current) or key < -len(current):
                raise IndexError(f"Array index out of range: {key}")
            current = current[key]
        else:
            raise TypeError(f"Cannot navigate into {type(current).__name__}")

    # Apply slice if specified
    if slice_spec and isinstance(current, list):
        start, end = slice_spec
        current = current[start:end]

    return current
