"""Rules as data: a row of ``--rules`` and ``help://rules``, and one rule's explanation (``--explain CODE``, ``help://rules/CODE``)."""
from typing import TYPE_CHECKING, Any, Dict, Optional, Type

if TYPE_CHECKING:
    from .base import BaseRule


def rule_row(rule: Type['BaseRule']) -> Dict[str, Any]:
    """The rule class *rule* as a row of the rule listing."""
    from .coverage import derive_verified_languages
    category = rule.category
    return {
        'code': rule.code,
        'message': rule.message,
        # A plain string for a prefix outside RulePrefix (cli/scaffold/rule.py:_get_category_value).
        'category': category if isinstance(category, str) else (category.value if category else 'unknown'),
        'severity': rule.severity.value,
        'file_patterns': rule.file_patterns,
        'uri_patterns': rule.uri_patterns,
        'version': rule.version,
        'enabled': rule.enabled,
        'internal': rule.internal,
        'verified_languages': derive_verified_languages(rule),
    }


def describe_rule(rule_code: str) -> Optional[Dict[str, Any]]:
    """The registered rule *rule_code* as a plain record, or None when no rule has that code."""
    from . import RuleRegistry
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
        'thresholds': dict(getattr(rule, 'thresholds', {}) or {}),
        'description': rule.__doc__ or 'No description available.',
        'compliant_example': getattr(rule, 'compliant_example', '') or '',
    }
