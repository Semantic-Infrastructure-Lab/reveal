"""One rule's explanation as data: ``--explain CODE`` and ``help://rules/CODE`` print this record."""
from typing import Any, Dict, Optional


def describe_rule(rule_code: str) -> Optional[Dict[str, Any]]:
    """The registered rule *rule_code* as a plain record, or None when no rule has that code."""
    from . import RuleRegistry
    from .coverage import rule_row
    from .settings import settings_of
    rule = RuleRegistry.get_rule(rule_code)
    if not rule:
        return None
    row = rule_row(rule)
    del row['internal']
    return {
        **row,
        'file_patterns': list(rule.file_patterns),
        'uri_patterns': list(rule.uri_patterns or []),
        'verified_languages': list(row['verified_languages'] or []),
        'enabled': bool(rule.enabled),
        'thresholds': {name: setting.default for name, setting in settings_of(rule).items()},
        'description': rule.__doc__ or 'No description available.',
        'compliant_example': getattr(rule, 'compliant_example', '') or '',
    }
