"""Why an answer failed, as its ``meta.errors`` entries: one code for one fact on every noun (BACK-3558).

``results.note_completeness`` calls ``note_errors`` where each transport finishes an answer, knowing its execution facts;
the two writers of a JSON document, ``json_utils.json_answer`` and ``subcommand_json``, complete, through ``attach_invocation_warnings``, an answer that no facts reached (an adapter
outside the declared nouns, a file outline whose grammar is missing). Both only fill what is missing: an owner that knows
more, as ``help://`` knows a name that matches nothing, writes its own entry.
"""

import posixpath
from typing import Any, Dict, List, Sequence

ANALYSIS = 'analysis'
INVALID_REQUEST = 'invalid_request'

# The one warning type for a file the parser read only through error recovery: its tree has
# syntax the grammar could not read, so what survived may be incomplete (COMMAND_MODEL
# 'Degraded input', BACK-2664). Every noun spells it this way; a file never parsed at all
# is ``analysis_failed`` instead.
PARSE_RECOVERED = 'parse_recovered'

# The warning types that mean required evidence is missing, so the answer is incomplete
# (exit 3). One list for every noun (BACK-2664); a type a noun never emits costs nothing.
LOST_EVIDENCE: frozenset = frozenset({
    'analysis_failed', 'analysis_incomplete', PARSE_RECOVERED, 'worker_lost', 'scan_capped',
    'check_rules_failed', 'file_measurement_failed',
})

# Of those, and the two a scanner names its files in, the ones that mean an input was not read or not analyzed. Not a
# recovered parse (the file was read) and not a cap (nothing failed): an answer they leave incomplete has no failure to
# name. ``analysis_incomplete`` counts when it names folders (``_lost_input``). A new loss type is a failure by default.
_FAILED_READS = (LOST_EVIDENCE - {PARSE_RECOVERED, 'scan_capped', 'analysis_incomplete'}) | {'unparsed_files', 'unreadable_files'}


def _lost_input(entry: Dict[str, Any]) -> bool:
    """Whether a warning, or the entry that restates it, is about a file or a folder that could not be read."""
    return entry.get('type') in _FAILED_READS or entry.get('type') == 'analysis_incomplete' and entry.get('unit') == 'directories'


def fails_whole_answer(errors: Any) -> bool:
    """Whether *errors* hold a failed analysis of the answer itself: not of one ``file``, and not a restated warning. A
    scan's owner records so that nothing could be analyzed (COMMAND_MODEL 'Total loss')."""
    return any(isinstance(entry, dict) and entry.get('code') == ANALYSIS and not entry.get('file') and not _lost_input(entry)
               for entry in errors or ())


def restates_warning(entry: Dict[str, Any]) -> bool:
    """Whether a ``meta.errors`` *entry* is a loss warning's own sentence, which text has printed as the warning."""
    return entry.get('code') == ANALYSIS and _lost_input(entry)


def _error_text(error: Any) -> str:
    """An answer's ``error`` as one sentence (a missing grammar's is an object with a ``message``)."""
    return str(error.get('message') or error) if isinstance(error, dict) else str(error)


def _loss_entries(warnings: Any) -> List[Dict[str, Any]]:
    """One ``analysis`` entry per warning about a file or a folder that could not be read, in the warning's words."""
    return [{'code': ANALYSIS, 'type': warning['type'], **({'unit': warning['unit']} if 'unit' in warning else {}),
             'message': warning.get('message') or warning['type']}
            for warning in warnings or () if isinstance(warning, dict) and _lost_input(warning)]


def _tells(entry: Dict[str, Any], warning: Dict[str, Any]) -> bool:
    """Whether *entry* restates *warning*: the same kind of loss in its words, which an owner may have put a side's name
    before (``head: ``) and ``note_completeness`` a clause."""
    said, words = str(entry.get('message') or ''), str(warning.get('message') or warning['type'])
    return bool(said) and (entry.get('type'), entry.get('unit')) == (warning['type'], warning.get('unit')) \
        and (words in said or said in words)


def _untold(warnings: Any, present: List[Dict[str, Any]], source: str) -> List[Dict[str, Any]]:
    """The *warnings* about a file or a folder that no *present* ``analysis`` entry tells: each of its paths, as written or
    under *source* (the answer's target), has an entry of its own, one restates it, or one says the whole answer failed."""
    told = [entry for entry in present if entry.get('code') == ANALYSIS]
    if fails_whole_answer(told):
        return []
    named = {entry.get('file') for entry in told}

    def is_told(warning: Dict[str, Any]) -> bool:
        paths = [str(failure.get('path')) for failure in warning.get('failures') or ()]
        alone = bool(paths) and all(named & {path, posixpath.normpath(posixpath.join(source, path))} for path in paths)
        return alone or any(_tells(entry, warning) for entry in told)
    return [warning for warning in warnings or () if isinstance(warning, dict) and _lost_input(warning) and not is_told(warning)]


def note_errors(result: Dict[str, Any], *, invalid_request: bool = False, lost: bool = False) -> None:
    """Add to *result* the ``meta.errors`` entries it lacks: with *lost*, the inputs its warnings say could not be read;
    else its ``error``. *lost* is the owner's: the same warning can be about an optional input of a complete answer. An
    invalid request names only itself."""
    raw = result.get('meta')
    meta: Dict[str, Any] = {'warnings': [], **raw} if isinstance(raw, dict) else {'warnings': []}
    present = [entry for entry in meta.get('errors') or () if isinstance(entry, dict)]
    missing: List[Dict[str, Any]] = []
    if lost and not invalid_request:
        missing = _loss_entries(_untold(meta['warnings'], present, str(result.get('source') or '')))
    if result.get('error') and not present and not missing:
        missing = [{'code': INVALID_REQUEST if invalid_request else ANALYSIS, 'message': _error_text(result['error'])}]
    if missing:
        result['meta'] = {**meta, 'errors': [*(meta.get('errors') or ()), *missing]}


def with_errors(result: Any, *, recorded: Sequence[Any] = ()) -> Any:
    """*result* with its ``error`` coded in ``meta.errors``, and each loss the invocation *recorded* beside it (a file of
    a list that could not be read). The same object when nothing is missing, never mutated."""
    if not isinstance(result, dict):
        return result
    lost = bool(_loss_entries(recorded))
    if not lost and (not result.get('error') or (result.get('meta') or {}).get('errors')):
        return result
    completed = dict(result)
    note_errors(completed, lost=lost)
    return completed
