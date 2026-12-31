"""Result building utilities for Output Contract v1.x compliance.

This module provides utilities for building standardized result dictionaries
that comply with the reveal Output Contract specification versions 1.0 and 1.1.

The ResultBuilder class eliminates ~200 lines of duplicate result construction
code across 15+ adapters by centralizing the common patterns:
- contract_version field
- type field
- source/source_type fields
- meta dict (v1.1)
- error handling

Usage:
    # Basic result
    result = ResultBuilder.create(
        result_type='metrics_summary',
        source=Path('/path/to/dir'),
        data={'summary': {...}, 'files': [...]}
    )

    # Result with metadata (v1.1)
    result = ResultBuilder.create(
        result_type='ast_query',
        source=Path('/path/to/file.py'),
        data={'functions': [...]},
        contract_version='1.1',
        parse_mode='tree_sitter_full',
        confidence=0.95
    )

    # Error result
    result = ResultBuilder.create_error(
        result_type='metrics_summary',
        source=Path('/path/to/dir'),
        error='Directory not found'
    )

An error result is a failure wherever it is rendered: ``outcome_of`` reads it, and the URI
router exits nonzero for it. An adapter returns the error; it does not exit. A cut list is
recorded with ``note_truncation``, and the router prints it; a renderer does not.
"""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePath
from typing import Dict, Any, Optional, List, Literal, Mapping, Sequence, Tuple, Union

from reveal.reveal_types import CONTRACT_VERSION, ErrorEntry, RevealMeta, RevealResult, WarningEntry
from reveal.utils.answer_errors import note_errors


_CONTRACT_FIELDS: frozenset = frozenset(
    {'contract_version', 'type', 'source', 'source_type', 'meta', 'scope'}
)

Outcome = Literal['ok', 'truncated', 'not_applicable', 'failed']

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


def lost_evidence(warnings: Any) -> bool:
    """True when *warnings* (an answer's ``meta.warnings``) name any missing required evidence."""
    return any(isinstance(w, dict) and w.get('type') in LOST_EVIDENCE for w in warnings or ())

# How to see what a cut left out, by what cut it. An adapter names the cause; the
# URI router prints the message once (cli/routing/uri._emit_result).
_TRUNCATION_HINTS = {
    'limit': 'raise --limit N or page with --offset N',
    'auto_cap': 'add filters, or set --limit N',
    'max_items': 'raise --max-items',
    'display_cap': 'use --all for everything, or --max-items N',
    'sample': 'choose others with --head/--tail/--range',
}


def outcome_of(result: Any) -> Outcome:
    """What a result says happened: the one definition the router turns into an exit code.

    - ``failed``: a top-level ``error`` is set (``ResultBuilder.create_error`` and the
      hand-built ``{'error': ...}`` dicts alike). The query did not produce its answer.
    - ``not_applicable``: ``applicable`` is False (BACK-1210). The query ran and does not
      apply to this target; that is a recorded answer, not a failure.
    - ``truncated``: a list in the answer was cut (``note_truncation``). The answer is
      correct but incomplete. It exits 0, and the router prints what was left out.
    - ``ok``: anything else, including an empty answer.

    Only the top-level key counts. ``meta.errors`` holds per-file problems inside an
    answer that was still produced (parse failures in ast/contracts/surface/patches), and
    a nested ``error`` belongs to one item of a list, not to the result (BACK-1059).
    """
    if not isinstance(result, dict):
        return 'ok'
    if result.get('error'):
        return 'failed'
    if result.get('applicable') is False:
        return 'not_applicable'
    if truncations_of(result):
        return 'truncated'
    return 'ok'


class AnalysisCompleteness(Enum):
    """Required analysis evidence, supplied by an operation's analysis owner."""

    COMPLETE = 'complete'
    INCOMPLETE = 'incomplete'
    FAILED = 'failed'
    NOT_APPLICABLE = 'not_applicable'
    NOT_STARTED = 'not_started'


class FailureCause(Enum):
    """Semantic causes; exception classes or when a failure occurred do not decide."""

    INVALID_REQUEST = 'invalid_request'
    ANALYSIS = 'analysis'
    OUTPUT = 'output'


@dataclass(frozen=True)
class ExecutionFacts:
    """Opt-in execution evidence, independent of presentation and legacy outcomes.

    Completeness is mandatory: an absent error or an empty answer cannot establish
    it. Findings are adverse facts selected by the domain owner, never a generic
    nonempty-list predicate. Optional exclusions and harmless warnings need no
    failure fact. Delivery closure alone is not a required output failure.
    """

    completeness: AnalysisCompleteness
    findings: bool = False
    failures: frozenset[FailureCause] = frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.completeness, AnalysisCompleteness):
            raise TypeError('completeness must be AnalysisCompleteness')
        if type(self.findings) is not bool:
            raise TypeError('findings must be an owner-supplied boolean')
        failures = frozenset(self.failures)
        if any(not isinstance(cause, FailureCause) for cause in failures):
            raise TypeError('failures must contain FailureCause values')
        object.__setattr__(self, 'failures', failures)


class NavSourceFailure(SystemExit):
    """Authored nav source/selection failure carrying its shell exit (D6: 2 invalid selection, 3 unread source)."""

    def __init__(self, exit_code: int, *, execution_facts: 'ExecutionFacts',
                 public_diagnostic: str) -> None:
        if type(exit_code) is not int:
            raise TypeError('exit_code must be an integer')
        if not isinstance(execution_facts, ExecutionFacts):
            raise TypeError('execution_facts must be ExecutionFacts')
        if (execution_facts.completeness not in (AnalysisCompleteness.FAILED, AnalysisCompleteness.NOT_STARTED)
                or not execution_facts.failures
                or not execution_facts.failures <= {FailureCause.INVALID_REQUEST, FailureCause.ANALYSIS}):
            raise ValueError('NavSourceFailure requires failed source/selection execution facts')
        if not isinstance(public_diagnostic, str):
            raise TypeError('public_diagnostic must be a string')
        if not public_diagnostic.strip():
            raise ValueError('public_diagnostic must not be empty')
        super().__init__(exit_code)
        self.execution_facts = execution_facts
        self.public_diagnostic = public_diagnostic


def failure_execution_facts(cause: FailureCause) -> ExecutionFacts:
    """Record a returned or caught failure after its owner classifies its cause.

    A ValueError may describe invalid parameters or a failed content parser; the
    caller must select the cause. Usage rejection and output failure do not by
    themselves assert that analysis ran. Merge independent analysis evidence.
    """
    completeness = (AnalysisCompleteness.FAILED if cause is FailureCause.ANALYSIS
                    else AnalysisCompleteness.NOT_STARTED)
    return ExecutionFacts(completeness, failures=frozenset({cause}))


def result_execution_facts(result: Any, *, completeness: AnalysisCompleteness,
                           failure_cause: FailureCause = FailureCause.ANALYSIS,
                           findings: bool = False) -> ExecutionFacts:
    """Combine owner completeness with a returned answer's explicit outcome.

    Per-file errors, recovered parses and scan caps require the domain owner's
    completeness evidence. Warnings and presentation cuts are not reclassified.
    A malformed required answer is an analysis failure, not empty success.
    """
    facts = ExecutionFacts(completeness, findings=findings)
    if not isinstance(result, dict):
        return ExecutionFacts(AnalysisCompleteness.FAILED, findings=findings,
                              failures=frozenset({FailureCause.ANALYSIS}))
    outcome = outcome_of(result)
    if outcome == 'failed':
        failure = failure_execution_facts(failure_cause)
        state = failure.completeness if failure_cause is FailureCause.ANALYSIS else completeness
        return ExecutionFacts(state, findings=findings, failures=failure.failures)
    if outcome == 'not_applicable' and completeness is AnalysisCompleteness.COMPLETE:
        return ExecutionFacts(AnalysisCompleteness.NOT_APPLICABLE, findings=findings)
    return facts


def merge_execution_facts(*facts: ExecutionFacts) -> ExecutionFacts:
    """Aggregate semantic evidence before mapping it to any shell code."""
    if not facts:
        raise ValueError('aggregation requires explicit execution evidence')
    if len(facts) > 1 and any(item.completeness is AnalysisCompleteness.NOT_STARTED
                              and not item.failures for item in facts):
        raise ValueError('cannot aggregate unclassified, unattempted analysis')
    states = {item.completeness for item in facts}
    # Full failure and partial success stay distinct even though both map to 3.
    for state in (AnalysisCompleteness.FAILED, AnalysisCompleteness.INCOMPLETE,
                  AnalysisCompleteness.COMPLETE, AnalysisCompleteness.NOT_APPLICABLE,
                  AnalysisCompleteness.NOT_STARTED):
        if state in states:
            return ExecutionFacts(
                state, findings=any(item.findings for item in facts),
                failures=frozenset(cause for item in facts for cause in item.failures))
    raise ValueError('aggregation has no recognized completeness evidence')


# The findings gates the shared exit owner evaluates; commands declare which of them they support.
FINDINGS_GATES = ('none', 'findings')


def requested_fail_on(args: Any) -> Literal['none', 'findings']:
    """The findings gate a check or review run asked for; omission is its declared default, findings."""
    return getattr(args, 'fail_on', None) or 'findings'


def execution_failed(facts: ExecutionFacts) -> bool:
    """Whether a host that returns answers instead of exiting (MCP, the Python API) reports a failure, not a result:
    an invalid request, a failed or unstarted analysis, or a failed output. An incomplete answer and findings are
    results that say so in themselves (COMMAND_MODEL "Transports")."""
    return (facts.completeness in (AnalysisCompleteness.FAILED, AnalysisCompleteness.NOT_STARTED)
            or FailureCause.OUTPUT in facts.failures or FailureCause.INVALID_REQUEST in facts.failures)


def execution_exit_code(facts: ExecutionFacts, *, fail_on: Literal['none', 'findings'] = 'none',
                        legacy_scan_override: bool = False) -> int:
    """Map opt-in D6 evidence; existing routers and outcome_of retain their policy.

    Required output failure always survives the existing check scan override.
    Only the legacy check caller may enable that temporary override: new ``none``
    suppresses findings alone. Closed stdout alone adds no failure; independent
    analysis, output, usage and findings facts still determine the verdict.
    """
    if fail_on not in FINDINGS_GATES:
        raise ValueError('unsupported findings gate')
    if FailureCause.OUTPUT in facts.failures:
        return 3
    if facts.completeness is AnalysisCompleteness.NOT_STARTED and not facts.failures:
        return 3
    analysis_failed = (FailureCause.ANALYSIS in facts.failures or facts.completeness in
                       (AnalysisCompleteness.INCOMPLETE, AnalysisCompleteness.FAILED))
    if analysis_failed and not legacy_scan_override:
        return 3
    if FailureCause.INVALID_REQUEST in facts.failures:
        return 2
    if legacy_scan_override:
        return 0
    return int(fail_on == 'findings' and facts.findings)


def note_truncation(result: Any, field: str, shown: int, total: int,
                    cause: str, hint: Optional[str] = None, exact: bool = True,
                    label: Optional[str] = None) -> None:
    """Record that ``result[field]`` holds ``shown`` of ``total`` items (BACK-1059).

    This is the one way to say a list was cut. It writes one ``meta.warnings`` entry per
    field: ``{'type': 'truncated', 'field', 'shown', 'total', 'exact', 'cause', 'message'}``.
    Before
    it, truncation was spelled six ways (a ``truncated`` or ``auto_capped`` meta warning,
    a top-level ``warnings`` list, ``meta.budget``, ``pagination``, a ``warning``
    string), and text renderers that didn't know a given spelling showed a cut list as
    complete.

    A second cut of the same field updates its entry: the adapter's own ``?limit``, then
    the router's ``--max-items``, is one disclosure of the smaller ``shown`` against the
    larger ``total``. Nothing is recorded when nothing was cut. ``cause`` stays the cut that
    set ``shown`` (the binding one); a merged entry adds ``causes``, every cut once with the
    binding one first, and its message names each cut's hint in that order (BACK-2653).

    ``exact=False``: the reader stopped once it had enough, so ``total`` is a lower bound
    (BACK-1547). git:// walks history until it holds one commit past ``?limit``; it knows
    more exist, not how many, and says "showing 50 of 51+". When two cuts of one field
    merge, the larger total wins, and on a tie the exact one does.

    ``label`` names the list in reader terms for the message when ``field`` is an internal key
    path (``meta.warnings.0.files``); the entry keeps ``field`` for JSON consumers (BACK-2537).
    """
    if shown >= total:
        return
    meta = result.get('meta')
    if not isinstance(meta, dict):
        meta = result['meta'] = {}
    if not isinstance(meta.get('warnings'), list):
        meta['warnings'] = []
    entry = next((w for w in meta['warnings']
                  if w.get('type') == 'truncated' and w.get('field') == field), None)
    hint_text = _TRUNCATION_HINTS.get(cause, '') if hint is None else hint
    label = label or (entry or {}).get('label')
    if entry is None:
        entry = {'type': 'truncated', 'field': field}
        meta['warnings'].append(entry)
    else:
        shown, cause, hint_text = _merge_cut(entry, label or field, shown, cause, hint_text)
        total, exact = max((total, exact), (entry['total'], entry.get('exact', True)))
    if label:
        entry['label'] = label
    entry.update(shown=shown, total=total, exact=exact, cause=cause,
                 message=_truncation_message(label or field, shown, total, hint_text, exact))


def _merge_cut(entry: Dict[str, Any], name: str, shown: int, cause: str, hint: str) -> Tuple[int, str, str]:
    """``(shown, cause, hint)`` once a second cut joins *entry*: the binding cut (the smaller
    ``shown``; on a tie the earlier) stays the cause and leads ``causes`` and the hints."""
    prior_causes = entry.get('causes') or [entry['cause']]
    prior_hint = _hint_of(entry, name)
    if shown < entry['shown']:
        causes, hints = [cause, *prior_causes], [hint, prior_hint]
    else:
        shown, causes, hints = entry['shown'], [*prior_causes, cause], [prior_hint, hint]
    entry['causes'] = list(dict.fromkeys(causes))
    return shown, entry['causes'][0], '; '.join(dict.fromkeys(h for h in hints if h))


def _hint_of(entry: Dict[str, Any], name: str) -> str:
    """The hint *entry*'s message carries after its "showing N of M" prefix ('' when none)."""
    prefix = _truncation_message(name, entry['shown'], entry['total'], '', entry.get('exact', True))
    message = str(entry.get('message', ''))
    return message[len(prefix) + len(' — '):] if message.startswith(prefix + ' — ') else ''


def restate_shown_counts(result: Any, paths: Sequence[str], shown: int) -> None:
    """Set each count at the dotted *paths* of *result* to *shown*, the rows a cut left (BACK-2653).

    A noun's own "rows shown" count (``population.displayed_files``) is computed before the router
    cuts its list, so it read 11 beside 2 rows. Only an integer already at the path is set: a path
    another mode of the noun does not produce stays absent.
    """
    for path in paths:
        holder, key = dotted_holder(result, path)
        if holder is not None and type(holder.get(key)) is int:
            holder[key] = shown


def cap_list(result: Any, field: str, limit: int, hint: str, label: Optional[str] = None, cause: str = 'limit') -> None:
    """Keep the first *limit* rows of the list at the (dotted) *field* and record the cut (BACK-2947): the one way an
    adapter applies ``--limit N`` to a list it has already built. Counts beside the list stay the uncut ones, except on
    a page (``{'rows', 'returned', 'total'}``, overview's map sections): it states its own total, and its ``returned``
    is the rows it now holds (BACK-2669)."""
    holder, key = dotted_holder(result, field)
    rows = holder.get(key) if holder is not None else None
    if holder is None or not isinstance(rows, list) or len(rows) <= limit:
        return
    holder[key] = rows[:limit]
    total = len(rows)
    if key == 'rows' and type(holder.get('returned')) is int and type(holder.get('total')) is int:
        holder['returned'], total = limit, holder['total']
    note_truncation(result, field, limit, total, cause, hint=hint, label=label)


def cap_grouped_rows(result: Any, field: str, keys: Sequence[str], limit: int, hint: str, cause: str = 'limit') -> None:
    """``cap_list`` for a list of row groups (calls' levels): the first *limit* rows, whatever group holds them. The cut
    is named for the key that holds the rows, as an xlsx search names its sheets' matches."""
    groups = result.get(field)
    rows = grouped_rows(groups or (), keys)
    if len(rows) > limit:
        named = next(key for group in groups for key in keys if key in group)
        result[field] = regroup_rows(groups, keys, rows[:limit])
        note_truncation(result, named, limit, len(rows), cause, hint=hint)


# The rows of one list a text view prints when the request names no cap (BACK-2988).
TEXT_ROWS = 100
LIMIT_HINT = '--limit N sets the cap, --limit 0 shows all'


def text_view(result: Any, caps: Mapping[str, int], row_keys: Mapping[str, Sequence[str]],
              cause: str = 'auto_cap') -> Any:
    """A copy of *result* holding at most ``caps[field]`` rows of each list, each cut recorded: what the text sink prints
    when the request named no cap, or ``--max-items N`` (*cause* ``max_items``, BACK-2689). *result* itself, which JSON
    prints, keeps every row."""
    hint = _TRUNCATION_HINTS['max_items'] if cause == 'max_items' else LIMIT_HINT
    meta = result.get('meta') or {}
    view = {**result, 'meta': {**meta, 'warnings': list(meta.get('warnings') or ())}}
    for field, cap in caps.items():
        holder = view
        for step in field.split('.')[:-1]:  # copy the dicts above the list: the cut replaces a key in the last of them
            if not isinstance(holder.get(step), dict):
                break
            holder[step] = dict(holder[step])
            holder = holder[step]
        if field in row_keys:
            cap_grouped_rows(view, field, row_keys[field], cap, hint, cause)
        else:
            cap_list(view, field, cap, hint, cause=cause)
    return view


def uncut_total(result: Any, field: str) -> int:
    """How many rows the list at *field* held before any cut: what a header counts."""
    cut = next((entry['total'] for entry in truncations_of(result) if entry.get('field') == field), None)
    if cut is not None:
        return int(cut)
    holder, key = dotted_holder(result, field)
    return len((holder or {}).get(key) or ())


def grouped_rows(groups: Sequence[Any], keys: Sequence[str]) -> List[Any]:
    """The rows of a list of row groups, in order: each group holds its rows under one of *keys* (BACK-2986)."""
    return [row for group in groups if isinstance(group, dict) for key in keys for row in group.get(key) or ()]


def regroup_rows(groups: Sequence[Any], keys: Sequence[str], kept: Sequence[Any]) -> List[Any]:
    """*groups* holding only *kept*, the first rows of ``grouped_rows``; a group left with none is dropped."""
    remaining, out = list(kept), []
    for group in groups:
        rows = {}
        for key in keys:
            if isinstance(group, dict) and group.get(key):
                rows[key], remaining = remaining[:len(group[key])], remaining[len(group[key]):]
        if any(rows.values()):
            out.append({**group, **rows})
    return out


def dotted_holder(result: Any, path: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """The dict that holds the last key of the dotted *path* in *result*, and that key (BACK-2667).

    ``'commits.recent'`` names ``result['commits']['recent']``; a name without a dot is a top-level
    key. The holder is ``None`` when a step is missing or not a dict, so another view's shape reads
    as absent. The key need not be present in the holder: the caller decides what to read or set.
    """
    *parents, key = path.split('.')
    holder = result
    for part in parents:
        holder = holder.get(part) if isinstance(holder, dict) else None
    return (holder if isinstance(holder, dict) else None), key


def relabel_truncations(result: Any, field: str, hint: str) -> None:
    """Restate a composed child's cuts as the parent's (``ResourceAdapter.compose``).

    overview:// shows ast://'s ``results`` as its ``complex_functions``, cut by its own
    ``?top=N``; the child's "results ... raise --limit N" names a list and a knob the
    parent's reader doesn't have.
    """
    for entry in truncations_of(result):
        entry['field'] = field
        entry['message'] = _truncation_message(field, entry['shown'], entry['total'], hint,
                                               entry.get('exact', True))


def _truncation_message(field: str, shown: int, total: int, hint: str,
                        exact: bool = True) -> str:
    of = f'{total}' if exact else f'{total}+'
    return f'{field}: showing {shown} of {of}' + (f' — {hint}' if hint else '')


def slice_items(items: list, head: Optional[int] = None, tail: Optional[int] = None,
                range_: Optional[tuple] = None) -> list:
    """``--head``/``--tail``/``--range`` on one list; ``range_`` is 1-indexed and inclusive."""
    if head:
        return items[:head]
    if tail:
        return items[-tail:]
    if range_:
        start, end = range_
        return items[max(start - 1, 0):end]
    return items


def slice_structure(structure: Any, head: Optional[int] = None, tail: Optional[int] = None,
                    range_: Optional[tuple] = None, fields: Optional[tuple] = None,
                    default_head: Optional[int] = None) -> List[str]:
    """Cut a file's structure for ``--head``/``--tail``/``--range``, once, and disclose it.

    File mode's one slicer (BACK-1548). Each analyzer used to slice its own lists, eleven
    through ``_apply_semantic_slice`` and five by hand, and none could record the cut:
    ``reveal f.py --head 2`` returned 2 of 12 functions as the whole list, and seven
    analyzers accepted the flag and dropped it. Every list in ``fields`` is cut
    independently (``--head 5`` is the first 5 functions and the first 5 classes). With
    ``fields=None`` that is every top-level list, except ``meta`` and ``_``-prefixed keys.

    ``default_head`` is an analyzer's sample size when no flag is given (csv's 5 rows,
    jsonl's 10 records), disclosed the same way. Returns the fields present, cut or not;
    none means the flag had nothing to apply to.
    """
    if not isinstance(structure, dict):
        return []
    cause = 'head' if head else 'tail' if tail else 'range' if range_ else None
    if cause is None:
        if not default_head:
            return []
        head, cause = default_head, 'sample'
    names = fields if fields is not None else [
        k for k in structure if not k.startswith('_') and k != 'meta']
    present = [k for k in names if isinstance(structure.get(k), list)]
    for field in present:
        total = len(structure[field])
        structure[field] = slice_items(structure[field], head, tail, range_)
        note_truncation(structure, field, len(structure[field]), total, cause)
    return present


def echo_source(result: Any, spelling: Union[str, Path, None]) -> None:
    """Report a result's ``source`` the way whoever asked for it named the target (BACK-1366).

    Adapters that resolve their target reported ``source`` as the absolute path, so
    ``stats://proj`` said ``/home/<user>/.../proj`` where ``ast://proj`` says ``proj``. Each
    place that hands a result back to the one who named the resource calls this: the URI
    router, ``ResourceAdapter.compose`` for a sibling's nested result, and the subcommand
    emitter. A ``source`` that isn't the target or under it is left alone: for a resource
    that isn't a path (``claude://sessions``) it names something else.
    """
    from reveal.utils.path_utils import as_spelled

    source = result.get('source') if isinstance(result, dict) else None
    if not (isinstance(source, str) and spelling and Path(source).is_absolute()):
        return
    try:
        target, found = Path(spelling).expanduser().resolve(), Path(source).resolve()
    except (OSError, RuntimeError):
        return
    if found == target or target in found.parents:
        result['source'] = as_spelled(source, spelling)


def valid_warning_entry(entry: Any) -> bool:
    """Warnings name their kind; code and other descriptive fields stay optional."""
    return isinstance(entry, dict) and isinstance(entry.get('type'), str) and bool(entry['type'])


def valid_error_entry(entry: Any) -> bool:
    """Preserve errors' existing contract without requiring a warning kind."""
    return isinstance(entry, dict) and ('type' not in entry or isinstance(entry['type'], str))


def _validate_diagnostic_entries(entries: Any, kind: str) -> None:
    valid = valid_warning_entry if kind == 'warnings' else valid_error_entry
    if not isinstance(entries, list) or not all(valid(entry) for entry in entries):
        requirement = 'a nonempty string type' if kind == 'warnings' else 'an optional string type'
        raise ValueError(f'{kind} must be a list of diagnostic dicts with {requirement}')


def _validate_meta_diagnostics(meta: Dict[str, Any], *, optional: bool = False) -> None:
    for kind in ('warnings', 'errors'):
        if kind in meta and not (optional and meta[kind] is None):
            _validate_diagnostic_entries(meta[kind], kind)


# Caveat types that state what a method never does, true of every answer of its kind: they live in ``meta.known_limits``,
# never ``meta.warnings``, which holds only what happened on this request (COMMAND_MODEL 'Standing limits', BACK-3023).
STANDING_LIMIT_TYPES: frozenset = frozenset({'analysis_limit', 'scope_limit', 'advisory'})


def split_standing_limits(warnings: Sequence[Any]) -> Tuple[List[Any], List[str]]:
    """*warnings* split into (what happened on this request, the standing limits' sentences for ``note_known_limits``)."""
    standing = [w for w in warnings if isinstance(w, dict) and w.get('type') in STANDING_LIMIT_TYPES]
    return ([w for w in warnings if not (isinstance(w, dict) and w.get('type') in STANDING_LIMIT_TYPES)],
            [str(w['message']) for w in standing if w.get('message')])


def note_known_limits(result: Any, limits: Sequence[str], *, analysis_kind: Optional[str] = None) -> Any:
    """Put an answer's standing limits (and the kind of analysis they qualify) in the envelope's ``meta``: the one home
    for them, never a payload ``_meta`` beside it (BACK-2991). Returns *result*."""
    meta = result.get('meta')
    if not isinstance(meta, dict):
        meta = result['meta'] = {}
    if analysis_kind is not None:
        meta['analysis_kind'] = analysis_kind
    meta['known_limits'] = list(limits)
    return result


def note_warning(result: Any, entry: Optional[Dict[str, Any]]) -> None:
    """Add ``entry`` to ``result``'s ``meta.warnings``; None adds nothing, a repeat of the
    same ``type``, ``code`` and ``field`` adds nothing."""
    if entry is None or not isinstance(result, dict):
        return
    _validate_diagnostic_entries([entry], 'warnings')
    meta = result.get('meta')
    if isinstance(meta, dict) and 'warnings' in meta:
        _validate_diagnostic_entries(meta['warnings'], 'warnings')
    if not isinstance(meta, dict):
        meta = result['meta'] = {}
    if not isinstance(meta.get('warnings'), list):
        meta['warnings'] = []
    key = (entry.get('type'), entry.get('code'), entry.get('field'))
    if not any(isinstance(w, dict) and (w.get('type'), w.get('code'), w.get('field')) == key
               for w in meta['warnings']):
        meta['warnings'].append(entry)


def loss_completeness(lost: bool, analyzed: int) -> AnalysisCompleteness:
    """The cross-noun total-loss rule (COMMAND_MODEL 'Total loss', Scott 2026-12-16, BACK-2960/3019).

    *lost*: required evidence is missing (a directory not listed, a file not read or parsed, a worker lost).
    *analyzed*: how many required inputs the noun analyzed. A read that found nothing still counts, so the
    outcome never depends on what the code contains. No loss is complete; loss with something analyzed is
    incomplete (the answer is usable and says what is missing); loss with nothing analyzed is failed.
    """
    if not lost:
        return AnalysisCompleteness.COMPLETE
    return AnalysisCompleteness.INCOMPLETE if analyzed > 0 else AnalysisCompleteness.FAILED


NOTHING_ANALYZED = 'Required analysis failed: no required input could be analyzed'


def lost_evidence_messages(result: Any) -> List[str]:
    """The authored ``message`` of each distinct lost-evidence warning (``LOST_EVIDENCE``) on *result*. These name
    paths and the class of each cause, never an exception's text (``failure_message``, ``PathFailure``)."""
    return list(dict.fromkeys(w['message'] for w in _meta_warnings_of(result, LOST_EVIDENCE) if w.get('message')))


def lost_evidence_text(result: Any) -> Optional[str]:
    """reveal's own sentence for the evidence an answer lost: ``lost_evidence_messages`` joined with ``'; '``; None
    when there is none."""
    return '; '.join(lost_evidence_messages(result)) or None


def note_completeness(result: Any, facts: Optional[ExecutionFacts]) -> None:
    """Say in the answer itself what its required analysis came to (COMMAND_MODEL 'Transports' and 'Total loss').

    The exit code is the CLI's only other carrier, and MCP, file sinks and batches have none, so the
    answer itself says it:

    - incomplete (built from partial input, exit 3): one ``analysis_incomplete`` warning (BACK-2650). An
      owner's own ``analysis_incomplete`` entry (directory loss) is kept and its message is made to say
      so, instead of adding a second entry.
    - failed (required loss and nothing analyzed, exit 3): the contract's failed outcome, a top-level
      ``error`` (OUTPUT_CONTRACT 'Outcomes'), unless the owner wrote one. The lost-evidence warnings keep
      the detail, so text prints it once; ``analysis_failure_text`` joins both for MCP and the Python API
      (BACK-3020).
    - either, or an invalid request: why, as coded ``meta.errors`` entries (``answer_errors``, BACK-3558).
    """
    if facts is None or not isinstance(result, dict):
        return
    _note_loss(result, facts)
    note_errors(result, invalid_request=FailureCause.INVALID_REQUEST in facts.failures,
                lost=facts.completeness is not AnalysisCompleteness.COMPLETE)


def _note_loss(result: Dict[str, Any], facts: ExecutionFacts) -> None:
    """The ``error`` or the ``analysis_incomplete`` warning ``note_completeness`` promises."""
    if facts.completeness is AnalysisCompleteness.FAILED and FailureCause.OUTPUT not in facts.failures:
        # One short sentence: the lost evidence's own warnings, printed once beside it, say what was lost.
        if not result.get('error'):
            result['error'] = NOTHING_ANALYZED
        return
    if facts.completeness is not AnalysisCompleteness.INCOMPLETE:
        return
    meta = result.get('meta')
    warnings = meta.get('warnings') if isinstance(meta, dict) else None
    existing = next((w for w in warnings or [] if isinstance(w, dict) and w.get('type') == 'analysis_incomplete'), None)
    if existing is None:
        note_warning(result, {'type': 'analysis_incomplete',
                              'message': 'Required analysis is incomplete; usable evidence follows.'})
    elif 'incomplete' not in str(existing.get('message', '')).lower():
        existing['message'] = 'Required analysis is incomplete; ' + str(existing.get('message', ''))


def _meta_warnings_of(result: Any, kinds: frozenset) -> List[Dict[str, Any]]:
    meta = result.get('meta') if isinstance(result, dict) else None
    warnings = meta.get('warnings') if isinstance(meta, dict) else None
    return [w for w in warnings or [] if isinstance(w, dict) and w.get('type') in kinds]


def analysis_failure_text(result: Any) -> Optional[str]:
    """reveal's own sentence for an answer whose analysis failed: the authored ``message`` of each ``analysis_failed``
    warning on *result* (it names the files and the class of each cause, never a parser's text), joined with ``'; '``;
    else, for a total-loss answer (its ``error`` is the shared ``NOTHING_ANALYZED``), that sentence followed by the
    lost-evidence warnings' own messages
    (``lost_evidence_text``). Never the answer's raw ``error``: a producer's own text can be private. None when it has
    neither. One text for every host that returns a failure instead of exiting: the Python API's
    ``AnalysisFailedError`` and MCP's tool error for the same answer (BACK-2786, BACK-3020)."""
    failed = [w['message'] for w in _meta_warnings_of(result, frozenset({'analysis_failed'})) if w.get('message')]
    if failed:
        return '; '.join(failed)
    # Only the shared failed sentence: an owner's own ``error`` may quote an exception's text, so it stays private.
    lost = lost_evidence_text(result) if isinstance(result, dict) and result.get('error') == NOTHING_ANALYZED else None
    return f'{NOTHING_ANALYZED}; {lost}' if lost else None


def truncations_of(result: Any) -> List[Dict[str, Any]]:
    """The lists a result says were cut: its ``truncated`` meta warnings (``note_truncation``)."""
    return _meta_warnings_of(result, frozenset({'truncated'}))


# What ?sort=/?limit= did to the answer that the answer itself can't show. The output
# seam prints these once after the render; renderers leave them alone (warning_render).
# 'sort_mixed': the values don't all compare, so the rows are sorted kind by kind; 'sort_failed': none has an order, so
# the rows are not sorted (BACK-3445, BACK-3517).
RESULT_CONTROL_WARNINGS = frozenset({'truncated', 'unknown_sort_field', 'sort_failed', 'sort_mixed'})


def result_control_notes_of(result: Any) -> List[Dict[str, Any]]:
    """A result's cut lists and ignored sort fields, in the order they were recorded."""
    return _meta_warnings_of(result, RESULT_CONTROL_WARNINGS)


def _complete_current_meta(result: Dict[str, Any], contract_version: str) -> None:
    """Current envelopes always name both diagnostic collections."""
    if contract_version == CONTRACT_VERSION:
        metadata = result.setdefault('meta', {})
        metadata.setdefault('warnings', [])
        metadata.setdefault('errors', [])


def _element_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Rebase cut pointers without mutating analyzer-owned span metadata."""
    copied = dict(meta)
    if 'warnings' in copied:
        copied['warnings'] = [
            {**entry, 'field': 'content', 'label': entry.get('label', 'source')}
            if entry.get('type') == 'truncated' and entry.get('field') == 'source'
            else dict(entry) for entry in copied['warnings']]
    return copied


class ResultBuilder:
    """Build Output Contract v1.x compliant results."""

    @staticmethod
    def create(
        result_type: str,
        source: Union[str, Path],
        data: Optional[Dict[str, Any]] = None,
        contract_version: str = CONTRACT_VERSION,
        source_type: Optional[str] = None,
        parse_mode: Optional[str] = None,
        confidence: Optional[float] = None,
        warnings: Optional[List[WarningEntry]] = None,
        errors: Optional[List[ErrorEntry]] = None,
        scope: Optional[Dict[str, Any]] = None,
        meta: Optional[Dict[str, Any]] = None,
        **extra_fields
    ) -> RevealResult:
        """Build standard Output Contract v1.x result dictionary.

        Args:
            result_type: Type identifier (e.g., 'metrics_summary', 'ast_query')
            source: Source path (file or directory)
            data: Adapter-specific data fields; envelope field collisions raise ValueError.
            contract_version: Contract version; the current one unless named. '1.0' promises no meta,
                and trust metadata upgrades it to the current contract instead of silently dropping it.
            source_type: Explicit source-type override. When ``None`` (default)
                it is auto-detected as ``'directory'`` / ``'file'`` from whether
                ``source`` is a real directory. Adapters whose ``source`` is not
                a plain filesystem path (e.g. git's ``path@ref`` sources, or a
                non-filesystem value like ``'repository'`` / ``'network'``) must
                pass this explicitly — auto-detection would mislabel them.
            parse_mode: Parse mode for v1.1 meta (tree_sitter_full, regex, etc.)
            confidence: Confidence score 0.0-1.0 for v1.1 meta
            warnings: Warning list for v1.1 meta
            errors: Error list for v1.1 meta
            scope: Explicit scope envelope field.
            meta: Existing metadata block; cannot be combined with trust metadata arguments.
            **extra_fields: Additional fields to include in result

        Returns:
            Dict with contract_version, type, source, source_type, and data

        Example:
            >>> result = ResultBuilder.create(
            ...     result_type='metrics_summary',
            ...     source=Path('/src'),
            ...     data={'summary': {'total_files': 10}, 'files': []},
            ... )
            >>> result['contract_version']
            '1.1'
            >>> result['type']
            'metrics_summary'
        """
        if data and _CONTRACT_FIELDS & data.keys():
            raise ValueError(f'data collides with contract fields: {sorted(_CONTRACT_FIELDS & data.keys())}')
        _validate_meta_diagnostics({'warnings': warnings, 'errors': errors}, optional=True)
        # Supplying trust metadata opts into the contract that can carry it.
        if contract_version == '1.0' and any([parse_mode, confidence is not None, warnings, errors]):
            contract_version = CONTRACT_VERSION
        source_path = Path(source) if isinstance(source, str) else source

        # Explicit override wins; otherwise auto-detect directory vs file.
        # Auto-detection only sees real filesystem paths — adapters with
        # synthetic sources (git's `path@ref`, 'repository', 'network', ...)
        # must pass source_type explicitly or they'd be mislabeled 'file'.
        resolved_source_type = source_type if source_type is not None else (
            'directory' if source_path.is_dir() else 'file'
        )

        # Build base result
        result: Dict[str, Any] = {
            'contract_version': contract_version,
            'type': result_type,
            'source': _source_text(source),
            'source_type': resolved_source_type,
        }

        if scope is not None:
            result['scope'] = scope
        if meta is not None:
            if any([parse_mode, confidence is not None, warnings, errors]):
                raise ValueError('meta cannot be combined with trust metadata arguments')
            _validate_meta_diagnostics(meta)
            result['meta'] = dict(meta)

        # Add v1.1 meta if metadata provided
        if contract_version == CONTRACT_VERSION and any([parse_mode, confidence is not None, warnings, errors]):
            result['meta'] = ResultBuilder.create_meta(
                parse_mode=parse_mode,
                confidence=confidence,
                warnings=warnings,
                errors=errors
            )

        # Add adapter-specific data
        if data:
            result.update(data)

        # Add extra fields — guard against overwriting contract fields
        if extra_fields:
            collision = _CONTRACT_FIELDS & extra_fields.keys()
            if collision:
                raise ValueError(
                    f"extra_fields collides with contract fields: {sorted(collision)}"
                )
            result.update(extra_fields)

        _complete_current_meta(result, contract_version)

        return result

    @staticmethod
    def element(result: Dict[str, Any], source: Union[str, Path]) -> RevealResult:
        """Put extracted code in content; source identifies the file (BACK-2601).

        Analyzer extraction records remain internal source spans. Public CLI/API/MCP
        consumers use this boundary without changing those records or text rendering.
        """
        data = dict(result)
        already_enveloped = 'contract_version' in data and 'source_type' in data
        body = data.pop('source', None)
        if body is not None and not already_enveloped:
            data['content'] = body
        if isinstance(data.get('sections'), list):
            data['sections'] = [
                {**{key: value for key, value in span.items() if key != 'source'},
                 'content': span['source']} if 'source' in span else dict(span)
                for span in data['sections']
            ]
        result_type = data.pop('type', 'code_element')
        data.pop('contract_version', None)
        data.pop('source_type', None)
        meta = _element_meta(data.pop('meta', {}))
        scope = data.pop('scope', None)
        return ResultBuilder.create(result_type, source, data=data,
                                    contract_version=CONTRACT_VERSION, source_type='file',
                                    meta=meta, scope=scope)

    @staticmethod
    def create_error(
        result_type: str,
        source: Union[str, Path],
        error: str,
        contract_version: str = CONTRACT_VERSION,
        source_type: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
        **extra_fields
    ) -> RevealResult:
        """Build error result dictionary.

        Args:
            result_type: Type identifier
            source: Source path
            error: Error message
            contract_version: Contract version
            source_type: As in ``create``; by default guessed from the filesystem, which
                calls anything that isn't a directory a 'file' (reveal://analyzer included)
            **extra_fields: Additional fields

        Returns:
            Dict with error field

        Example:
            >>> result = ResultBuilder.create_error(
            ...     result_type='metrics_summary',
            ...     source='/missing',
            ...     error='Directory not found'
            ... )
            >>> result['error']
            'Directory not found'
        """
        return ResultBuilder.create(result_type, source, contract_version=contract_version,
                                    source_type=source_type, meta=meta,
                                    data={'error': error}, **extra_fields)

    @staticmethod
    def create_meta(
        parse_mode: Optional[str] = None,
        confidence: Optional[float] = None,
        warnings: Optional[List[WarningEntry]] = None,
        errors: Optional[List[ErrorEntry]] = None
    ) -> RevealMeta:
        """Create Output Contract v1.1 meta dict with trust metadata.

        For adapters that use parsing (tree-sitter, regex, heuristics) to provide
        quality/confidence information to AI agents.

        Args:
            parse_mode: How parsing was performed
                - "tree_sitter_full" - Complete AST parsing (high confidence)
                - "tree_sitter_partial" - Partial AST parsing (some errors)
                - "fallback" - Tree-sitter failed, used fallback
                - "regex" - Regular expression extraction
                - "heuristic" - Pattern-based heuristics
            confidence: Overall confidence (0.0-1.0)
                - 1.0 = Perfect parse
                - 0.95-0.99 = High confidence
                - 0.80-0.94 = Good confidence
                - 0.50-0.79 = Partial results
                - < 0.50 = Low confidence
            warnings: Non-fatal issues
                [{'type': 'parse_warning', 'code': 'W001', 'message': '...', 'file': '...'}]
            errors: Fatal errors with fallback info
                [{'code': 'E002', 'message': '...', 'file': '...', 'fallback': '...'}]

        Returns:
            Meta dict for Output Contract v1.1
        """
        meta: Dict[str, Any] = {}
        _validate_meta_diagnostics({'warnings': warnings, 'errors': errors}, optional=True)

        if parse_mode is not None:
            meta['parse_mode'] = parse_mode

        if confidence is not None:
            # Clamp to [0.0, 1.0]
            meta['confidence'] = max(0.0, min(1.0, confidence))

        if warnings is not None:
            meta['warnings'] = warnings
        else:
            meta['warnings'] = []

        if errors is not None:
            meta['errors'] = errors
        else:
            meta['errors'] = []

        return meta

    # BACK-447: back-compat alias — `create_meta` is the public name now;
    # older internal call sites and tests may still reference `_create_meta`.
    _create_meta = create_meta


# Convenience functions for backward compatibility
def create_result(
    result_type: str,
    source: Union[str, Path],
    data: Optional[Dict[str, Any]] = None,
    **kwargs
) -> RevealResult:
    """Convenience function for ResultBuilder.create().

    See ResultBuilder.create() for full documentation.
    """
    return ResultBuilder.create(result_type, source, data, **kwargs)


def create_error_result(
    result_type: str,
    source: Union[str, Path],
    error: str,
    **kwargs
) -> RevealResult:
    """Convenience function for ResultBuilder.create_error().

    See ResultBuilder.create_error() for full documentation.
    """
    return ResultBuilder.create_error(result_type, source, error, **kwargs)


def create_meta(
    parse_mode: Optional[str] = None,
    confidence: Optional[float] = None,
    warnings: Optional[List[WarningEntry]] = None,
    errors: Optional[List[ErrorEntry]] = None
) -> RevealMeta:
    """Convenience function for ResultBuilder.create_meta().

    See ResultBuilder.create_meta() for full documentation.
    """
    return ResultBuilder.create_meta(parse_mode, confidence, warnings, errors)


def _source_text(source: Union[str, PurePath]) -> str:
    """The envelope's source with '/' on every OS (BACK-2310, BACK-1586).

    A path object goes through as_posix(); a string is kept as given, since
    synthetic sources (``path@ref``, ``network``) are not filesystem paths.
    """
    return source.as_posix() if isinstance(source, PurePath) else str(source)


def add_cli_contract_fields(
    report: Dict[str, Any],
    *,
    result_type: str,
    source: Union[str, Path],
    source_type: str = 'directory',
    contract_version: str = CONTRACT_VERSION,
) -> Dict[str, Any]:
    """Prepend Output Contract envelope fields to a `cli/commands/` JSON report.

    Additive only: inserts contract_version/type/source/source_type ahead of
    the command's existing keys without renaming or nesting anything, so
    existing consumers of a command's --format json output see new keys but
    no moved/removed ones (BACK-906).

    BACK-1178: when *report* already carries a `contract_version` (it came
    straight off an adapter result), that value wins over the `contract_version`
    argument. A subcommand and its `uri://` form render the same adapter
    payload, so they must not disagree about which contract that payload
    conforms to — the argument is only the fallback for reports built by the
    command itself (check/health/review), which have no adapter version.
    """
    data = dict(report)
    version = data.pop('contract_version', contract_version)
    kind = data.pop('type', result_type)
    origin = data.pop('source', source)
    category = data.pop('source_type', source_type)
    meta = data.pop('meta', {})
    scope = data.pop('scope', None)
    return dict(ResultBuilder.create(kind, origin, data=data, contract_version=version,
                                     source_type=category, meta=meta, scope=scope))
