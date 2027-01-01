"""Text and grep bodies for schema-validation batches."""
import sys

from ..utils.grep_rows import one_line


def validation_outcome(row: dict) -> str:
    """``valid``, ``invalid``, or ``error`` for a file that was not validated in full, from its entry."""
    if row.get('status'):
        return 'error'
    return 'invalid' if row['total'] else 'valid'


def schema_batch_text(result: dict, format: str = 'text', rules_missing: bool = False) -> str:
    """One block per file. *rules_missing*: a rule module did not load, so no file was validated by all its rules.
    For grep the body is the findings' rows alone, and what was lost is said on stderr."""
    if result.get('error'):
        return ''  # the shared emission boundary reports the failed result
    lines: list = []
    lost: list = [] if format == 'grep' else lines
    for row in result['results']:
        path = row['file']
        outcome = validation_outcome(row)
        if outcome == 'error':
            why = row['detail'] if row.get('status') == 'error' else 'Validation incomplete: parse or rule failure'
            lost.append(f'{path}: Error: {why}')
        elif format != 'grep':
            clean = 'No findings in the checked population; scan incomplete' if rules_missing else 'No issues found'
            verdict = clean if outcome == 'valid' else f"Found {row['total']} issue(s)"
            lines.append(f"{path}: {verdict}")
        for error in row.get('rule_errors', []):
            lost.append(f"  Rule {error['rule']} failed: {error['error']}")
        for detection in row['detections']:
            lines.append(f"{path}:{detection['line']}:{detection['column']}:"
                         f"{detection['rule_code']}:{one_line(detection['message'])}")
            if format != 'grep' and detection.get('suggestion'):
                lines.append(f"  {detection['suggestion']}")
    if format == 'grep' and lost:
        print('\n'.join(lost), file=sys.stderr)
    return '\n'.join(lines)
