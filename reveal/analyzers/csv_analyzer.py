"""CSV/TSV file analyzer.

Handles comma-separated values and tab-separated values files.
Provides schema inference and data quality metrics.
"""

import csv
import logging
from typing import Dict, Iterator, List, Any, Optional, Tuple
from ..base import FileAnalyzer
from ..registry import register
from ..utils.results import ResultBuilder
from ..utils.type_words import column_type_word
from reveal.reveal_types import CONTRACT_VERSION

logger = logging.getLogger(__name__)


@register('.csv', name='CSV', icon='📊', category='data')
@register('.tsv', name='TSV', icon='📊', category='data')
class CsvAnalyzer(FileAnalyzer):
    """CSV/TSV file analyzer.

    Analyzes tabular data files with comma or tab delimiters.
    Common uses: data exports, ETL pipelines, ML datasets, spreadsheet exports.

    Structure view shows:
    - Column names and count
    - Row count
    - Inferred data types per column
    - Missing value counts
    - Sample values from each column

    Extract by row number to view specific records.
    """

    SLICE_FIELDS = ('sample_rows',)  # --head picks rows; columns and schema are the whole file's
    DEFAULT_HEAD = 5
    # The outline lists column names and sample rows, but only a row NUMBER
    # extracts; shown instead of the generic "exact names" hint (BACK-1479).
    EXTRACT_BY_NAME_HINT = (
        "Hint: a CSV extracts rows by number (1 = first data row), not by column or value. "
        "Columns and sample rows in the outline are descriptions, not addresses."
    )

    def _get_delimiter(self, content: str) -> str:
        """Detect delimiter from file content.

        Args:
            content: File content

        Returns:
            Delimiter character (',' or '\t')
        """
        # Use csv.Sniffer to detect delimiter
        try:
            sniffer = csv.Sniffer()
            sample = '\n'.join(content.split('\n')[:5])  # First 5 lines
            dialect = sniffer.sniff(sample)
            # The sniffer can return a delimiter csv.reader refuses: '\x00' or an empty
            # string (TypeError), or the quote character '"' (a file of quoted single
            # values; ValueError on 3.14, accepted before). Ask csv.reader itself, so the
            # fallback below covers whatever the running interpreter rejects, and refuse
            # '"' everywhere so the result does not depend on the interpreter.
            try:
                csv.reader([], delimiter=dialect.delimiter)
            except (TypeError, ValueError) as e:
                raise csv.Error(f"sniffed an unusable delimiter {dialect.delimiter!r}: {e}") from e
            if dialect.delimiter == '"':
                raise csv.Error("sniffed the quote character as the delimiter")
            return dialect.delimiter
        except csv.Error as e:  # Sniffer.sniff raises csv.Error when it cannot pick a delimiter
            logger.debug("csv sniffer failed for %s (%s: %s); falling back to extension heuristic", self.path, type(e).__name__, e)
            # Fallback: check file extension
            if str(self.path).endswith('.tsv'):
                return '\t'
            return ','

    def _records(self, delimiter: str) -> Iterator[Tuple[int, int, List[str]]]:
        """(first line, last line, values) of every record, the header first; a quoted value may run over several lines."""
        reader = csv.reader(self.lines, delimiter=delimiter)
        first = 1
        for row in reader:
            yield first, reader.line_num, row
            first = reader.line_num + 1

    def _parse_csv_rows(self, delimiter: str) -> Tuple[Optional[List[str]], Optional[List[List[str]]]]:
        """Parse CSV and return columns and data rows.

        Returns:
            Tuple of (columns, rows) or (None, None) if parsing fails
        """
        records = (row for _, _, row in self._records(delimiter))
        try:
            columns = [col.strip() for col in next(records)]
            rows = [row for row in records if row]  # Skip empty rows
            return columns, rows
        except StopIteration:
            return None, None

    def _calculate_column_stats(self, col_idx: int, col_name: str,
                                rows: list) -> dict:
        """Calculate statistics for a single column.

        Args:
            col_idx: Column index
            col_name: Column name
            rows: All data rows

        Returns:
            Dict with column statistics
        """
        # Get all values for this column
        col_values = [row[col_idx] if col_idx < len(row) else '' for row in rows]

        # Count missing/empty values
        missing_count = sum(1 for v in col_values if not v or not v.strip())
        non_empty_values = [v for v in col_values if v and v.strip()]

        # Infer type from non-empty values
        inferred_type = column_type_word(non_empty_values)

        # Get unique value count and sample
        unique_values = list(set(non_empty_values))[:5]

        return {
            'name': col_name,
            'type': inferred_type,
            'missing': missing_count,
            'missing_pct': round(missing_count / len(rows) * 100, 1),
            'unique_count': len(set(col_values)),
            'sample_values': unique_values[:3]
        }

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract CSV schema and statistics.

        Args:
            **kwargs: Additional parameters (unused)

        Returns:
            Dict with schema, statistics, and every row in 'sample_rows'; the display
            shows DEFAULT_HEAD of them unless --head/--tail/--range picks rows.
        """
        delimiter = self._get_delimiter(self.content)

        try:
            # Parse CSV
            columns, rows = self._parse_csv_rows(delimiter)

            # Handle parsing failures
            if columns is None:
                return ResultBuilder.create(
                    result_type='csv_structure',
                    source=self.path,
                    data={
                        'row_count': 0,
                        'message': 'CSV file appears to be empty or malformed'
                    },
                    contract_version=CONTRACT_VERSION,
                    confidence=1.0,
                )

            # Handle empty CSV
            if not rows:
                return ResultBuilder.create(
                    result_type='csv_structure',
                    source=self.path,
                    data={
                        'columns': columns,
                        'row_count': 0,
                        'schema': [],
                        'message': 'Empty CSV file (header only)'
                    },
                    contract_version=CONTRACT_VERSION,
                    confidence=1.0,
                )

            # Build schema for all columns
            schema = [
                self._calculate_column_stats(col_idx, col_name, rows)
                for col_idx, col_name in enumerate(columns)
            ]

            return ResultBuilder.create(
                result_type='csv_structure',
                source=self.path,
                data={
                    'columns': columns,
                    'column_count': len(columns),
                    'row_count': len(rows),
                    'schema': schema,
                    'sample_rows': [dict(zip(columns, row)) for row in rows],
                    'delimiter': 'comma' if delimiter == ',' else 'tab'
                },
                contract_version=CONTRACT_VERSION,
                confidence=1.0,
            )

        except csv.Error as e:  # csv.reader: field over the field-size limit, NUL byte (before 3.11)
            logger.debug(f"Error parsing CSV {self.path}: {e}")
            return ResultBuilder.create_error(
                result_type='csv_structure',
                source=self.path,
                error=str(e),
                contract_version=CONTRACT_VERSION,
                message='Failed to parse CSV file',
            )

    def typed_structure(self, *, locate: bool = False, **kwargs) -> Dict[str, Any]:
        """The outline without its sample of the data: a column is an element, at the header's line, and a row of values has no
        name (BACK-3539)."""
        structure = self.get_structure(**kwargs)
        structure.pop('sample_rows', None)
        if structure.get('schema'):
            first, last, _ = next(self._records(self._get_delimiter(self.content)))
            structure['schema'] = [{**column, 'line': first, 'line_end': last} for column in structure['schema']]
        return structure

    def located_structure(self, **kwargs) -> Dict[str, Any]:
        """A row for each column, at the header's line, and one for each record: its source, at its first line."""
        structure = self.get_structure(**kwargs)
        if 'columns' in structure:  # a file with no header, or one that does not parse, has only its message
            records = list(self._records(self._get_delimiter(self.content)))
            structure['schema'] = [{'name': name, 'line': records[0][0]} for name in structure['columns']]
            structure['sample_rows'] = [{'content': '\n'.join(self.lines[first - 1:last]), 'line': first}
                                        for first, last, row in records[1:] if row]
        return structure

    def record_lines(self, number: int) -> Tuple[int, int]:
        """The first and last line of the record that ``get_element(number)`` reads."""
        first, last, _ = list(self._records(self._get_delimiter(self.content)))[number]
        return first, last

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get a specific row by number.

        Args:
            element_name: Row number (1-indexed)
            **kwargs: Additional parameters (unused)

        Returns:
            Dict with row data or None if not found
        """
        try:
            row_num = int(element_name)
        except ValueError:
            return None

        delimiter = self._get_delimiter(self.content)
        records = (row for _, _, row in self._records(delimiter))

        try:
            columns = [col.strip() for col in next(records)]

            # Skip to requested row
            for idx, row in enumerate(records, start=1):
                if idx == row_num:
                    return {
                        'row_number': row_num,
                        'data': dict(zip(columns, row))
                    }

            return None  # Row not found

        except StopIteration:
            return None
