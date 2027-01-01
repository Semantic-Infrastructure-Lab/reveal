"""The JSON document of ``reveal check``, built here for a named file, a directory and a list of files."""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .check_caps import CheckCaps
from ..reveal_types import WarningEntry
from ..rules.scan_caches import unread_disclosures
from ..utils.answer_errors import ANALYSIS
from ..utils.results import AnalysisCompleteness, ExecutionFacts, note_completeness, note_warning
from ..utils.severity import check_exit_code, check_gate_count, severity_counts


def check_loss_warnings(recovered: List[str], failed: List[Tuple[str, str]],
                        rules_failed: List[str], unloaded: Optional[List[Dict[str, Any]]] = None
                        ) -> List[Dict[str, Any]]:
    """A check answer's lost-evidence ``meta.warnings`` (COMMAND_MODEL 'Degraded input', BACK-2682): the
    files it read only through parser recovery (``parse_recovered``), the files it could not analyze with
    each cause (``analysis_failed``), the files where a rule raised (``check_rules_failed``) and the rule
    modules that never loaded (*unloaded*, ``RuleRegistry.load_failures()``; ``check_rules_failed`` with
    code ``rule_module_not_loaded``, BACK-2668). Each type is in ``utils.results.LOST_EVIDENCE``, so the
    answer is incomplete (exit 3)."""
    from ..adapters.ast.analysis import (analysis_skipped_warning, check_rules_failed_warning,
                                        recovered_files_warning)
    entries = (
        recovered_files_warning(recovered),
        analysis_skipped_warning(list(failed), consequence="its rules did not run, so its findings are missing"),
        check_rules_failed_warning(rules_failed, "findings from those rules are missing"),
        unloaded_rules_warning(unloaded or []),
    )
    return [dict(entry) for entry in entries if entry is not None]


def unloaded_rules_warning(unloaded: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """One ``check_rules_failed`` warning for configured rule modules that did not load (BACK-2668): their
    rules checked no file, so every file's findings from them are missing. None when all loaded."""
    if not unloaded:
        return None
    paths = sorted(str(entry['path']) for entry in unloaded)
    named = ', '.join(f"{entry['path']} ({entry.get('reason', 'did not load')})"
                      for entry in sorted(unloaded, key=lambda e: str(e['path'])))
    return {
        'type': 'check_rules_failed',
        'code': 'rule_module_not_loaded',
        'count': len(paths),
        'files': paths[:5],
        'failures': [{'path': str(entry['path']), 'cause': 'plugin_load_failed',
                      **({'reason': entry['reason']} if entry.get('reason') else {})}
                     for entry in sorted(unloaded, key=lambda e: str(e['path']))],
        'message': f"{len(paths)} rule module(s) did not load, so their rules checked no file and their "
                   f"findings are missing: {named}",
    }


@dataclass
class CheckedFile:
    """One file's check result with display rows and unfiltered severity counts: the data every
    render of a check is built from (BACK-1534). *status* is ``checks.parse_status``'s."""

    relative: str
    detections: list
    status: dict
    severity_totals: Optional[Dict[str, int]] = None

    @property
    def state(self) -> str:
        return str(self.status.get("status", "ok"))

    @property
    def incomplete(self) -> bool:
        return self.state != "ok" or bool(self.status.get("rule_errors"))

    @property
    def reportable(self) -> bool:
        """Has findings or was not fully checked, so a directory's JSON lists it."""
        return bool(self.detections) or self.incomplete

    @property
    def counts(self) -> Dict[str, int]:
        """Findings per severity, those --severity hides included."""
        return self.severity_totals or severity_counts(self.detections)


def file_entry(
    checked: CheckedFile,
    rendered: list,
    no_snippets: bool = False,
    max_snippet_chars: Optional[int] = None,
) -> dict:
    """The one ``files[]`` entry, for a named file, a directory, a list and a front matter validation (BACK-3495).

    ``total`` counts the findings --severity lists; ``detections`` holds *rendered*, those --max-items left of them; and
    ``severity_counts`` counts every finding. A file that was not fully checked says so in ``status``: ``warning``, its
    findings may be wrong or some are missing; ``error``, it was not checked; ``skipped``. The reason is in ``detail``,
    and in ``rule_errors`` for the rules that raised.
    """
    entry = {
        "file": checked.relative,
        "total": len(checked.detections),
        "detections": [
            {
                "line": d.line,
                "column": d.column,
                "rule_code": d.rule_code,
                "message": d.message,
                "severity": d.severity.value,
                "suggestion": d.suggestion,
                **({} if no_snippets else {
                    "context": (
                        d.context[:max_snippet_chars] + '…'
                        if max_snippet_chars is not None and d.context
                        and len(d.context) > max_snippet_chars
                        else d.context
                    )
                }),
            }
            for d in rendered
        ],
        "severity_counts": checked.counts,
    }
    if checked.incomplete:
        entry["status"] = "warning" if checked.state == "ok" else checked.state  # "ok": only a rule raised
        if checked.status.get("detail"):
            entry["detail"] = checked.status["detail"]
    if checked.status.get("rule_errors"):
        entry["rule_errors"] = checked.status["rule_errors"]
    return entry


@dataclass
class CheckTally:
    """The summary counts, and the inputs to check_exit_code()."""

    total_issues: int = 0
    files_with_issues: int = 0
    files_errored: int = 0
    files_degraded: int = 0
    severity_totals: Dict[str, int] = field(default_factory=lambda: severity_counts([]))
    # The files behind files_errored/files_degraded, for the answer's meta.warnings (BACK-2682).
    recovered: List[str] = field(default_factory=list)
    failed: List[Tuple[str, str]] = field(default_factory=list)
    rules_failed: List[str] = field(default_factory=list)
    # Files skipped on their content, by kind (check_skips): not checked, so not in files_checked.
    skipped: Counter[str] = field(default_factory=Counter)

    def add(self, checked: CheckedFile) -> None:
        if checked.status.get("skip"):
            self.skipped[checked.status["skip"]] += 1
        # A rule that raised left its file only partly checked (exit 3, health FAILED); its status
        # stays "ok" because the analyzer/parse pipeline itself succeeded (BACK-1828).
        if checked.state == "error" or checked.status.get("rule_errors"):
            self.files_errored += 1
        elif checked.state == "warning":
            self.files_degraded += 1
        if checked.state == "error":
            self.failed.append((checked.relative, str(checked.status.get("detail", ""))))
        elif checked.state == "warning" and checked.status.get("reason"):
            self.failed.append((checked.relative, str(checked.status["reason"])))
        elif checked.state == "warning":
            self.recovered.append(checked.relative)
        if checked.status.get("rule_errors"):
            self.rules_failed.append(checked.relative)
        for level, count in checked.counts.items():
            self.severity_totals[level] = self.severity_totals.get(level, 0) + count
        if checked.detections:
            self.total_issues += len(checked.detections)
            self.files_with_issues += 1


def check_report(
    tally: CheckTally,
    files_checked: int,
    caps: CheckCaps,
    file_results: Optional[List[dict]] = None,
    scope: Optional[dict] = None,
    scan_disclosures: Optional[List[str]] = None,
    exit_zero: bool = False,
    scan_incomplete: bool = False,
    fail_on: str = 'findings',
    coverage: Optional[dict] = None,
    rule_load_failures: Optional[List[dict]] = None,
    discovery_loss: Optional[WarningEntry] = None,
    hidden: Optional[Dict[str, Any]] = None,
    scan_budgets: Optional[List[dict]] = None,
    exit_code: Optional[int] = None,
) -> dict:
    """check's result as plain data; the subcommand seam (emit_subcommand_result /
    subcommand_json) adds the Output Contract envelope (BACK-1545).

    Args:
        tally: The summary counts. files_errored are files whose analyzer/parse
            pipeline raised (BACK-1083) — a subset of files_checked that could not
            be checked at all; individual reasons are on each file_results entry's
            "detail". files_degraded parsed via error recovery.
        files_checked: Total files checked
        caps: What the answer was cut with. A --max-items cut is a
            ``note_truncation`` (``meta.warnings``); ``summary.items_truncated``
            stays for compatibility (BACK-1181).
        file_results: The ``files[]`` entries. None for the text report's result,
            whose per-file blocks are printed from _TextReport: it carries the
            summary and the cut the text printed under.
        scope: BACK-884 census of a directory (files discovered/analyzed/skipped by reason, per-language
            capability tier and rule gaps), a top-level key; omitted when not supplied.
        rule_load_failures: ``RuleRegistry.load_failures()``, configured rule modules that did not
            load (BACK-2668); the caller counts them in *scan_incomplete*.
        discovery_loss: the ``analysis_incomplete`` warning naming the directories candidate discovery
            could not list (``traversal_failed_warning``), for ``meta.warnings`` (BACK-3016).
        scan_disclosures: BACK-1051 — one-line skip reasons from any
            scan-capped rule (I002, D005, T006) whose own project/directory-wide
            index build was truncated by a safety ceiling. Distinct from
            files_errored/files_degraded (those are per-file); this is
            rule-wide — e.g. "I002 skipped, tree too large" doesn't map to
            any single file. [] means confirmed complete, not omitted.
        hidden: the run's ``findings_hidden`` warning (``hidden_gate_warning``).
        scan_budgets: what the shared indexes read (``get_scan_budgets``), roots as the user spelled them.
        exit_code: the command's own exit where the scan does not decide it alone (a list with refused lines, a
            front matter validation).
        coverage: BACK-2137 -- per-rule outcomes across the files checked (``CoverageTally.report``):
            which rules ran, were not applicable to some files, or were unavailable. Without it a
            rule that could not run reads exactly like a clean pass.
    """
    gated = check_gate_count(tally.severity_totals, tally.total_issues, fail_on)
    result: dict = {}
    if file_results is not None:
        result["files"] = file_results
    result["summary"] = {
        "files_checked": files_checked,
        "files_with_issues": tally.files_with_issues,
        "files_errored": tally.files_errored,
        "files_degraded": tally.files_degraded,
        "total_issues": tally.total_issues,
        "severity_counts": tally.severity_totals,
        "low_count": tally.severity_totals.get("low", 0),
        "fail_on": fail_on,
        "gated_issues": gated,
        "exit_code": check_exit_code(
            gated, tally.files_errored, tally.files_degraded, exit_zero=exit_zero,
            scan_incomplete=scan_incomplete, fail_on=fail_on) if exit_code is None else exit_code,
        "scan_disclosures": scan_disclosures or [],
        "scan_budgets": scan_budgets or [],
        "items_truncated": caps.truncated,
    }
    if scope is not None:
        result["scope"] = scope
    if coverage is not None:
        result["coverage"] = coverage
    if scan_incomplete:
        # One entry: several rules read the same project, and each disclosure, which text prints, names what it lost.
        rules = sorted({message.partition(':')[0] for message in unread_disclosures(scan_disclosures or [])})
        if rules:
            result['meta'] = {'warnings': [], 'errors': [{
                'code': ANALYSIS, 'type': 'analysis_failed',
                'message': f"Project-wide rules could not read every file or folder they need ({', '.join(rules)}); "
                           'summary.scan_disclosures says which'}]}
    note_losses(result, tally, rule_load_failures, discovery_loss, scan_incomplete)
    note_warning(result, hidden)
    caps.note_items(result)
    return result


def note_losses(result: dict, tally: CheckTally, rule_load_failures: Optional[List[dict]] = None,
                discovery_loss: Optional[WarningEntry] = None, scan_incomplete: bool = False) -> None:
    """Name in *result*'s ``meta.warnings`` what the run lost: the files of *tally* it did not check in full, and
    ``check_report``'s other losses."""
    for entry in check_loss_warnings(tally.recovered, tally.failed, tally.rules_failed, rule_load_failures):
        note_warning(result, entry)
    if discovery_loss:
        note_warning(result, dict(discovery_loss))
    if tally.files_errored or tally.files_degraded or scan_incomplete:
        # The answer says it is incomplete itself, as ast/metrics/imports do: MCP, file sinks and batches have no
        # exit code, and --exit-zero changes only the exit (COMMAND_MODEL 'Transports', BACK-3016). A directory
        # loss above is that warning already; note_completeness keeps it rather than adding a second.
        note_completeness(result, ExecutionFacts(AnalysisCompleteness.INCOMPLETE))
