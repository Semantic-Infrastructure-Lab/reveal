"""MIGRATING_TO_1.0.md carries the generated old-to-new table (BACK-2718): it may not drift from the retirement table."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_migration_doc_holds_the_generated_table():
    table = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'retirement_table.py'), '--format', 'markdown'],
                           capture_output=True, text=True, encoding='utf-8', check=True, timeout=120).stdout.strip()
    doc = (ROOT / 'MIGRATING_TO_1.0.md').read_text(encoding='utf-8')
    assert table and table in doc, 'regenerate the table in MIGRATING_TO_1.0.md with scripts/retirement_table.py'
    rows = [line for line in doc.splitlines() if line.startswith('| ')]
    assert rows == [line for line in table.splitlines() if line.startswith('| ')]  # no stale row
