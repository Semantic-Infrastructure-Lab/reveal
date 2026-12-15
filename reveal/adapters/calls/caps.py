"""How many rows a callers or callees answer keeps under --limit (BACK-2986)."""
from typing import Any, Dict, List

from ...utils.results import LIMIT_HINT, cap_grouped_rows, cap_list, grouped_rows, truncations_of

# The rows of a callers answer (levels[].callers) and of a callee walk (levels[].callees): a cap counts these, not the
# levels that hold them.
ROW_KEYS = {'levels': ('callers', 'callees')}


def cap_rows(result: Dict[str, Any], limit: int) -> None:
    """Keep the first *limit* rows of *result*: callers or walk edges from the nearest level out, and callees
    definitions. The answer's totals still count every row."""
    if isinstance(result.get('levels'), list):
        cap_grouped_rows(result, 'levels', ROW_KEYS['levels'], limit, LIMIT_HINT)
        _drop_unreached_definitions(result)
    cap_list(result, 'matches', limit, LIMIT_HINT, label='definitions')


def _drop_unreached_definitions(result: Dict[str, Any]) -> None:
    """A capped walk lists the definitions its kept edges reach, and its roots. A callers answer's
    ``definitions`` are the name's own sites, which no cap touches."""
    if result.get('type') == 'calls_callees' and row_cuts(result) and isinstance(result.get('definitions'), list):
        edges = grouped_rows(result['levels'], ROW_KEYS['levels'])
        reached = {(edge.get('callee_file'), edge.get('callee_def_line'), edge.get('callee')) for edge in edges}
        result['definitions'] = [d for d in result['definitions']
                                 if d['level'] == 0 or (d['file'], d['line'], d['name']) in reached]


def row_cuts(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The cuts of the answer's callers or walk edges."""
    return [entry for entry in truncations_of(result) if entry['field'] in ROW_KEYS['levels']]
