"""OpenXML analyzers for Microsoft Office formats.

Supports:
- .docx (Word documents)
- .xlsx (Excel spreadsheets)
- .pptx (PowerPoint presentations)

All are ZIP archives containing XML files following the ECMA-376 standard.
"""

import posixpath
import re
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional, Tuple
from ...registry import register
from ...utils.path_utils import to_posix
from ...utils.results import (AnalysisCompleteness, ExecutionFacts, ResultBuilder,
                              merge_execution_facts)
from .base import ZipXMLAnalyzer, heading_name
from reveal.reveal_types import CONTRACT_VERSION, WarningEntry


# Common OpenXML namespaces
OPENXML_NS = {
    'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'cp': 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties',
    'dc': 'http://purl.org/dc/elements/1.1/',
    'dcterms': 'http://purl.org/dc/terms/',
    'xl': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
}


@register('.docx', name='Word Document', icon='📄', category='doc')
class DocxAnalyzer(ZipXMLAnalyzer):
    """Analyzer for Microsoft Word documents (.docx)."""

    READS_BY_NAME = ('sections',)
    CONTENT_PATH = 'word/document.xml'
    NAMESPACES = OPENXML_NS
    SLICE_FIELDS = ('sections', 'tables')  # not the one-row overview

    # Mapping of Word style IDs to heading levels
    HEADING_STYLES = {
        'Heading1': 1, 'Heading2': 2, 'Heading3': 3,
        'Heading4': 4, 'Heading5': 5, 'Heading6': 6,
        'Title': 0,
    }

    def _parse_metadata(self) -> None:
        """Parse Word document metadata from core.xml (adds 'subject' field)."""
        super()._parse_metadata()
        core = self._read_xml('docProps/core.xml')
        if core is None:
            return
        subject = self._get_xml_text(core, 'subject', 'dc', self.NAMESPACES)
        if subject:
            self.metadata['subject'] = subject

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract document structure: headings, paragraphs, tables."""
        if self.parse_error:
            return self._error_result('docx_structure', self.parse_error)

        if self.content_tree is None:
            return self._error_result('docx_structure', 'No content found')

        ns = self.NAMESPACES
        w = ns['w']

        # Find body
        body = self.content_tree.find(f'.//{{{w}}}body')
        if body is None:
            return self._error_result('docx_structure', 'No document body found')

        sections, tables, para_count, word_count = self._collect_body_stats(body)

        # Build result
        data: Dict[str, Any] = {}

        if sections:
            data['sections'] = sections

        if tables:
            data['tables'] = tables

        data['overview'] = [{'name': 'overview', 'paragraphs': para_count, 'words': word_count, 'line': 1}]

        # Add embedded media
        media = self._media_rows()
        if media:
            data['media'] = media

        return ResultBuilder.create(
            result_type='docx_structure',
            source=self.path,
            data=data,
            contract_version=CONTRACT_VERSION,
            confidence=1.0,
        )

    def _collect_body_stats(self, body):
        """Extract sections, tables, paragraph count, and word count from document body."""
        sections: List[Dict[str, Any]] = []
        tables: List[Dict[str, Any]] = []
        para_count = 0
        word_count = 0
        for idx, elem in enumerate(body):
            tag = elem.tag.split('}')[-1]
            if tag == 'p':
                para_count += 1
                style = self._get_paragraph_style(elem)
                text = self._get_paragraph_text(elem)
                word_count += len(text.split())
                if style in self.HEADING_STYLES:
                    level = self.HEADING_STYLES[style]
                    sections.append({
                        'name': heading_name(text, f'[{style}]'),
                        'level': level,
                        'style': style,
                        'line': idx + 1,
                    })
            elif tag == 'tbl':
                rows, cols = self._get_table_dimensions(elem)
                tables.append({
                    'name': 'Table',
                    'rows': rows,
                    'cols': cols,
                    'line': idx + 1,
                })
        return sections, tables, para_count, word_count

    def _get_paragraph_style(self, para: ET.Element) -> Optional[str]:
        """Get paragraph style name."""
        w = self.NAMESPACES['w']
        pPr = para.find(f'{{{w}}}pPr')
        if pPr is not None:
            pStyle = pPr.find(f'{{{w}}}pStyle')
            if pStyle is not None:
                return pStyle.get(f'{{{w}}}val')
        return None

    def _get_paragraph_text(self, para: ET.Element) -> str:
        """Extract text from paragraph element."""
        w = self.NAMESPACES['w']
        texts = []
        for t in para.iter(f'{{{w}}}t'):
            if t.text:
                texts.append(t.text)
        return ''.join(texts)

    def _get_table_dimensions(self, table: ET.Element) -> tuple:
        """Get table row and column counts."""
        w = self.NAMESPACES['w']
        rows = list(table.iter(f'{{{w}}}tr'))
        if rows:
            first_row = rows[0]
            cols = list(first_row.iter(f'{{{w}}}tc'))
            return len(rows), len(cols)
        return 0, 0

    def _process_docx_paragraph(self, style, text, target_name, in_section,
                                 section_level, start_idx, end_idx, idx, section_text):
        """Process a single paragraph element during section extraction.

        Returns (in_section, section_level, start_idx, end_idx, stop).
        stop=True means the for loop should break.
        """
        if in_section:
            if style in self.HEADING_STYLES and self.HEADING_STYLES[style] <= section_level:
                return in_section, section_level, start_idx, end_idx, True
            section_text.append(text)
            end_idx = idx + 1
        elif style in self.HEADING_STYLES and (target_name.lower() in text.lower() or target_name == heading_name(text, f'[{style}]')):
            in_section = True
            section_level = self.HEADING_STYLES[style]
            start_idx = idx + 1
            end_idx = idx + 1
            section_text.append(f"# {text}")
        return in_section, section_level, start_idx, end_idx, False

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a section by heading name."""
        if self.content_tree is None:
            return None

        ns = self.NAMESPACES
        w = ns['w']
        body = self.content_tree.find(f'.//{{{w}}}body')
        if body is None:
            return None

        # Find the section with matching name
        in_section = False
        section_text: List[str] = []
        section_level = 0
        start_idx = 0
        end_idx = 0

        for idx, elem in enumerate(body):
            tag = elem.tag.split('}')[-1]
            if tag != 'p':
                continue
            style = self._get_paragraph_style(elem)
            text = self._get_paragraph_text(elem)
            in_section, section_level, start_idx, end_idx, stop = self._process_docx_paragraph(
                style, text, name, in_section, section_level, start_idx, end_idx, idx, section_text
            )
            if stop:
                break

        if section_text:
            return {
                'name': name,
                'line_start': start_idx,
                'line_end': end_idx,
                'source': '\n\n'.join(section_text),
            }
        return None


def sheet_size(sheet: Dict[str, Any]) -> Dict[str, Any]:
    """The size of a sheet as an answer gives it, from ``XlsxAnalyzer._analyze_sheet``'s facts: the outline's row and
    ``reveal xlsx``'s. A sheet that was not read has no size, and says why."""
    if sheet.get('too_large'):
        return {'error': f"too large to parse ({sheet['size_mb']} MB)"}
    if sheet.get('parse_failed'):
        return {'error': 'could not parse (corrupt or malformed XML)'}
    return {'dimension': sheet.get('dimension') or '', 'rows': sheet['rows'], 'cols': sheet['cols'],
            'formulas': sheet.get('formulas') or 0}


@register('.xlsx', name='Excel Spreadsheet', icon='📊', category='doc')
class XlsxAnalyzer(ZipXMLAnalyzer):
    """Analyzer for Microsoft Excel spreadsheets (.xlsx)."""

    READS_BY_NAME = ('sheets',)
    CONTENT_PATH = 'xl/workbook.xml'
    REQUIRED_STRUCTURE_WARNINGS = frozenset({'sheet_parse_failed', 'sheet_too_large'})
    NAMESPACES = OPENXML_NS
    PREVIEW_ROWS = 20  # rows a sheet element (reveal file.xlsx Sheet) shows

    def structure_execution_facts(self, structure: Any) -> ExecutionFacts:
        facts = super().structure_execution_facts(structure)
        warnings = structure.get('meta', {}).get('warnings', []) if isinstance(structure, dict) else []
        if any(warning.get('type') in self.REQUIRED_STRUCTURE_WARNINGS for warning in warnings):
            return merge_execution_facts(facts, ExecutionFacts(AnalysisCompleteness.INCOMPLETE))
        return facts

    def __init__(self, path: str):
        super().__init__(path)
        self.shared_strings: List[str] = []
        # (sheet, why) for the sheets the last search_all_sheets could not read (BACK-1853).
        self.unsearched_sheets: List[Tuple[str, str]] = []
        self._load_shared_strings()

    def _load_shared_strings(self) -> None:
        """Load shared strings table."""
        ss_tree = self._read_xml('xl/sharedStrings.xml')
        if ss_tree is None:
            return

        xl = self.NAMESPACES['xl']
        for si in ss_tree.iter(f'{{{xl}}}si'):
            text_parts = []
            for t in si.iter(f'{{{xl}}}t'):
                if t.text:
                    text_parts.append(t.text)
            self.shared_strings.append(''.join(text_parts))

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract spreadsheet structure: sheets, dimensions, formulas."""
        if self.parse_error:
            return self._error_result('xlsx_structure', self.parse_error)

        if self.content_tree is None:
            return self._error_result('xlsx_structure', 'No workbook found')

        xl = self.NAMESPACES['xl']

        # Get sheet names from workbook
        sheets_elem = self.content_tree.find(f'{{{xl}}}sheets')
        if sheets_elem is None:
            return self._error_result('xlsx_structure', 'No sheets found')

        sheets: List[Dict[str, Any]] = []
        self.sheet_facts = sheets  # each sheet's name and size, for ``reveal xlsx``

        for idx, sheet in enumerate(sheets_elem.findall(f'{{{xl}}}sheet')):
            sheet_name = sheet.get('name', f'Sheet{idx + 1}')
            sheet_id = idx + 1

            # Try to get sheet details
            sheet_path = f'xl/worksheets/sheet{sheet_id}.xml'
            sheet_info = self._analyze_sheet(sheet_path, sheet_name)
            sheet_info['line'] = idx + 1
            sheets.append(sheet_info)

        data: Dict[str, Any] = {}

        warnings: List[Dict[str, str]] = []
        if sheets:
            for s in sheets:
                if s.get('too_large'):
                    warnings.append({
                        'type': 'sheet_too_large',
                        'message': f"Sheet '{s['name']}' exceeds the XML part limit and could not be parsed.",
                    })
                elif s.get('parse_failed'):
                    warnings.append({
                        'type': 'sheet_parse_failed',
                        'message': (
                            f"Sheet '{s['name']}' has corrupt or malformed internal XML "
                            f"and could not be parsed -- its 0 rows/cols is not confirmed "
                            f"empty, it's unreadable."
                        ),
                    })
            data['sheets'] = [{'name': s['name'], 'line': s['line'], **sheet_size(s)} for s in sheets]

        return ResultBuilder.create(
            result_type='xlsx_structure',
            source=self.path,
            data=data,
            contract_version=CONTRACT_VERSION,
            confidence=0.0 if warnings else 1.0,
            warnings=warnings or None,
        )

    @staticmethod
    def _col_letter_to_index(col: str) -> int:
        """Convert column letter(s) to 1-based index (A=1, Z=26, AA=27)."""
        result = 0
        for ch in col.upper():
            result = result * 26 + (ord(ch) - ord('A') + 1)
        return result

    @staticmethod
    def _cols_from_dim_ref(dim_ref: str) -> int:
        """Parse dimension ref like 'A1:P11' and return column count."""
        if ':' not in dim_ref:
            return 0
        end_col = re.match(r'([A-Za-z]+)', dim_ref.split(':')[1])
        if end_col:
            return XlsxAnalyzer._col_letter_to_index(end_col.group(1))
        return 0

    def _analyze_sheet(self, sheet_path: str, sheet_name: str) -> Dict[str, Any]:
        """Analyze a single worksheet."""
        # Check size before parsing — large sheets silently fail _read_xml
        if self.archive and sheet_path in self.parts:
            from .base import MAX_XML_PART_SIZE
            info = self.archive.getinfo(sheet_path)
            if info.file_size > MAX_XML_PART_SIZE:
                size_mb = info.file_size / (1024 * 1024)
                return {
                    'name': sheet_name,
                    'rows': 0,
                    'cols': 0,
                    'too_large': True,
                    'size_mb': round(size_mb, 1),
                }

        sheet_tree = self._read_xml(sheet_path)
        if sheet_tree is None:
            # BACK-1166: a valid zip with a corrupt/malformed internal XML
            # part (as opposed to a genuinely empty sheet) used to produce
            # the exact same {rows: 0, cols: 0} shape -- indistinguishable
            # from real emptiness. _read_xml already logs the parse
            # exception; disclose it here too, matching the too_large flag
            # this same function already uses for the size-cap case.
            return {'name': sheet_name, 'rows': 0, 'cols': 0, 'parse_failed': True}

        xl = self.NAMESPACES['xl']

        # Get dimension
        dimension = sheet_tree.find(f'{{{xl}}}dimension')
        dim_ref = dimension.get('ref', '') if dimension is not None else ''

        # Count rows and formulas
        rows = list(sheet_tree.iter(f'{{{xl}}}row'))
        formula_count = len(list(sheet_tree.iter(f'{{{xl}}}f')))

        # Derive column count from dimension ref (handles sparse rows / dynamic arrays)
        # Fall back to counting cells in first row only when no dimension ref
        col_count = self._cols_from_dim_ref(dim_ref)
        if col_count == 0 and rows:
            col_count = len(list(rows[0].iter(f'{{{xl}}}c')))

        return {
            'name': sheet_name,
            'dimension': dim_ref,
            'rows': len(rows),
            'cols': col_count,
            'formulas': formula_count,
        }

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a sheet by name: a text preview of its first rows."""
        sheet_ref = self._find_sheet(name)
        if sheet_ref is None:
            return None
        idx, sheet_name, sheet_path = sheet_ref
        sheet_info = self._analyze_sheet(sheet_path, sheet_name)

        # Get preview of data and format as text
        preview = self._get_sheet_preview(sheet_path, max_rows=self.PREVIEW_ROWS)
        lines = []
        for row in preview:
            lines.append(' | '.join(str(cell) for cell in row))

        dim = sheet_info.get('dimension', '')
        header = f"Sheet: {sheet_name}"
        if dim:
            header += f" ({dim})"
        unread = self._unread_reason(sheet_info)
        if unread:
            # Rows: 0, Cols: 0 is what an empty sheet says; an unreadable one is not empty (BACK-1853).
            header += f"\nNot read: {unread} -- its rows and columns are unknown, not zero"
        else:
            header += f"\nRows: {sheet_info.get('rows', 0)}, Cols: {sheet_info.get('cols', 0)}"
        if sheet_info.get('formulas'):
            header += f", Formulas: {sheet_info['formulas']}"

        source = header + "\n\n" + '\n'.join(lines)
        # BACK-1608: the preview showed 20 rows of a 119-row sheet and said nothing.
        hidden = sheet_info.get('rows', 0) - self.PREVIEW_ROWS
        if hidden > 0:
            source += (f"\n\n... {hidden} more rows not shown -- "
                       f"reveal xlsx '{to_posix(self.path)}' --sheet '{sheet_name}' --format csv for every row")

        return {
            'name': sheet_name,
            'line_start': idx + 1,
            'line_end': idx + 1 + len(lines),
            'source': source,
        }

    @staticmethod
    def _unread_reason(sheet_info: Dict[str, Any]) -> str:
        """Why ``_analyze_sheet`` could not read a sheet, or '' when it did."""
        if sheet_info.get('parse_failed'):
            return 'corrupt or malformed XML'
        if sheet_info.get('too_large'):
            return f"the sheet part is too large to parse ({sheet_info.get('size_mb')} MB)"
        return ''

    def _sheets(self) -> List[tuple]:
        """``(index, name, part path)`` for each sheet, in workbook order."""
        if self.content_tree is None:
            return []
        xl = self.NAMESPACES['xl']
        sheets_elem = self.content_tree.find(f'{{{xl}}}sheets')
        if sheets_elem is None:
            return []
        return [(idx, sheet.get('name', ''), f'xl/worksheets/sheet{idx + 1}.xml')
                for idx, sheet in enumerate(sheets_elem.findall(f'{{{xl}}}sheet'))]

    def sheet_names(self) -> List[str]:
        """The sheet names, in workbook order (xlsx:// ``?sheet=0`` is the first)."""
        return [name for _, name, _ in self._sheets()]

    def _find_sheet(self, name: str) -> Optional[tuple]:
        """``(index, name, part path)`` of the sheet called *name*, else None.

        An exact (case-insensitive) name wins over a partial one, so ``Sales`` opens
        ``Sales`` even when ``Sales Archive`` comes first in the workbook.
        """
        sheets = self._sheets()
        wanted = name.lower()
        exact = [s for s in sheets if s[1].lower() == wanted]
        partial = [s for s in sheets if wanted in s[1].lower()]
        found = exact or partial
        return found[0] if found else None

    def sheet_rows(self, name: str, formulas: bool = False) -> Optional[Dict[str, Any]]:
        """The sheet called *name*: its ``_analyze_sheet`` facts plus every row, or None.

        The xlsx:// sheet view and its CSV export read this (BACK-1608). They used to parse
        extract_element's text preview back into cells, which cut every sheet to its first
        20 rows and stripped a leading number off each row as if it were a line number.
        *formulas*: a formula cell holds its formula (``=A1+B1``), not its cached value.
        """
        sheet_ref = self._find_sheet(name)
        if sheet_ref is None:
            return None
        _, sheet_name, sheet_path = sheet_ref
        sheet = self._analyze_sheet(sheet_path, sheet_name)
        sheet['rows_data'] = self._sheet_grid(sheet_path, formulas)
        return sheet

    def _sheet_grid(self, sheet_path: str, formulas: bool = False) -> List[List[str]]:
        """Every row of the sheet, row N at index N-1.

        Excel writes no element for an empty row, so a blank separator row leaves a gap;
        it becomes ``[]`` here, so a CSV export keeps the sheet's row numbers and
        ``?range=A10:C20`` means Excel's rows 10-20 (BACK-1608).
        """
        sheet_tree = self._read_xml(sheet_path)
        if sheet_tree is None:
            return []
        xl = self.NAMESPACES['xl']
        grid: List[List[str]] = []
        for row in sheet_tree.iter(f'{{{xl}}}row'):
            number = row.get('r', '')
            if number.isdigit():
                grid.extend([] for _ in range(int(number) - 1 - len(grid)))
            grid.append(self._row_cells(row, formulas))
        return grid

    def _get_sheet_preview(self, sheet_path: str, max_rows: int = 10) -> List[List[str]]:
        """The sheet's first *max_rows* non-empty rows."""
        sheet_tree = self._read_xml(sheet_path)
        if sheet_tree is None:
            return []

        xl = self.NAMESPACES['xl']
        preview = []

        for row in list(sheet_tree.iter(f'{{{xl}}}row'))[:max_rows]:
            row_data = self._row_cells(row)
            if row_data:
                preview.append(row_data)

        return preview

    def _row_cells(self, row: ET.Element, formulas: bool = False) -> List[str]:
        """A row's values, each in its own column.

        Excel stores only non-empty cells, each with its reference (``C1``); a cell
        skipped in the file leaves ``''`` in its column, so ``A1, C1`` is three cells,
        not two shifted left (BACK-1608). *formulas*: see ``_cell_formula``.
        """
        xl = self.NAMESPACES['xl']
        cells: List[str] = []
        for cell in row.iter(f'{{{xl}}}c'):
            col = re.match(r'[A-Za-z]+', cell.get('r', ''))
            if col:
                cells.extend([''] * (self._col_letter_to_index(col.group(0)) - 1 - len(cells)))
            formula = self._cell_formula(cell) if formulas else None
            cells.append(formula if formula is not None else self._get_cell_value(cell))
        return cells

    def _cell_formula(self, cell: ET.Element) -> Optional[str]:
        """The cell's formula as ``=...``, or None for a plain value.

        A cell that reuses a shared formula stores only the group's id; its formula is
        the group's first cell's with shifted references, which this does not compute,
        so it reads ``=<shared formula N>`` rather than passing for a value.
        """
        f = cell.find(f'{{{self.NAMESPACES["xl"]}}}f')
        if f is None:
            return None
        if f.text:
            return '=' + f.text
        return f"=<shared formula {f.get('si', '?')}>"

    def _get_cell_value(self, cell: ET.Element) -> str:
        """Get cell value, handling shared strings, inline strings, and numbers."""
        xl = self.NAMESPACES['xl']
        cell_type = cell.get('t', '')

        # Inline string (t="inlineStr") — used by openpyxl and some other generators.
        # Value lives in <is><t> rather than <v>.
        if cell_type == 'inlineStr':
            is_elem = cell.find(f'{{{xl}}}is')
            if is_elem is not None:
                t_elem = is_elem.find(f'{{{xl}}}t')
                if t_elem is not None and t_elem.text:
                    return t_elem.text
            return ''

        value_elem = cell.find(f'{{{xl}}}v')
        if value_elem is None or value_elem.text is None:
            return ''

        if cell_type == 's':  # Shared string index
            try:
                idx = int(value_elem.text)
                if 0 <= idx < len(self.shared_strings):
                    return self.shared_strings[idx]
            except ValueError:
                pass
        return value_elem.text

    def search_all_sheets(self, pattern: str) -> List[Dict[str, Any]]:
        """Search for a pattern across all sheets, returning matching rows.

        Reads all rows in every sheet (no preview cap). Case-insensitive.

        Args:
            pattern: Substring to search for (case-insensitive)

        Returns:
            List of dicts: {sheet_name, row_num, cells: List[str]}
            in sheet-then-row order.
        """
        results: List[Dict[str, Any]] = []
        self.unsearched_sheets = []
        if self.content_tree is None:
            return results

        xl = self.NAMESPACES['xl']
        sheets_elem = self.content_tree.find(f'{{{xl}}}sheets')
        if sheets_elem is None:
            return results

        pattern_lower = pattern.lower()

        for idx, sheet_elem in enumerate(sheets_elem.findall(f'{{{xl}}}sheet')):
            sheet_name = sheet_elem.get('name', f'Sheet{idx + 1}')
            sheet_path = f'xl/worksheets/sheet{idx + 1}.xml'
            sheet_tree = self._read_xml(sheet_path)
            if sheet_tree is None:
                # Not searched is not "no match" (BACK-1853); a missing part is not a sheet.
                unread = self._unread_reason(self._analyze_sheet(sheet_path, sheet_name))
                if unread or sheet_path in self.parts:
                    self.unsearched_sheets.append((sheet_name, unread or 'unreadable'))
                continue

            for row_elem in sheet_tree.iter(f'{{{xl}}}row'):
                row_num = int(row_elem.get('r', 0))
                cells = self._row_cells(row_elem)
                if any(pattern_lower in cell.lower() for cell in cells):
                    results.append({
                        'sheet_name': sheet_name,
                        'row_num': row_num,
                        'cells': cells,
                    })

        return results


@register('.pptx', name='PowerPoint Presentation', icon='📽️', category='doc')
class PptxAnalyzer(ZipXMLAnalyzer):
    """Analyzer for Microsoft PowerPoint presentations (.pptx)."""

    READS_BY_NAME = ('slides',)
    CONTENT_PATH = 'ppt/presentation.xml'
    NAMESPACES = OPENXML_NS

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract presentation structure: slides with titles."""
        if self.parse_error:
            return self._error_result('pptx_structure', self.parse_error)

        slide_paths, in_order = self._slide_paths()
        warnings: List[WarningEntry] = []
        if slide_paths and not in_order:
            warnings.append({
                'type': 'slide_order_unresolved', 'code': 'slide_order_unresolved',
                'message': "The deck's slide order could not be read, so its slides are listed in part-name order: "
                           "a number may not be the slide's place, and a slide may be one the deck does not show."})

        slides: List[Dict[str, Any]] = []

        for idx, slide_path in enumerate(slide_paths):
            slide_info = self._analyze_slide(slide_path, idx + 1)
            slides.append(slide_info)

        data: Dict[str, Any] = {}

        if slides:
            data['slides'] = [{'name': s['name'], 'number': s['slide_num'], 'shapes': s['shapes'], 'line': s['line']} for s in slides]

        # Media
        media = self._media_rows()
        if media:
            data['media'] = media

        return ResultBuilder.create(
            result_type='pptx_structure',
            source=self.path,
            data=data,
            contract_version=CONTRACT_VERSION,
            confidence=None if warnings else 1.0,
            warnings=warnings or None,
        )

    def _slide_paths(self) -> Tuple[List[str], bool]:
        """The slide parts in the deck's order, ``sldIdLst`` (BACK-3284): a moved slide keeps its part's name, and a part the
        list leaves out is no slide. A deck without a list that resolves is read by part number (``slide10.xml`` is tenth);
        whether the order is the deck's comes second."""
        listed = self._listed_slide_paths()
        if listed:
            return listed, True
        numbered = [(int(match.group(1)), part) for part in self.parts
                    if (match := re.fullmatch(r'ppt/slides/slide(\d+)\.xml', part))]
        return [part for _, part in sorted(numbered)], False

    def _listed_slide_paths(self) -> List[str]:
        """The parts ``sldIdLst`` names, in its order; none when any of them cannot be found."""
        if self.content_tree is None:
            return []
        targets = self._related_parts(self.CONTENT_PATH)
        ids = self.content_tree.findall(f"{{{self.NAMESPACES['p']}}}sldIdLst/{{{self.NAMESPACES['p']}}}sldId")
        paths = [targets.get(slide.get(f"{{{self.NAMESPACES['r']}}}id", ''), '') for slide in ids]
        return paths if all(path in self.parts for path in paths) else []

    def _related_parts(self, part: str) -> Dict[str, str]:
        """Relationship id -> the part it names, from *part*'s ``.rels``; a target is relative to *part*'s folder."""
        folder, name = posixpath.split(part)
        links = self._read_xml(f'{folder}/_rels/{name}.rels')
        if links is None:
            return {}
        return {link.get('Id', ''): posixpath.normpath(posixpath.join('/', folder, link.get('Target', '')))[1:] for link in links}

    def _extract_shape_title(self, shape, ns_a: str, ns_p: str) -> Optional[str]:
        """Return the title text from a title/ctrTitle placeholder shape, or None."""
        nvSpPr = shape.find(f'.//{{{ns_p}}}nvSpPr')
        if nvSpPr is None:
            return None
        nvPr = nvSpPr.find(f'{{{ns_p}}}nvPr')
        if nvPr is None:
            return None
        ph = nvPr.find(f'{{{ns_p}}}ph')
        if ph is None or ph.get('type') not in ('title', 'ctrTitle'):
            return None
        texts = [t.text for t in shape.iter(f'{{{ns_a}}}t') if t.text]
        if not texts:
            return None
        full = ''.join(texts)
        return full[:60] + ('...' if len(full) > 60 else '')

    def _analyze_slide(self, slide_path: str, slide_num: int) -> Dict[str, Any]:
        """Analyze a single slide."""
        slide_tree = self._read_xml(slide_path)

        title = f'Slide {slide_num}'
        text_count = 0
        shapes_count = 0

        if slide_tree is not None:
            a = self.NAMESPACES['a']
            p = self.NAMESPACES['p']

            shapes = list(slide_tree.iter(f'{{{p}}}sp'))
            shapes_count = len(shapes)

            for shape in shapes:
                shape_title = self._extract_shape_title(shape, a, p)
                if shape_title:
                    title = shape_title
                    break

            text_count = len(list(slide_tree.iter(f'{{{a}}}t')))

        return {
            'name': title,
            'slide_num': slide_num,
            'shapes': shapes_count,
            'text_elements': text_count,
            'line': slide_num,
        }

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a slide by number or title match."""
        slide_paths, _ = self._slide_paths()

        # Try to parse as slide number
        try:
            slide_num = int(name)
            if 1 <= slide_num <= len(slide_paths):
                return self._extract_slide_content(slide_paths[slide_num - 1], slide_num)
        except ValueError:
            pass

        # Search by title
        for idx, slide_path in enumerate(slide_paths):
            slide_info = self._analyze_slide(slide_path, idx + 1)
            if name.lower() in slide_info['name'].lower():
                return self._extract_slide_content(slide_path, idx + 1)

        return None

    def _extract_slide_content(self, slide_path: str, slide_num: int) -> Dict[str, Any]:
        """Extract full content from a slide."""
        slide_tree = self._read_xml(slide_path)
        if slide_tree is None:
            return {'name': f'Slide {slide_num}', 'source': '', 'line_start': slide_num, 'line_end': slide_num}

        a = self.NAMESPACES['a']

        # Extract all text
        texts = []
        for t in slide_tree.iter(f'{{{a}}}t'):
            if t.text:
                texts.append(t.text)

        content = '\n'.join(texts)

        return {
            'name': f'Slide {slide_num}',
            'line_start': slide_num,
            'line_end': slide_num + len(texts),
            'source': f"Slide {slide_num}\n{'=' * 40}\n\n{content}",
        }
