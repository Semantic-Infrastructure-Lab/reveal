#!/usr/bin/env python3
"""B006 ratchet: the count of silent broad-exception handlers in reveal/ may not rise.

One owner for the gate that test.yml and ci-local.sh both run (BACK-3483). The two copies read
any output of ``reveal check`` as a count, so a scan that failed (exit 3, hundreds of files in
error) or a reveal that crashed came out as "0 issues" and passed.

A count is trusted only when the scan was complete:
  - ``reveal check`` exited 0 (no gated findings) or 1 (findings); every other code fails the gate;
  - its output is a JSON document with ``summary.total_issues``;
  - no file was errored or degraded;
  - it checked at least as many files as reveal/ has Python files: an ignore rule that covers the source gives the
    document of a clean scan, exit 0 and 0 issues.

Exit: 0 at or under the baseline, 1 over it or when the scan cannot be trusted.
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASELINE = REPO / '.github' / 'b006_baseline.txt'
COMPLETE_EXITS = (0, 1)


def verdict(returncode, stdout, baseline, sources):
    """(ok, message) for one run of ``reveal check reveal --select B006 --format json`` over *sources* Python files."""
    if returncode not in COMPLETE_EXITS:
        return False, f'reveal check exited {returncode}: the scan failed or was incomplete, so its count is not a count'
    try:
        summary = json.loads(stdout)['summary']
        count, checked = int(summary['total_issues']), int(summary['files_checked'])
    except (ValueError, KeyError, TypeError) as error:
        return False, f'reveal check printed no usable JSON summary ({type(error).__name__})'
    lost = {key: summary.get(key) for key in ('files_errored', 'files_degraded') if summary.get(key)}
    if lost:
        return False, f'the scan lost files ({lost}), so {count} is not the whole count'
    if not 0 < sources <= checked:
        return False, f'the scan checked {checked} files, fewer than all of the {sources} Python files in reveal/'
    if count > baseline:
        return False, f'B006 count increased ({baseline} -> {count}): a new silent broad-exception handler was introduced'
    note = '' if count == baseline else f'; update {BASELINE.relative_to(REPO)} to {count} to lock in the improvement'
    return True, f'B006 issues: {count} (baseline: {baseline}){note}'


def main():
    baseline = int(BASELINE.read_text(encoding='utf-8').strip())
    run = subprocess.run([sys.executable, '-m', 'reveal', 'check', 'reveal', '--select=B006', '--format=json'],
                         cwd=REPO, capture_output=True, text=True, encoding='utf-8')
    ok, message = verdict(run.returncode, run.stdout, baseline, sum(1 for _ in (REPO / 'reveal').rglob('*.py')))
    print(message, file=sys.stdout if ok else sys.stderr)
    if not ok and run.stderr.strip():
        print(f'reveal said:\n{run.stderr.strip()}', file=sys.stderr)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
