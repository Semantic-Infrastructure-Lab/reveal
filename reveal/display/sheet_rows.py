"""How the text views print a spreadsheet's sheets: the size beside the name (``Data (A1:B2) - 2 rows, 2 cols``). The
outline's rows hold them apart, as JSON gives them (BACK-3499)."""

from typing import Any, Dict


def _sheet_label(sheet: Dict[str, Any]) -> str:
    if sheet.get('error'):
        return f"{sheet['name']} - {sheet['error']}"
    if 'rows' not in sheet:
        return str(sheet['name'])
    dimension = f" ({sheet['dimension']})" if sheet.get('dimension') else ''
    formulas = f", {sheet['formulas']} formulas" if sheet.get('formulas') else ''
    return f"{sheet['name']}{dimension} - {sheet['rows']} rows, {sheet['cols']} cols{formulas}"


def with_sheet_labels(structure: Dict[str, Any]) -> Dict[str, Any]:
    """*structure* as text prints it: each sheet named with its size. One without sheets is returned as it is."""
    sheets = structure.get('sheets')
    if not isinstance(sheets, list):
        return structure
    return {**structure, 'sheets': [{**sheet, 'name': _sheet_label(sheet)} if isinstance(sheet, dict) and 'name' in sheet else sheet
                                    for sheet in sheets]}
