"""Value introspection and type analysis for JSON adapter."""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Union
from reveal.reveal_types import CONTRACT_VERSION

from ...utils.results import ResultBuilder
from ...utils.path_utils import to_posix
from ...utils.type_words import type_word


def type_summary(value: Any) -> str:
    """The type as a sentence for a reader: a container's word with its size or its items' types, else the word."""
    if isinstance(value, dict):
        return f'Object[{len(value)} keys]'
    if not isinstance(value, list):
        return type_word(value)
    if not value:
        return 'Array[empty]'
    # Infer element type from first few elements. One call a level: a comprehension is a second one before Python 3.12, and
    # a value may nest 900 deep (``parsing._WRITABLE_DEPTH``).
    types = set()
    for item in value[:5]:
        types.add(type_summary(item))
    if len(types) == 1:
        return f'Array[{types.pop()}]'
    return f'Array[mixed: {", ".join(sorted(types))}]'


def type_fields(value: Any) -> Dict[str, str]:
    """What every answer about one value says of its type."""
    return {'value_type': type_word(value), 'value_summary': type_summary(value)}


def infer_schema(value: Any, max_depth: int = 4, depth: int = 0) -> Any:
    """The shape of *value*: an object's keys with the schema of each, an array as a list of its items' schema, else the
    type's word. An array of one plain type is a word too (``array[integer]``), as an empty one is (``array[empty]``).

    An array is never an object here, so ``{"array": 3}`` and ``[1, "a"]`` differ (BACK-3561). The first 3 items of an
    array are read, and the first one's schema stands for items that differ; below *max_depth* the schema is ``...``.
    """
    if depth > max_depth:
        return '...'

    if isinstance(value, dict):
        return {k: infer_schema(v, max_depth, depth + 1) for k, v in value.items()}
    if not isinstance(value, list):
        return type_word(value)
    if not value:
        return 'array[empty]'
    first, *others = [infer_schema(item, max_depth, depth + 1) for item in value[:3]]
    if isinstance(first, str) and all(other == first for other in others):
        return f'array[{first}]'
    return [first]


def flatten_value(value: Any, base_path: str = 'json') -> List[str]:
    """Generate flattened (gron-style) output for grep-able searching.

    Args:
        value: JSON value to flatten
        base_path: Base path for flattened output

    Returns:
        List of flattened assignment strings
    """
    lines: List[str] = []
    _flatten_recursive(value, base_path, lines)
    return lines


def _key_to_path(path: str, k: str) -> str:
    """Format key as dot notation or bracket notation based on key format."""
    if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', k):
        return f'{path}.{k}'
    return f'{path}["{k}"]'


def _flatten_recursive(value: Any, path: str, lines: List[str]) -> None:
    """Recursively flatten JSON to assignment format.

    Args:
        value: Current value to flatten
        path: Current path string
        lines: List to append flattened lines to
    """
    if isinstance(value, dict):
        lines.append(f'{path} = {{}}')
        for k, v in value.items():
            _flatten_recursive(v, _key_to_path(path, k), lines)
    elif isinstance(value, list):
        lines.append(f'{path} = []')
        for i, v in enumerate(value):
            _flatten_recursive(v, f'{path}[{i}]', lines)
    elif isinstance(value, str):
        lines.append(f'{path} = {json.dumps(value)}')
    elif isinstance(value, bool):
        lines.append(f'{path} = {str(value).lower()}')
    elif value is None:
        lines.append(f'{path} = null')
    else:
        lines.append(f'{path} = {value}')


def get_schema_result(value: Any, file_path: Path, json_path: List[str | int], max_depth: int = 4) -> Dict[str, Any]:
    """Generate schema/type structure result for value.

    Args:
        value: JSON value to analyze
        file_path: Source file path
        json_path: JSON navigation path
        max_depth: Maximum recursion depth

    Returns:
        Schema result dict
    """
    schema = infer_schema(value, max_depth)
    return ResultBuilder.create(
        result_type='json_schema',
        source=to_posix(file_path),
        source_type='file',
        contract_version=CONTRACT_VERSION,
        data={
            'file': to_posix(file_path),
            'path': '/'.join(str(p) for p in json_path) if json_path else '(root)',
            'schema': schema,
        }
    )


def get_flatten_result(
    value: Any, file_path: Path, json_path: List[str | int],
    data_only: bool = False
) -> Dict[str, Any]:
    """Generate flattened (gron-style) output result.

    Args:
        value: JSON value to flatten
        file_path: Source file path
        json_path: JSON navigation path
        data_only: When True, renderer omits header and JSON output is lines array only

    Returns:
        Flatten result dict
    """
    lines = flatten_value(value, 'json')
    result = ResultBuilder.create(
        result_type='json_flatten',
        source=to_posix(file_path),
        source_type='file',
        contract_version=CONTRACT_VERSION,
        data={
            'file': to_posix(file_path),
            'path': '/'.join(str(p) for p in json_path) if json_path else '(root)',
            'lines': lines,
            'line_count': len(lines),
        }
    )
    if data_only:
        result['data_only'] = True
    return result


def get_type_info_result(value: Any, file_path: Path, json_path: List[str | int]) -> Dict[str, Any]:
    """Get type information result for value at path.

    Args:
        value: JSON value to analyze
        file_path: Source file path
        json_path: JSON navigation path

    Returns:
        Type info result dict
    """
    return ResultBuilder.create(
        result_type='json_type',
        source=to_posix(file_path),
        source_type='file',
        contract_version=CONTRACT_VERSION,
        data={
            'file': to_posix(file_path),
            'path': '/'.join(str(p) for p in json_path) if json_path else '(root)',
            **type_fields(value),
            'is_container': isinstance(value, (dict, list)),
            'length': len(value) if isinstance(value, (dict, list, str)) else None,
        }
    )


def get_keys_result(value: Union[dict, list], file_path: Path, json_path: List[str | int]) -> Dict[str, Any]:
    """The keys of an object or the indices of an array; the adapter refuses any other value before it asks.

    Args:
        value: JSON object or array to analyze
        file_path: Source file path
        json_path: JSON navigation path

    Returns:
        Keys result dict
    """
    names = {'keys': list(value.keys())} if isinstance(value, dict) else {'indices': list(range(len(value)))}
    return ResultBuilder.create(
        result_type='json_keys',
        source=to_posix(file_path),
        source_type='file',
        contract_version=CONTRACT_VERSION,
        data={
            'file': to_posix(file_path),
            'path': '/'.join(str(p) for p in json_path) if json_path else '(root)',
            **names,
            'count': len(value),
        }
    )


def get_length_result(value: Union[dict, list, str], file_path: Path, json_path: List[str | int]) -> Dict[str, Any]:
    """The length of an array, object or string; the adapter refuses any other value before it asks.

    Args:
        value: JSON value to analyze
        file_path: Source file path
        json_path: JSON navigation path

    Returns:
        Length result dict
    """
    return ResultBuilder.create(
        result_type='json_length',
        source=to_posix(file_path),
        source_type='file',
        contract_version=CONTRACT_VERSION,
        data={
            'file': to_posix(file_path),
            'path': '/'.join(str(p) for p in json_path) if json_path else '(root)',
            'length': len(value),
            **type_fields(value),
        }
    )
