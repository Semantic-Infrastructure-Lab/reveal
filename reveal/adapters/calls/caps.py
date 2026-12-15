"""How many rows a callers or callees answer keeps (BACK-2986)."""
from typing import Any, Dict, List, Optional

from ...utils.results import grouped_rows, note_truncation, regroup_rows, truncations_of

# The rows of a callers answer (levels[].callers) and of a callee walk (levels[].callees): --limit and --max-items
# count these, not the levels that hold them.
ROW_KEYS = {'levels': ('callers', 'callees')}

# The rows the text view prints when the request names no cap. JSON and dot keep every row: recall gates and
# scripts read them.
TEXT_ROW_CAP = 100

_CAPPED_TYPES = ('calls_query', 'calls_callees')


def apply_limit(result: Dict[str, Any], limit: Optional[int]) -> None:
    """--limit on a callers or callees answer (0: every row). ``limit`` is carried only where the text view would
    otherwise cut what the request asked to see, so ``--all`` changes nothing on a short answer."""
    if limit is None:
        return
    longest = max(len(grouped_rows(result.get('levels') or (), ROW_KEYS['levels'])), len(result.get('matches') or ()))
    if limit:
        cap_rows(result, limit, 'limit')
    if longest > TEXT_ROW_CAP:
        result['limit'] = limit


def cap_rows(result: Dict[str, Any], cap: int, cause: str) -> None:
    """Keep the first *cap* rows of *result*: callers or walk edges from the nearest level out, and callees
    definitions. The answer's totals still count every row; each cut is a ``note_truncation`` entry."""
    hint = '--limit N sets the cap, --limit 0 shows all'
    levels = result.get('levels')
    if isinstance(levels, list):
        rows = grouped_rows(levels, ROW_KEYS['levels'])
        if len(rows) > cap:
            result['levels'] = regroup_rows(levels, ROW_KEYS['levels'], rows[:cap])
            _drop_unreached_definitions(result, rows[:cap])
            # Named for the rows, not the levels that hold them, as an xlsx search names its sheets' matches.
            note_truncation(result, 'callers' if result.get('type') == 'calls_query' else 'callees', cap, len(rows),
                            cause, hint=hint)
    matches = result.get('matches')
    if isinstance(matches, list) and len(matches) > cap:
        result['matches'] = matches[:cap]
        note_truncation(result, 'matches', cap, len(matches), cause, hint=hint, label='definitions')


def _drop_unreached_definitions(result: Dict[str, Any], edges: List[Dict[str, Any]]) -> None:
    """A capped walk lists the definitions its kept edges reach, and its roots. A callers answer's
    ``definitions`` are the name's own sites, which no cap touches."""
    if result.get('type') == 'calls_callees' and isinstance(result.get('definitions'), list):
        reached = {(edge.get('callee_file'), edge.get('callee_def_line'), edge.get('callee')) for edge in edges}
        result['definitions'] = [d for d in result['definitions']
                                 if d['level'] == 0 or (d['file'], d['line'], d['name']) in reached]


def row_cuts(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The cuts of the answer's own rows; a capped diagnostic list (``meta.warnings.0.files``) is not one."""
    return [entry for entry in truncations_of(result) if entry['field'] in (*ROW_KEYS['levels'], 'matches')]


def text_view(result: Dict[str, Any]) -> Dict[str, Any]:
    """*result* as the text view prints it: itself when the request gave a cap or the router cut it, else a
    copy holding at most ``TEXT_ROW_CAP`` rows."""
    if result.get('type') not in _CAPPED_TYPES or 'limit' in result or row_cuts(result):
        return result
    meta = result.get('meta') or {}
    view = {**result, 'meta': {**meta, 'warnings': list(meta.get('warnings') or ())}}
    cap_rows(view, TEXT_ROW_CAP, 'auto_cap')
    return view


def text_cut_lines(result: Dict[str, Any], view: Dict[str, Any]) -> List[str]:
    """The lines saying what ``text_view`` left out. A cut the answer itself records is the router's to print."""
    if view is result:
        return []
    walked = 'levels' in result  # the tree prints edges, so only their cut is one the reader can see
    return [f"⚠ Truncated {entry['message']}" for entry in row_cuts(view)
            if not (walked and entry['field'] == 'matches')]


def definition_total(result: Dict[str, Any]) -> int:
    """How many definitions matched the name, the ones a cap left out included."""
    totals = [int(entry['total']) for entry in row_cuts(result) if entry['field'] == 'matches']
    return totals[0] if totals else len(result.get('matches') or ())
