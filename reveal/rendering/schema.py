"""Text and grep bodies for schema-validation batches."""


def validation_outcome(row: dict) -> str:
    """``valid``, ``invalid``, or ``error`` for a file that was not validated in full, from its entry."""
    if row.get('status'):
        return 'error'
    return 'invalid' if row['total'] else 'valid'


def schema_batch_text(result: dict, format: str = 'text', rules_missing: bool = False) -> str:
    """One block per file. *rules_missing*: a rule module did not load, so no file was validated by all its rules."""
    if result.get('error'):
        return ''  # the shared emission boundary reports the failed result
    lines = []
    for row in result['results']:
        path = row['file']
        outcome = validation_outcome(row)
        if outcome == 'error':
            why = row['detail'] if row.get('status') == 'error' else 'Validation incomplete: parse or rule failure'
            lines.append(f'{path}: Error: {why}')
        elif format != 'grep':
            clean = 'No findings in the checked population; scan incomplete' if rules_missing else 'No issues found'
            verdict = clean if outcome == 'valid' else f"Found {row['total']} issue(s)"
            lines.append(f"{path}: {verdict}")
        for error in row.get('rule_errors', []):
            lines.append(f"  Rule {error['rule']} failed: {error['error']}")
        for detection in row['detections']:
            lines.append(f"{path}:{detection['line']}:{detection['column']}:"
                         f"{detection['rule_code']}:{detection['message']}")
            if format != 'grep' and detection.get('suggestion'):
                lines.append(f"  {detection['suggestion']}")
    return '\n'.join(lines)
