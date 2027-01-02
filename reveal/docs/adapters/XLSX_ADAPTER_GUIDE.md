---
title: Excel (XLSX) Adapter Guide
category: guide
---
# Excel (XLSX) Adapter Guide

**Adapter**: `xlsx://`
**Status**: 🟢 Stable (v0.49.0+)
**Purpose**: Excel spreadsheet inspection, data extraction, and CSV export

---

## Quick Start

```bash
# View workbook overview (all sheets)
reveal file.xlsx

# Extract specific sheet (by name)
reveal xlsx file.xlsx --sheet Sales

# Extract cell range (A1 notation)
reveal xlsx file.xlsx --sheet Sales --cells A1:C10

# Export sheet as CSV
reveal xlsx file.xlsx --sheet Sales --format csv

# Search across all sheets
reveal xlsx file.xlsx --match revenue
```

---

## Features

### Workbook Overview

**View all sheets in a workbook:**
```bash
reveal 'xlsx://sales_report.xlsx'
```

**Output:**
```
File: sales_report.xlsx

Sheets (3) -- open one with --sheet NAME or --sheet INDEX:
  [0]  Sheet1 (A1:L500) - 500 rows, 12 cols
  [1]  Sales (A1:H1234) - 1234 rows, 8 cols, 12 formulas
  [2]  Summary (A1:E25) - 25 rows, 5 cols
```

Sheets are numbered as `--sheet` counts them, from 0. Workbook properties (author,
created/modified dates) are not shown. A detected Power Pivot model, Power Query,
external connections or named ranges add a line each with the query that opens them.
`reveal sales_report.xlsx` (the file view) lists the same sheets numbered from 1, as
element lines.

### Sheet Extraction

**By name (case-insensitive):**
```bash
reveal xlsx file.xlsx --sheet Sales
reveal xlsx file.xlsx --sheet sales     # Case-insensitive
```

**By index (0-based):**
```bash
reveal xlsx file.xlsx --sheet 0         # First sheet
reveal xlsx file.xlsx --sheet 1         # Second sheet
```

**Output shows:**
- Sheet name, dimension and its row and column counts
- The sheet's rows, numbered from 1 as in Excel (the first row is whatever the sheet
  holds there; reveal does not detect a header row or column types)
- The first 100 rows by default, with a `Truncated rows: showing 100 of N` line when
  the sheet is longer; `--limit N` changes the cap and `--format csv` returns every row

### Cell Range Extraction

**A1 notation support:**
```bash
# Simple range
reveal xlsx file.xlsx --sheet Sales --cells A1:C10

# Whole columns
reveal xlsx file.xlsx --sheet Sales --cells B:B

# Whole rows
reveal xlsx file.xlsx --sheet Sales --cells 5:5

# One cell
reveal xlsx file.xlsx --sheet Sales --cells B2

# Large ranges (any Excel column, up to XFD)
reveal xlsx file.xlsx --sheet Data --cells A1:ZZ1000
```

**What you get:**
- The cell values in the range, by Excel's own row and column numbers (a blank row
  in the sheet is an empty row in the result, so later rows keep their numbers;
  `--cells A3:C5` prints rows 3-5, and JSON gives the first one as `first_row`)
- Empty cells as `""` in JSON and blank in text
- Any other range form is an error naming the forms above, not the whole sheet

### CSV Export

**Export any sheet to CSV format.** A CSV export has every row of the sheet (or of the
range); a `--limit N` cut is reported on stderr, so the CSV on stdout stays clean.
```bash
# Full sheet
reveal xlsx file.xlsx --sheet Sales --format csv

# Specific range
reveal xlsx file.xlsx --sheet Sales --cells A1:E100 --format csv

# Pipe to file
reveal xlsx file.xlsx --sheet Sales --format csv > sales.csv
```

**CSV output characteristics:**
- RFC 4180 compliant: every row has the width of the widest row (short rows are padded with empty fields), so `pd.read_csv()` keeps its columns
- Double-quoted fields with embedded commas/quotes
- UTF-8 encoding
- CRLF line endings (Excel compatible)

### Search Across Sheets

**Find data across entire workbook:**
```bash
# Simple search (case-insensitive)
reveal xlsx file.xlsx --match revenue

# Multiple matches show sheet + cell location
```

**Output** (each matching row, by sheet, with its Excel row number):
```
3 matches for "revenue" across 2 sheets:

  [Sales] — 2 matches
    row    1:  Date | Product | Revenue
    row   15:  Total Revenue | | 1234567

  [Summary] — 1 match
    row    3:  Q1 Revenue | 250000
```

---

## Options

Options are flags on `reveal xlsx FILE`; the resource URI `xlsx://FILE` takes the same flags. The query-string
spellings (`?sheet=Sales`, `?range=`, `?search=`, ...) exit 2 naming the flag
(`?range` is `--cells`, `?search` is `--match`).

| Flag | Type | Description | Example |
|------|------|-------------|---------|
| `--sheet` | string\|int | The sheet view: sheet name (case-insensitive; an exact name wins, then a unique part of one) or 0-based index | `--sheet Sales` or `--sheet 0` |
| `--cells` | string | Sheet view: `A1:C10`, whole columns `B:D`, whole rows `5:7`, or one cell `B2` | `--cells A1:C10` |
| `--format` | string | `csv` renders the sheet view as CSV (every row); `json` and `text` render every answer | `--format csv` |
| `--match` | string, repeatable | The search: rows of every sheet holding the text (case-insensitive); repeat it to require every term in a row | `--match revenue` |
| `--limit` | int, 0 or more | Rows (sheet view) or matches (search); `0` or `--all` is every row; absent: 100 in the sheet view (it says so), every row with `--format csv`, every match in a search | `--limit 500` |
| `--powerpivot` | string | Power Pivot data model mode (see below; bare means `schema`) | `--powerpivot schema` |
| `--powerquery` | string | Power Query M code mode: `list` (bare), `show`, or one query by name | `--powerquery list` |
| `--names` | string | Show named ranges / defined names: `list` (bare) | `--names list` |
| `--connections` | string | External connections mode: `list` (bare) or `show` | `--connections list` |
| `--formulas` | on\|off | Sheet view: show formulas instead of computed values | `--formulas on` |

The six views (`--sheet`, `--match`, `--powerpivot`, `--powerquery`, `--names`, `--connections`) are one answer
each: two in one request exit 2. An option the selected view does not read (`--cells` on the overview), an unknown
option, or a setting given twice with different values exits 2 naming what the view takes.
A value an option cannot apply exits 2 and names what it accepts: an unknown mode, a `--limit` that is
not a whole number or is negative, a `--formulas` that is not on or off, an empty value of any option
(`--powerquery "$Q"` with `Q` unset: the bare `--powerquery` is the list), and a `--powerquery NAME` that matches no query (the message lists the queries).
Each was read as its default before.

**Parameter combinations:**
```bash
# Sheet + range
reveal xlsx file.xlsx --sheet Sales --cells A1:E50

# Sheet + format
reveal xlsx file.xlsx --sheet Sales --format csv

# Sheet + range + format
reveal xlsx file.xlsx --sheet Sales --cells A1:E50 --format csv

# Sheet + limit
reveal xlsx file.xlsx --sheet Sales --limit 10

# Search only (no sheet needed)
reveal xlsx file.xlsx --match revenue
```

---

## Output Formats

### Text Format (default)

**Human-readable table output:**
```bash
reveal xlsx file.xlsx --sheet Sales
```

Output includes:
- Sheet metadata (name, dimension, row and column counts)
- One line per row: its number, then its cells separated by ` | `
- A `Truncated rows` line when not every row is shown

### JSON Format

**Machine-readable structured output:**
```bash
reveal xlsx file.xlsx --sheet Sales --format json
```

**JSON structure:**
```json
{
  "contract_version": "1.1",
  "type": "xlsx_sheet",
  "source": "file.xlsx",
  "source_type": "file",
  "sheet_name": "Sales",
  "rows": [
    ["Date", "Product", "Quantity"],
    ["2024-01-01", "Widget A", "150"]
  ],
  "dimension": "A1:H1234",
  "row_count": 1234,
  "column_count": 8,
  "meta": {
    "warnings": [
      {"type": "truncated", "field": "rows", "shown": 100, "total": 1234,
       "message": "rows: showing 100 of 1234 — set --limit N (0 or --all = every row), or --format csv for every row"}
    ]
  }
}
```

Cell values are strings as stored in the workbook (numbers unformatted, dates as
Excel serial numbers); no column types are inferred.

`row_count` is the number of rows the view covers before `--limit`: every row from 1 to the
sheet's last row (or every row of a `--cells`), blank rows included, so it is the total the
`truncated` warning states and the `Rows:` line of the text view. A blank row is listed as an
empty row so row numbers line up with Excel's. The workbook overview's per-sheet `rows` counts
the rows Excel stores, which leaves blank rows out.

A sheet of the overview that could not be read has `sheets[].error`, a sentence, in place of its `rows` and `cols`:
`{"name": "S2", "error": "could not parse (corrupt or malformed XML)"}`. The other sheets keep theirs, and the answer exits 3
(`sheet_parse_failed` in `meta.warnings`).

### CSV Format

**Excel-compatible CSV:**
```bash
reveal xlsx file.xlsx --sheet Sales --format csv
```

Output characteristics:
- Every row of the sheet, in order (the first row is the sheet's first row)
- Quoted fields (handles commas, quotes, newlines)
- UTF-8 encoding
- CRLF line endings

---

## Power Pivot Workbooks

Reveal detects Excel workbooks with an embedded Power Pivot / SSAS data model and
surfaces the model's structure via `--powerpivot` modes.

### Detection

Power Pivot workbooks are automatically detected at the overview level:

```bash
reveal model.xlsx
```
```
File: model.xlsx

Sheets (2): ...

⚡ Power Pivot model detected (xl/model/item.data)
   Tables: Sales, Product, Date, Customer
   Run with --powerpivot schema to explore the full model
```

### What Gets Extracted: Capability Matrix

Reveal uses a three-tier extraction strategy depending on what metadata is embedded
in the file. The tier is selected automatically — no configuration needed.

| Format | How to identify | Tables | Columns | DAX | Relationships |
|--------|----------------|--------|---------|-----|---------------|
| **Excel 2010** | `xl/customData/item1.data` + XMLA in `customXml/` | ✅ | ✅ | ✅ full expressions | ✅ |
| **Excel 2013+** | `xl/model/item.data` + XMLA in `customXml/` | ✅ | ✅ | ✅ full expressions | ✅ |
| **Modern / Power BI export** | `xl/model/item.data`, no XMLA | ✅ | ✅ (via pbixray) | ⚠️ if authored | ✅ (via pbixray) |
| **External SSAS/OLAP** | `xl/pivotCache/` with `cacheHierarchies` | ✅ names only | ❌ | ❌ | ❌ |
| **Power Query (DataMashup)** | `customXml/` contains `DataMashup` | ❌ | ❌ | ❌ | ❌ |

**Tier 1 — XMLA (Excel 2010 and 2013+)**: The old "Gemini" format stores a UTF-16
XMLA metadata envelope in `customXml/itemN.xml` alongside the binary VertiPaq data.
Reveal parses this directly — no dependencies beyond stdlib.

**Tier 2 — pbixray (modern Excel 365 / Power BI exports)**: Modern files have the
binary VertiPaq store but no XMLA envelope. If the optional `pbixray` library is
installed (`pip install "reveal-cli[powerpivot]"`), reveal reads the `metadata.sqlitedb` embedded in
`xl/model/item.data` to get full columns and relationships. DAX measures are
extracted when present (many demo/sample files have none).

**Tier 3 — pivot cache fallback**: When neither XMLA nor pbixray is available,
reveal scans `xl/pivotCache/pivotCacheDefinition*.xml` for `cacheHierarchy`
elements to infer table names. Columns, DAX, and relationships are unavailable.

**Power Query (DataMashup)** — files whose `customXml/` contains a `DataMashup`
blob (M formula/query engine) are not Power Pivot workbooks. Use `--powerquery list`
to extract M code (see Power Query section below).

### Query Modes

| Mode | Description |
|------|-------------|
| `--powerpivot tables` | Table names + column counts |
| `--powerpivot schema` | Full table + column listing + measure names |
| `--powerpivot measures` | Measure names + owning table |
| `--powerpivot dax` | Measure names + full DAX expressions |
| `--powerpivot relationships` | Full relationship graph (from-table → to-table, join columns, cardinality) |

### Examples

```bash
# List all tables in the model
reveal xlsx model.xlsx --powerpivot tables

# Full schema: tables, columns, measures
reveal xlsx model.xlsx --powerpivot schema

# DAX expressions for all measures
reveal xlsx model.xlsx --powerpivot dax

# Relationship graph
reveal xlsx model.xlsx --powerpivot relationships
```

**`--powerpivot schema` output (XMLA tier — full detail):**
```
Power Pivot Model: ContosoPnL.xlsx

Tables (4):
  Finance Data (10 columns)
    Fiscal Month, Profit Center, Account, Actual, Budget, Forecast, ... (10 total)
  Accounts (5 columns)
    Account, Line Item, Group, Sub Class, Class
  Executive Geography (9 columns)
    Profit Center, Exec Org, Exec Function Summary, ... (9 total)
  Date (5 columns)
    Date, Fiscal Year, Fiscal Qtr, Fiscal Month, Month

Measures (81):
  [Actual $]  Finance Data
  [Budget $]  Finance Data
  ...
```

**`--powerpivot schema` output (pivot cache fallback — table names only):**
```
Power Pivot Model: report.xlsx

Tables (6):
  SalesFact
  Product
  Date
  ...

(Schema limited — install reveal-cli[powerpivot] for full columns and DAX)
```

**`--powerpivot relationships` output:**
```
Relationships (3):
  Finance Data
    [Account] (Many)  ->  Accounts[Account] (One)
    [Profit Center] (Many)  ->  Executive Geography[Profit Center] (One)
    [CalculatedColumn1] (Many)  ->  Date[Date] (One)
```

### Optional: pbixray for Modern Files

To unlock full column and relationship extraction from modern Excel 365 / Power BI
export files (Tier 2), install `pbixray` (the `powerpivot` extra):

```bash
pip install "reveal-cli[powerpivot]"
```

Without it, modern files fall back to Tier 3 (table names only). With it, reveal
automatically uses `pbixray` for any file that has `xl/model/item.data` but no XMLA
envelope. No configuration needed — detection is automatic.

`pbixray` requires a compiled C extension (`xpress9`). Pre-built wheels are available
for x86_64 Linux on PyPI. ARM/other platforms may need to build from source.

### Use with MCP

```
reveal_run(['xlsx', 'model.xlsx', '--powerpivot', 'tables'])
reveal_run(['xlsx', 'model.xlsx', '--powerpivot', 'relationships'])
```

---

## Power Query (M Code)

Power Query (also called "Get & Transform") embeds M language queries in the workbook. These define the ETL pipeline — where data comes from and how it's shaped. Reveal extracts this using stdlib only (no extra dependencies); the DataMashup inner ZIP is parsed directly.

### How It Works

Power Query M code is stored in a `customXml/itemN.xml` file that contains a base64-encoded inner ZIP. The ZIP contains `Formulas/Section1.m` with all query definitions. The workbook overview will show "📦 Power Query detected" when queries are present.

### Query Modes

| Mode | Description |
|------|-------------|
| `--powerquery list` | Query names and line counts (default) |
| `--powerquery show` | Full M code for all queries |
| `--powerquery NAME` | M code for a specific named query |

### Examples

```bash
# List all Power Query queries in the workbook
reveal xlsx file.xlsx --powerquery list

# Show full M code for all queries
reveal xlsx file.xlsx --powerquery show

# Show M code for a specific query
reveal xlsx file.xlsx --powerquery SalesData

# Quoted names with spaces still work (case-insensitive match)
reveal xlsx file.xlsx --powerquery 'Sales Data'
```

### Sample Output

```
Power Query: report.xlsx

Queries (5):
  Customer  (8 lines)
  Product   (6 lines)
  SalesData (12 lines)
  DateDim   (5 lines)
  Calendar  (3 lines)

Run with --powerquery show to see all M code
Run with --powerquery NAME to see a specific query
```

---

## Named Ranges

Named ranges (Excel "Defined Names") give human-readable names to cell ranges, formulas, or constants. They are the semantic API of the workbook — how formulas reference data.

Extracted from `xl/workbook.xml` `<definedNames>` using stdlib XML parsing (no openpyxl needed).

### Examples

```bash
# List all named ranges
reveal xlsx file.xlsx --names list
```

### Sample Output

```
Named Ranges: model.xlsx

  Name        Scope    Reference
  ----------  -------  --------------------
  TaxRate     global   0.08
  SalesRange  global   Sheet1!$A$1:$Z$500
  _Print_Area sheet:0  Sheet1!$A$1:$T$100   (hidden)
```

Scope: `global` = workbook-wide; `sheet:N` = visible only within that sheet (0-based index).
Hidden ranges (internal Excel bookkeeping) are flagged with `(hidden)`.

---

## External Data Connections

Connections reveal where the workbook pulls data from: ODBC databases, OLE DB, web queries, text files, or Power Query connections. Extracted from `xl/connections.xml`.

### Connection Modes

| Mode | Description |
|------|-------------|
| `--connections list` | Connection names, types, and source summary (default) |
| `--connections show` | Full connection strings, SQL commands, and refresh settings |

### Examples

```bash
# List all connections
reveal xlsx file.xlsx --connections list

# Full connection details (connection strings and SQL)
reveal xlsx file.xlsx --connections show
```

### Sample Output — list

```
External Connections: report.xlsx

Connections (3):
  SalesDB  [ODBC]  DRIVER={SQL Server};SERVER=db01;DATABASE=Sales
  WebQuery [Web]   https://api.example.com/data
  Products [Power Query]

Run with --connections show for full connection strings and SQL
```

### Connection Types

| Type ID | Label |
|---------|-------|
| 1 | ODBC |
| 2 | OLE DB |
| 3 | Web |
| 4 | Text File |
| 5 | ADO |
| 100 | Power Query |

---

## Element Extraction

**Extract individual sheets by name:**
```bash
# Standard element syntax
reveal file.xlsx Sheet1
reveal file.xlsx Sales

# Case-insensitive
reveal file.xlsx sales
```

This shows the sheet's first 20 rows and says how many it left out. For every row, or
`--cells`/`--limit`, use the subcommand:
```bash
reveal xlsx file.xlsx --sheet Sheet1
```

---

## Common Workflows

### Workflow 1: Quick Data Inspection

**Scenario:** New Excel file, need to understand its structure.

```bash
# Step 1: See what sheets exist
reveal report.xlsx

# Output shows:
#   :1      Sales (A1:H1234) - 1234 rows, 8 cols
#   :2      Returns (A1:F89) - 89 rows, 6 cols
#   :3      Summary (A1:E25) - 25 rows, 5 cols

# Step 2: Inspect specific sheet
reveal report.xlsx Sales

# Step 3: Look at specific range
reveal xlsx report.xlsx --sheet Sales --cells A1:E25
```

### Workflow 2: CSV Export for Analysis

**Scenario:** Export Excel data for use in other tools.

```bash
# Export full sheet
reveal xlsx data.xlsx --sheet Transactions --format csv > transactions.csv

# Export specific range only
reveal xlsx data.xlsx --sheet Summary --cells A1:D100 --format csv > summary.csv

# Verify export
wc -l transactions.csv
head -5 transactions.csv
```

### Workflow 3: Multi-File Data Search

**Scenario:** Find all mentions of "Q4 Revenue" across multiple reports.

```bash
# Search each file
find reports/ -name "*.xlsx" | while read f; do
  echo "=== $f ==="
  reveal xlsx "$f" --match "Q4 Revenue"
done

```

### Workflow 4: Automated Report Extraction

**Scenario:** Extract same sheet from multiple files.

```bash
# Extract Sales sheet from all monthly reports
for month in jan feb mar apr; do
  reveal xlsx "reports/${month}_report.xlsx" --sheet Sales --format csv > ${month}_sales.csv
done

# Combine into single file, with the month as the first column
echo "Month,Date,Product,Amount" > all_sales.csv
for csv in *_sales.csv; do
  month=${csv%_sales.csv}
  tail -n +2 "$csv" | sed "s/^/$month,/" >> all_sales.csv
done
```

### Workflow 5: Data Quality Check

**Scenario:** Verify data completeness before processing.

```bash
# Get sheet overview
reveal xlsx report.xlsx --sheet Data --format json | jq '{
  file: .source,
  sheet: .sheet_name,
  dimension,
  rows: .row_count,
  columns: .column_count,
  header: .rows[0],
  empty_cells: [.rows[][] | select(. == "")] | length
}'

# Check for expected columns (the first row is the header, if the sheet has one)
reveal xlsx report.xlsx --sheet Data --format json | jq '.rows[0] | contains(["Date", "Amount", "Status"])'
```

---

## Performance Characteristics

### File Size Handling

| File Size | Load Time | Memory Usage | Recommended Approach |
|-----------|-----------|--------------|----------------------|
| < 1 MB | < 100ms | ~5 MB | Direct access |
| 1-10 MB | 100ms-1s | ~20 MB | Direct access |
| 10-50 MB | 1-5s | ~100 MB | Use `range=` for specific cells |
| > 50 MB | guarded | — | Sheet skipped with "too large to parse" message; other sheets unaffected |

**Large sheet guard:** Individual worksheet XML parts larger than 50 MB are skipped
during workbook overview. The sheet appears in the listing with a clear message
rather than silently showing `0 rows, 0 cols`. Other sheets in the same workbook
parse normally. To access a large sheet's data, extract a specific range:

```bash
reveal xlsx huge_file.xlsx --sheet FactSales --cells A1:Z1000
```

### Large File Strategies

**For files > 50 MB:**
```bash
# Don't: Load entire sheet
reveal xlsx huge_file.xlsx --sheet Data  # Slow, memory-intensive

# Do: Extract specific range
reveal xlsx huge_file.xlsx --sheet Data --cells A1:Z1000  # Fast

# Do: Export to CSV for external processing
reveal xlsx huge_file.xlsx --sheet Data --format csv | split -l 10000 - chunk_
```

**Row limits:**
```bash
# Preview first 10 rows
reveal xlsx file.xlsx --sheet Sales --limit 10

# Preview last 10 rows (not supported - use CSV + tail)
reveal xlsx file.xlsx --sheet Sales --format csv | tail -11
```

---

## Limitations

### What XLSX Adapter Does NOT Support

1. **Formulas** - Values by default; `--formulas on` shows formula text. A formula with no cached value (a file never opened in Excel) shows empty.
2. **Formatting** - No colors, fonts, borders, cell styles
3. **Charts/Images** - Not extracted
4. **Macros/VBA** - Not executed or extracted (xlsm VBA remains in the binary `vbaProject.bin` blob)
5. **Standard pivot tables** - Shown as static data only (regular Excel pivot tables, not Power Pivot). Power Pivot / SSAS data models are supported via `--powerpivot` — see Power Pivot section above.
6. **Multiple sheets simultaneously** - One sheet per query
7. **Password-protected files** - Not supported
8. **Binary XLS files** - Only .xlsx/.xlsm (XML-based) supported; legacy `.xls` (BIFF format) is not
9. **Write operations** - Read-only (no editing)
10. **`.xlsb`, `.pbix`, `.pbit`, `.bim`** - Not supported as input formats

### Known Edge Cases

**Merged cells:**
- Only top-left cell value shown
- Other cells in merge appear empty

**Date handling:**
- Dates appear as Excel serial numbers (e.g. 45292 = 2024-01-01); there is no date detection
- A date stored as text in the cell shows as that text

**Number precision:**
- Floating point precision matches Excel (15 significant digits)
- Very large numbers may lose precision

**Empty rows/columns:**
- Trailing empty rows/columns not included in dimensions
- Embedded empty rows/columns preserved

---

## Error Messages

Each prints `Error (reveal xlsx): ...` once (`Error (xlsx://)` for the URI form). A wrong target (a missing file, a file that is not an Excel
workbook, a sheet or range that names nothing) exits 2; a workbook that could not be read exits 3.
An answer missing a part it is built from also exits 3, beside its warning: an overview with a corrupt
sheet (`sheet_parse_failed`), a search that could not read a sheet (`sheets_unsearched`), and a
`--powerpivot` or `--powerquery` view with an unreadable part (`part_unreadable`). The overview's Power
Pivot banner is optional: its unreadable part is a warning and the overview exits 0.

**File not found:**
```
Error (reveal xlsx): Path not found: /path/to/file.xlsx
```

**Sheet not found:**
```
Error (reveal xlsx): Sheet not found: Salesss. --sheet takes a name or a 0-based index: 0=Sheet1, 1=Sales, 2=Summary
```

**Invalid range:**
```
Error (reveal xlsx): Invalid range: A1-C3 -- use A1:C10, B:D (columns), 5:7 (rows) or B2 (one cell)
```

Any column letters work (`A1:XFD10`); only the shape of the range is checked.

**Corrupted file** (not a zip archive, or a zip with no workbook inside):
```
Error (reveal xlsx): bad.xlsx is not a valid .xlsx workbook (not a zip archive)
Error (reveal xlsx): other.xlsx is not an Excel workbook: the zip has no xl/workbook.xml
```

**Unreadable file** (exit 3):
```
Error (reveal xlsx): locked.xlsx could not be read (PermissionError: Permission denied)
```

---

## Tips & Best Practices

### Progressive Disclosure

**Start broad, drill down:**
```bash
# 1. What sheets exist?
reveal report.xlsx

# 2. What's in this sheet?
reveal report.xlsx Sales

# 3. Extract specific data
reveal xlsx report.xlsx --sheet Sales --cells A1:E100 --format csv
```

### Case-Insensitive Sheet Names

Sheet names are matched case-insensitively:
```bash
reveal xlsx file.xlsx --sheet SALES    # Matches "Sales"
reveal xlsx file.xlsx --sheet sales    # Matches "Sales"
reveal xlsx file.xlsx --sheet Sales    # Matches "Sales"
```

### CSV Export Compatibility

Exported CSVs work with:
- Excel (import back)
- Google Sheets (import)
- Pandas: `pd.read_csv()`
- SQLite: `.import --csv`
- Most data tools (RFC 4180 compliant)

### Range Syntax Tips

```bash
# Single column (all rows)
--cells A:A

# Single row (all columns)
--cells 5:5

# From start to column
--cells A1:C1048576

# Wide ranges (any column up to XFD)
--cells A1:ZZ100
```

---

## Integration with Other Tools

### With pandas

```python
import io
import subprocess
import pandas as pd

# Export to CSV, load with pandas
csv_data = subprocess.check_output([
    'reveal', 'xlsx', 'report.xlsx', '--sheet', 'Sales', '--format', 'csv'
], text=True)

df = pd.read_csv(io.StringIO(csv_data))
```

### With jq

```bash
# Extract specific columns
reveal xlsx file.xlsx --sheet Sales --format json | \
  jq '.rows[] | [.[0], .[2], .[4]]'

# Filter rows (cells are strings: convert before comparing numbers)
reveal xlsx file.xlsx --sheet Sales --format json | \
  jq '.rows[] | select((.[3] | tonumber? // 0) > 100)'
```

### With sqlite

```bash
# Export to CSV, import to SQLite
reveal xlsx data.xlsx --sheet Transactions --format csv > transactions.csv
sqlite3 data.db ".import --csv transactions.csv transactions"
```

---

## Version History

### v0.65.0 (2026-03-18, session cooling-current-0318)
- ✅ **Large sheet guard**: sheets > 50 MB show "too large to parse (N MB)" instead of silent `0 rows, 0 cols`
- ✅ **Column count fix**: derived from `dimension` ref tag instead of first-row cell count — fixes sparse rows and dynamic array spill zones
- ✅ **Real-world fixture coverage**: 8 new fixtures across `tests/fixtures/xlsx/` and `tests/fixtures/xlsx/powerpivot/` (general sheets, dynamic arrays, Contoso 2010/2013 XMLA, 4 Power BI service samples)
- ✅ **Power Pivot capability matrix validated** against real files: Excel 2010 (customData), Excel 2013+ (model/item.data + XMLA), modern Power BI exports (no XMLA), Power Query (DataMashup — not PowerPivot)
- ✅ `pbixray` identified as optional dependency for Tier 2 extraction (modern files): unlocks columns + relationships where only table names were previously available
- ✅ 117 tests total (4 new real-world fixture tests)

### v0.64.0+ (2026-03-17, sessions timeless-launch-0317, zifaxo-0317)
- ✅ `--powerpivot relationships` — full relationship graph from SSAS ASSL model
- ✅ DAX regex fix: handles tableless `CREATE MEASURE` format (real-world files)
- ✅ External SSAS/OLAP workbook detection via `xl/pivotCache/` sentinel
- ✅ 113 tests total

### v0.64.0 (2026-03-17, session timeless-launch-0317)
- ✅ Power Pivot model extraction: `--powerpivot tables/schema/measures/dax`
- ✅ Detects Excel 2010, 2013+, and Power BI export formats
- ✅ Pure stdlib — no new dependencies
- ✅ 44 new tests

### v0.49.0 (2024-02-10)
- ✅ Initial release
- ✅ Workbook overview and sheet listing
- ✅ Sheet extraction by name or index (case-insensitive)
- ✅ Cell range extraction with A1 notation
- ✅ CSV export with `--format csv`
- ✅ Search across sheets
- ✅ JSON output format
- ✅ 40+ comprehensive tests
- ✅ Performance tested up to 20K+ rows

---

## Related Documentation

- [QUICK_START.md](../QUICK_START.md) - General reveal usage
- [QUERY_SYNTAX_GUIDE.md](../guides/QUERY_SYNTAX_GUIDE.md) - Query parameters
- [FIELD_SELECTION_GUIDE.md](../guides/FIELD_SELECTION_GUIDE.md) - Token optimization with `--fields`
- [OUTPUT_CONTRACT.md](../development/OUTPUT_CONTRACT.md) - JSON output structure

---

## See Also

- **Office document support**: Also check `reveal file.docx` and `reveal file.pptx`
- **CSV analysis**: For CSV files, use `reveal file.csv` (dedicated CSV analyzer)
- **JSON data**: For JSON files, use `reveal json://file.json/path/to/key`

---

**Questions or issues?** See [CONTRIBUTING.md](../../../CONTRIBUTING.md) for how to report bugs or request features.
