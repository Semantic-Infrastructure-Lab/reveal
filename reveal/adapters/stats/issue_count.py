"""The issue count that stats:// and hotspots print (BACK-1884).

One shared definition: the count is the findings of the file-local rules only
(``RuleScope.FILE``). A rule that reads other files, a project-wide index or the network
answers differently when a scan cap, a sibling file or the project root changes, so it would
give one file two counts; those rules run under ``reveal check``. The result says so:
``meta.issue_count`` names the counting rule, the rule set (count, stable id and codes) and
any rule that declares no scope, and the text footer repeats it.
"""
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

# The rule registry is imported inside the functions that read it: queries.py takes the
# constants below at import time, and the registry loads every rule module.

COUNTING_RULE = 'file-local rules only'
COUNT_FIELD = 'local_check_issues'

# Field names that were renamed; the old spelling in a filter or ?sort= still works and says so.
DEPRECATED_FIELDS = {'quality.check_issues': f'quality.{COUNT_FIELD}',
                     'quality.long_functions': 'quality.long_functions_count',  # the lists are in issues (BACK-3390)
                     'quality.deep_nesting': 'quality.deep_nesting_count'}
# The penalty key in stats-quality.yaml, renamed the same way.
DEPRECATED_PENALTY_KEY = 'check_issues'


def ignored_codes() -> List[str]:
    """The rules ``check_file`` is told to skip: everything that does not declare FILE."""
    from ...rules import RuleRegistry, RuleScope
    return RuleRegistry.codes_outside_scope(RuleScope.FILE)


def issue_count_basis(path: Path) -> Dict[str, Any]:
    """What the count counts: the rule, the field, and the rule set with a stable id. The set is what the config of *path*
    runs; for a directory without its overrides, which hold for some files only (BACK-3259)."""
    from ...config import FileConfig, RevealConfig, config_for_file
    from ...rules import RuleRegistry, RuleScope
    if path.is_file():
        in_effect = config_for_file(path)
    else:
        config = RevealConfig.get(path)
        in_effect = FileConfig(config._config, path, config)
    codes = RuleRegistry.codes_in_scope(RuleScope.FILE, in_effect)
    basis: Dict[str, Any] = {
        'rule': COUNTING_RULE,
        'field': COUNT_FIELD,
        'rule_count': len(codes),
        'rule_set_id': hashlib.sha256(','.join(codes).encode('utf-8')).hexdigest()[:8],
        'rules': codes,
    }
    undeclared = RuleRegistry.codes_in_scope(None, in_effect)
    if undeclared:
        basis['undeclared'] = undeclared
    return basis


def note_issue_count_basis(result: Any, path: Path) -> None:
    """Record the counting rule for *path* in ``result['meta']['issue_count']`` (not on a failed result)."""
    if result.get('error'):
        return
    result.setdefault('meta', {})['issue_count'] = issue_count_basis(path)


def issue_count_line(result: Any) -> Optional[str]:
    """The one-line text footer for a result that carries ``meta.issue_count``."""
    basis = (result.get('meta') or {}).get('issue_count')
    if not basis:
        return None
    return (f"Issue count ({basis['field']}): {basis['rule']} -- {basis['rule_count']} rules, "
            f"set {basis['rule_set_id']}; cross-file rules run under reveal check")


def renamed_field(field: Optional[str]) -> Optional[str]:
    """The current name of a renamed filter or sort field, or None when it was not renamed."""
    return DEPRECATED_FIELDS.get(field) if field else None
