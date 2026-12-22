"""What a structure diff leaves out of a file it does report on (BACK-3110).

A body edit under the function thresholds is not a modification, and code outside every element is
in no category. Beside other changes both went unsaid, and the answer read as the whole difference.
"""
from typing import Any, Dict, List, Optional, Set, Tuple

from ...diff.structure_diff import _keyed
from ...utils.lines import split_lines
from .resolution import directory_file_uri, is_directory_side, read_source_text


def _lines(uri: str, structure: Dict[str, Any], rel: Optional[str]) -> Optional[List[str]]:
    text = read_source_text(directory_file_uri(structure, rel) if rel else uri)
    return None if text is None else [line.rstrip() for line in split_lines(text)]


def _span(item: Dict[str, Any]) -> Tuple[int, int]:
    start = item.get('line') or item.get('line_start') or 0
    return start, item.get('line_end') or start


def _outside(structure: Dict[str, Any], rel: Optional[str], lines: List[str]) -> List[str]:
    """The file's non-blank lines that belong to no element."""
    covered: Set[int] = set()
    for items in structure.values():
        for item in items if isinstance(items, list) else ():
            if isinstance(item, dict) and item.get('file') == rel:
                start, end = _span(item)
                covered.update(range(start, end + 1))
    return [line for number, line in enumerate(lines, 1) if line and number not in covered]


def _changed_files(diff_result: Dict[str, Any], left: Dict[str, Any], right: Dict[str, Any]) -> Set[Optional[str]]:
    """The files both sides hold that the diff reports a change in; ``None`` is the one file of a single-file pair."""
    files = {entry.get('file') for entries in diff_result['details'].values()
             for entry in entries if isinstance(entry, dict)}
    if is_directory_side(left) and is_directory_side(right):
        return files & set(left.get('files', ())) & set(right.get('files', ()))
    return set() if is_directory_side(left) or is_directory_side(right) else files


def _edited_bodies(left: Dict[str, Any], right: Dict[str, Any], rel: Optional[str], a: List[str], b: List[str]) -> List[str]:
    """The labels of the file's functions whose text differs between the sides."""
    old, new = _keyed(left.get('functions') or []), _keyed(right.get('functions') or [])
    edited = []
    for key in sorted(old.keys() & new.keys(), key=str):
        (s, e), (t, f) = _span(old[key]), _span(new[key])
        if key[0] == rel and a[s - 1:e] != b[t - 1:f]:
            edited.append(key[1])
    return edited


def unreported_edits(diff_result: Dict[str, Any], sides: Tuple[Tuple[str, Dict[str, Any]], Tuple[str, Dict[str, Any]]],
                     ) -> Tuple[List[str], List[str]]:
    """``(functions with a body edit the diff does not list, files that also changed outside every element)``,
    among the files the diff reports a change in. Functions of a directory pair are ``file:name``."""
    (left_uri, left), (right_uri, right) = sides
    left_struct, right_struct = left.get('structure', left), right.get('structure', right)
    listed = {(entry.get('file'), entry.get('name')) for entry in diff_result['details'].get('functions', ())}
    functions: List[str] = []
    files: List[str] = []
    for rel in sorted(_changed_files(diff_result, left, right), key=str):
        a, b = _lines(left_uri, left, rel), _lines(right_uri, right, rel)
        if a is None or b is None or a == b:
            continue
        functions += [f'{rel}:{name}' if rel else name
                      for name in _edited_bodies(left_struct, right_struct, rel, a, b) if (rel, name) not in listed]
        if _outside(left_struct, rel, a) != _outside(right_struct, rel, b):
            files.append(rel or right_uri)
    return functions, files


def unreported_warning(functions: List[str], files: List[str]) -> Optional[Dict[str, Any]]:
    """The ``not_compared`` warning that names them, or None when the diff lists everything."""
    def shown(names: List[str]) -> str:
        return ', '.join(names[:5]) + (f' and {len(names) - 5} more' if len(names) > 5 else '')

    parts = []
    if functions:
        parts.append(f"{len(functions)} function(s) with a body edit below the change thresholds: {shown(functions)}")
    if files:
        parts.append(f"{len(files)} file(s) that also changed outside every element: {shown(files)}")
    if not parts:
        return None
    return {'type': 'not_compared', 'field': 'body', 'functions': functions, 'files': files,
            'message': f"Not listed above: {'; '.join(parts)}. Compare the text to see them"}
