"""Ratchet: a Python file over M101's 1,000 lines may not grow (BACK-2217).

``reveal check`` reports a file over 1,000 lines (M101) and nothing gated on it: between 2026-10-25 and 2026-12-19
the Python files over the line went from 30 to 40 and the longest from 3,166 to 3,656 lines.

Each such file is frozen in ``scripts/file_size_baseline.json`` at a ceiling: its length rounded up to the next
50 lines, so a fix that adds a few lines passes and a feature does not. No new file may cross 1,000 lines. A file
that shrank by a whole step must be locked in with ``--update-baseline``, so a ceiling only ever falls. Moving or
splitting a file reads as one new offender and one stale entry; the update accepts it as long as neither the number
of offenders nor the sum of the ceilings rises.

Run:
    python scripts/check_file_size.py                   # exits 1 on growth or a stale ceiling
    python scripts/check_file_size.py --update-baseline # lower the ceilings after a split
"""

import json
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / 'scripts' / 'file_size_baseline.json'
TREE = 'reveal'
LIMIT = 1000  # M101's "too large"
STEP = 50


def sizes(root: Path = ROOT) -> Dict[str, int]:
    """Repo path -> line count of every Python file over LIMIT."""
    counts = {path.relative_to(root).as_posix(): path.read_bytes().count(b'\n')
              for path in sorted((root / TREE).rglob('*.py'))}
    return {name: lines for name, lines in counts.items() if lines > LIMIT}


def ceiling(lines: int) -> int:
    return -(-lines // STEP) * STEP


def problems(baseline: Dict[str, int], now: Dict[str, int]) -> List[str]:
    grown = [f'  {name}: {lines} lines, ' + (f'ceiling {baseline[name]}' if name in baseline else f'new over {LIMIT}')
             for name, lines in now.items() if lines > baseline.get(name, LIMIT)]
    stale = [f'  {name}: ceiling {top}, now {now.get(name) or f"under {LIMIT}"}'
             for name, top in sorted(baseline.items()) if ceiling(now.get(name, 0)) < top]
    lines = []
    if grown:
        lines += [f'Python files over {LIMIT} lines grew:', *grown,
                  '  fix: put the new code in a module of its own, or move a self-contained part out (BACK-2217)']
    if stale:
        lines += ['Files shrank but the baseline still allows the old length:', *stale,
                  '  lock it in: python scripts/check_file_size.py --update-baseline']
    return lines


def refusals(baseline: Dict[str, int], now: Dict[str, int]) -> List[str]:
    """Why --update-baseline must not accept *now*; empty when it may."""
    new = {name: ceiling(lines) for name, lines in now.items()}
    reasons = [f'{name}: {baseline[name]} -> {top}' for name, top in new.items() if top > baseline.get(name, top)]
    if len(new) > len(baseline):
        reasons.append(f'files over {LIMIT} lines: {len(baseline)} -> {len(new)}')
    if sum(new.values()) > sum(baseline.values()):
        reasons.append(f'sum of ceilings: {sum(baseline.values())} -> {sum(new.values())}')
    return reasons


def main(argv: List[str]) -> int:
    now = sizes()
    baseline: Dict[str, int] = json.loads(BASELINE.read_text(encoding='utf-8')) if BASELINE.exists() else {}
    if '--update-baseline' in argv:
        refused = refusals(baseline, now) if baseline else []
        if refused:
            print('refusing to raise the baseline; split these first:', *(f'  {reason}' for reason in refused), sep='\n')
            return 1
        BASELINE.write_text(json.dumps({name: ceiling(lines) for name, lines in now.items()}, indent=1,
                                       sort_keys=True) + '\n', encoding='utf-8')
        print(f'baseline written: {len(now)} files over {LIMIT} lines')
        return 0
    found = problems(baseline, now)
    print('\n'.join(found) if found else f'file-size ratchet OK ({len(now)} files over {LIMIT} lines, none grew)')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
