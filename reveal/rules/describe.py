"""One rule's explanation as data: ``--explain CODE`` and ``help://rules/CODE`` print this record."""
from typing import Any, Dict, Optional


def describe_rule(rule_code: str) -> Optional[Dict[str, Any]]:
    """The registered rule *rule_code* as a plain record, or None when no rule has that code."""
    from . import RuleRegistry
    from .coverage import derive_verified_languages
    rule = RuleRegistry.get_rule(rule_code)
    if not rule:
        return None
    category = rule.category
    return {
        'code': rule.code,
        'message': rule.message,
        'category': category if isinstance(category, str) else (category.value if category else 'unknown'),
        'severity': rule.severity.value,
        'file_patterns': list(rule.file_patterns),
        'uri_patterns': list(rule.uri_patterns or []),
        # get_rule returns the rule class, and derive_* reads class attributes off it.
        'verified_languages': list(derive_verified_languages(rule) or []),
        'version': rule.version,
        'enabled': bool(rule.enabled),
        'thresholds': dict(getattr(rule, 'thresholds', {}) or {}),
        'description': rule.__doc__ or 'No description available.',
        'compliant_example': getattr(rule, 'compliant_example', '') or '',
    }
