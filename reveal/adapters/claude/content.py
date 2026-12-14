"""Acquisition receipts for cross-session content decisions, before display cuts."""
from typing import Any, Dict
from ...utils.results import AnalysisCompleteness, note_warning, result_execution_facts
from .analysis.records import TranscriptRecords, valid_record_proof
from ...utils.jsonl_records import SOURCE_ABSENT

# How far a session's records were consumed: to the end, to the first match, none because a byte scan
# proved a required term absent (BACK-2918), or cut short by a failure.
_COMPLETE_DECISIONS = ('exhausted', 'matched-prefix', SOURCE_ABSENT)


def degraded(source):
    return bool(source['failed_records'] or source['recovered_records'] or source['failures']
                or source['decision'] not in _COMPLETE_DECISIONS)


class ContentScans:
    """One receipt per required session. The answer lists the degraded receipts and counts the rest by
    decision; `--detail full` lists every receipt (BACK-2927: a no-match search over ~9k sessions carried
    ~3 MB of one-line receipts saying "not read: term absent")."""

    def __init__(self, candidates, *, every_source: bool = False):
        self.candidates = candidates
        self.every_source = every_source
        self.reads: list[TranscriptRecords] = []

    def attach(self, result: Dict[str, Any]) -> Dict[str, Any]:
        sources = [read.receipt() for read in self.reads]
        decisions = _decision_counts(sources)
        proof = {
            'candidate_sessions': self.candidates, 'scanned_sessions': len(sources),
            'degraded_sessions': sum(degraded(s) for s in sources),
            'usable_sessions': sum(bool(s['analyzed_records']) or not degraded(s) for s in sources),
            'count_rule': 'Required sessions after declared date scope (none for an empty search term); nonblank records consumed until first content match or EOF, file tracking consuming all records; none when a byte scan of the file proved a required term absent (decision source-absent)',
            'decisions': dict(sorted(decisions.items())),
            'sources_listed': 'all' if self.every_source else 'degraded',
            'sources': sources if self.every_source else [s for s in sources if degraded(s)],
        }
        if self.every_source:
            result['full'] = True  # the answer the full detail level asked for (controls.detail_requirement_error)
        result.setdefault('meta', {})['session_content'] = proof
        if proof['degraded_sessions'] or proof['candidate_sessions'] != proof['scanned_sessions']:
            note_warning(result, {'type': 'analysis_incomplete', 'code': 'analysis_incomplete',
                                  'field': 'session_content',
                                  'message': 'Required session content was lost or repaired. Decisions: JSON meta.session_content.'})
        return result


def content_execution_facts(result):
    meta = result.get('meta', {})
    catalog, content = meta.get('session_catalog', {}), meta.get('session_content', {})
    loss = (catalog.get('failed_entries') or catalog.get('discovery_failures')
            or content.get('degraded_sessions') or content.get('candidate_sessions') != content.get('scanned_sessions'))
    state = AnalysisCompleteness.COMPLETE
    if loss:
        state = AnalysisCompleteness.INCOMPLETE if content.get('usable_sessions') else AnalysisCompleteness.FAILED
    return result_execution_facts(result, completeness=state)


def content_requirement_error(adapter, result, prior_facts):
    from copy import deepcopy
    from .catalog import catalog_proof_error
    error = catalog_proof_error(adapter, result, prior_facts)
    if error:
        return error
    proof = result.get('meta', {}).get('session_content')
    error = _content_proof_error(proof)
    if error:
        return error
    if prior_facts is None:
        adapter._content_proof = deepcopy(proof)
    if proof != adapter._content_proof:
        return 'Claude presentation cannot change content scan decisions'
    return _match_count_error(result)


def _content_proof_error(proof):
    error = _proof_shape_error(proof)
    if error:
        return error
    sources = proof['sources']
    if proof['candidate_sessions'] != proof['scanned_sessions'] or proof['scanned_sessions'] != sum(proof['decisions'].values()):
        return 'Claude content scan count disagrees with required sessions'
    if not all(_valid_source(s) for s in sources):
        return 'Claude content record decisions are inconsistent'
    lost = [s for s in sources if degraded(s)]
    if _listing_error(proof, sources, lost):
        return 'Claude content receipts disagree with decision counts'
    if proof['degraded_sessions'] != len(lost):
        return 'Claude content loss count disagrees with source decisions'
    # A receipt left out is not degraded, so it is usable; a listed degraded one is usable if it read records.
    usable = proof['scanned_sessions'] - len(lost) + sum(bool(s['analyzed_records']) for s in lost)
    if proof['usable_sessions'] != usable:
        return 'Claude content usable count disagrees with source decisions'
    return None


def _proof_shape_error(proof):
    if not isinstance(proof, dict) or not isinstance(proof.get('sources'), list):
        return 'Claude content answer missing scan decisions'
    keys = ('candidate_sessions', 'scanned_sessions', 'degraded_sessions', 'usable_sessions')
    if not all(type(proof.get(k)) is int and proof[k] >= 0 for k in keys):
        return 'Claude content answer missing nonnegative scan counts'
    decisions = proof.get('decisions')
    if (not isinstance(decisions, dict) or proof.get('sources_listed') not in ('all', 'degraded')
            or not all(type(n) is int and n > 0 for n in decisions.values())):
        return 'Claude content answer missing decision counts'
    return None


def _listing_error(proof, sources, lost) -> bool:
    """`all` lists one receipt per counted session; `degraded` lists exactly the degraded ones, each
    within its decision's count (BACK-2927)."""
    listed = _decision_counts(sources)
    if proof['sources_listed'] == 'all':
        return bool(len(sources) != proof['scanned_sessions'] or listed != proof['decisions'])
    return bool(len(lost) != len(sources) or any(n > proof['decisions'].get(d, 0) for d, n in listed.items()))


def _decision_counts(sources):
    counts: Dict[str, int] = {}
    for source in sources:
        counts[source['decision']] = counts.get(source['decision'], 0) + 1
    return counts


def _valid_source(source):
    return (valid_record_proof(source) and type(source.get('recovered_records')) is int
            and 0 <= source['recovered_records'] <= source['candidate_records']
            and isinstance(source.get('failures'), list)
            and isinstance(source.get('source'), str)
            and source.get('decision') in (*_COMPLETE_DECISIONS, 'interrupted')
            and (source['decision'] != SOURCE_ABSENT or source['candidate_records'] == 0))


def _match_count_error(result):
    from ...utils.observations import has_truncation_receipt
    field = 'matches' if result.get('type') == 'claude_cross_session_search' else 'sessions'
    rows, count = result.get(field), result.get('match_count')
    if not isinstance(rows, list) or type(count) is not int or count < 0:
        return 'Claude content answer missing observations and count'
    if count != len(rows) and not has_truncation_receipt(result, (field,), len(rows), count):
        return 'Claude content count disagrees with display observations'
    return None
