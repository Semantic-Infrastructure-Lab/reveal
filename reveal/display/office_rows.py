"""How the text views print the rows of an office document: the facts beside the name (``Data (A1:B2) - 2 rows, 2 cols``,
``a.png (PNG, 1.0 KB)``, ``[1] Title, 3 shapes``). The outline's rows hold them apart, as JSON gives them (BACK-3499, BACK-3543)."""

from typing import Any, Callable, Dict, Tuple

from ..utils import format_size


def _sheet_label(sheet: Dict[str, Any]) -> str:
    if sheet.get('error'):
        return f"{sheet['name']} - {sheet['error']}"
    if 'rows' not in sheet:
        return str(sheet['name'])
    dimension = f" ({sheet['dimension']})" if sheet.get('dimension') else ''
    formulas = f", {sheet['formulas']} formulas" if sheet.get('formulas') else ''
    return f"{sheet['name']}{dimension} - {sheet['rows']} rows, {sheet['cols']} cols{formulas}"


# category -> (the keys that make a row an office document's, its label)
_LABELS: Dict[str, Tuple[Tuple[str, ...], Callable[[Dict[str, Any]], str]]] = {
    'sheets': (('name',), _sheet_label),
    'overview': (('paragraphs', 'words'), lambda row: f"{row['paragraphs']} paragraphs, {row['words']} words"),
    'tables': (('name', 'rows', 'cols'), lambda row: f"{row['name']} ({row['rows']}×{row['cols']})"),
    'media': (('name', 'format', 'size'), lambda row: f"{row['name']} ({row['format']}, {format_size(row['size'])})"),
}


def _named(row: Dict[str, Any], label: str) -> Dict[str, Any]:
    """*row* under its label, without the bytes it already says: ``--outline`` prints a row's ``size`` as its lines."""
    return {**{key: value for key, value in row.items() if key != 'size'}, 'name': label}


def with_row_labels(structure: Dict[str, Any], shape_word: str = 'shapes') -> Dict[str, Any]:
    """*structure* as text prints it: each row of an office document named with its facts. Any other is returned as it is.
    *shape_word* is what the format calls a shape of a slide (``frames`` in an ``.odp``)."""
    def slide(row: Dict[str, Any]) -> str:
        return f"[{row['number']}] {row['name']}" + (f", {row['shapes']} {shape_word}" if row['shapes'] else '')

    labelled = {}
    for category, (keys, label) in {**_LABELS, 'slides': (('name', 'number', 'shapes'), slide)}.items():
        rows = structure.get(category)
        if isinstance(rows, list):
            labelled[category] = [_named(row, label(row)) if isinstance(row, dict) and all(key in row for key in keys) else row
                                  for row in rows]
    return {**structure, **labelled} if labelled else structure
