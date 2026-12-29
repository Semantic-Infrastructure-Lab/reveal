"""reveal health — unified health check across resources."""

import argparse
import sys
from argparse import Namespace
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional
from ..argparsing import AppendListAction
from ..routing.declared import CommandUsageParser, refuse_request
from ...utils.query_control import ScanBudget, BudgetAccounting
from ...utils.results import (AnalysisCompleteness, ExecutionFacts, execution_exit_code, outcome_of,
                              requested_fail_on)
from ..global_flags import add_gitignore_arguments, rule_selection
from ..routing.ledger import complete
from ..routing.subcommand import emit_subcommand_result
from ...utils.env_settings import CONFIG_WARNING
from ...utils.invocation_log import record_warning
from ...utils.nginx_conf import directives, is_balanced, strip_comments
from ...utils.path_utils import failure_of
from ...utils.uri import lower_scheme
from ...utils.request_masking import note_request, request_masking


def create_health_parser() -> argparse.ArgumentParser:
    """Create parser for reveal health subcommand."""
    from reveal.cli.parser import _build_global_options_parser
    from reveal.cli.invocation import exit_codes_text
    parser = CommandUsageParser(
        prog='reveal health',
        parents=[_build_global_options_parser()],
        description='Ops health check across SSL, databases, DNS and nginx (code quality: reveal check).',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  reveal health ssl://example.com      # SSL certificate health\n"
            "  reveal health mysql://prod           # MySQL server health\n"
            "  reveal health domain://example.com   # DNS + registration health\n"
            "  reveal health ssl://a.com mysql://db # several resources, one report\n"
            "  cat hosts.txt | reveal health --stdin --only-failures   # a list of URIs\n"
            "  (code quality: reveal check PATH)\n"
            "\n"
            + exit_codes_text('health') + "\n"
            "A target a check does not apply to is shown but never fails the run.\n"
            "\n"
            "Adapter-specific help:\n"
            "  reveal help://ssl      reveal help://mysql\n"
            "  reveal help://domain   reveal help://nginx\n"
        )
    )
    parser.add_argument(
        'targets',
        nargs='*',
        metavar='TARGET',
        help='Resources to check: ssl://, domain://, mysql:// or sqlite:// URIs, or an nginx .conf file'
    )
    parser.add_argument(
        '--stdin', action='store_true',
        help='Check the targets piped on stdin, one per line (cat hosts.txt | reveal health --stdin): one report and '
             'one exit code for the list. Takes no TARGET.')
    parser.add_argument(
        '--only-failures', action='store_true',
        help='List only the targets that are not healthy; summary still counts every target')
    parser.add_argument(
        '--summary', action='store_true',
        help='Print the counts and the verdict, without a row per target')
    parser.add_argument(
        '--expiring-within', metavar='DAYS',
        help='ssl:// targets: a certificate expiring within DAYS is a finding')
    parser.add_argument(
        '--select',
        type=rule_selection,
        action=AppendListAction,
        metavar='RULES',
        help='Rule categories to check (e.g., B,S,I,C)'
    )
    parser.add_argument(
        '--all',
        action='store_true',
        dest='health_all',
        help='Also check the targets .reveal.yaml lists under health.targets'
    )
    add_gitignore_arguments(parser)
    return parser


def _configured_targets() -> List[str]:
    """``health.targets`` in .reveal.yaml, or []."""
    from reveal.config import get_config
    cfg = get_config(Path('.'))
    cfg.require('health')
    raw: dict = cfg._config
    return list(raw.get('health', {}).get('targets', []) or [])


def _all_targets(named: List[str], args: Namespace) -> List[str]:
    """``--all``: the targets named, then the configured ones, each once. With neither, the request is refused: health checks no
    code path, so it has nothing to check (BACK-2982)."""
    targets = list(dict.fromkeys([*named, *_configured_targets()]))
    if targets:
        return targets
    from ..invocation import RETIREMENTS
    if RETIREMENTS['target:health.code'].stage == 'error':
        refuse_request('health', '.', '--all found no target: name one, or list them under health.targets in '
                                      '.reveal.yaml', args)
    return _detect_targets()


def _detect_targets() -> List[str]:
    """Detect health check targets from context.

    Priority:
    1. `health.targets` in .reveal.yaml (user-configured)
    2. Known source directories (src/, lib/, app/, or a top-level Python package)
    3. Current directory (fallback)
    """
    # 1. Check .reveal.yaml for configured targets under `health.targets`
    health_targets = _configured_targets()
    if health_targets:
        return health_targets

    # 2. Look for common source directories
    _SOURCE_DIRS = ['src', 'lib', 'app']
    for name in _SOURCE_DIRS:
        if Path(name).is_dir():
            return [name]

    # 2b. Top-level Python package (dir with __init__.py, not tests/docs)
    _SKIP = {'tests', 'test', 'docs', 'doc', 'vendor', 'node_modules', '.git'}
    for d in sorted(Path('.').iterdir()):
        if d.is_dir() and d.name not in _SKIP and not d.name.startswith('.'):
            if (d / '__init__.py').exists():
                return [str(d)]

    # 3. Fallback
    return ['.']


# What one target's check established (BACK-2051). A numeric child exit code does not say which:
# a child exiting 2 may carry a real domain verdict (an expired certificate) or may have crashed.
#   healthy        completed, nothing adverse
#   finding        completed with a negative domain verdict (violations, failing checks)
#   not_applicable the check does not apply to this target
#   unavailable    the target could not be reached or read
#   incomplete     usable but partial or capped evidence
#   failed         the check could not produce its answer
HEALTH_VERDICTS = ('healthy', 'finding', 'not_applicable', 'unavailable', 'incomplete', 'failed')

# A producer that names no verdict gets one from its legacy outcome; an unknown outcome is never clean.
_OUTCOME_VERDICTS = {'not_applicable': 'not_applicable', 'partial': 'incomplete',
                     'skipped': 'incomplete', 'failed': 'failed'}


@dataclass(frozen=True)
class HealthResult:
    """One target's status and source accounting, carried to both output formats."""
    exit_code: int
    summary: str
    outcome: str = 'ok'
    scan_budget: Optional[dict] = None
    verdict: Optional[str] = None

    def __post_init__(self) -> None:
        if self.verdict is None:
            derived = ('finding' if self.exit_code else 'healthy') if self.outcome == 'ok' \
                else _OUTCOME_VERDICTS.get(self.outcome, 'failed')
            object.__setattr__(self, 'verdict', derived)
        elif self.verdict not in HEALTH_VERDICTS:
            raise ValueError(f'unknown health verdict: {self.verdict}')


def run_health(args: Namespace) -> None:
    """Run unified health check across all specified targets."""
    with request_masking((), late=True):  # --stdin and --all read targets the command line does not hold
        _run_health(args)


def _run_health(args: Namespace) -> None:
    targets = _requested_targets(args)

    results = []
    checked = []

    from ..invocation import RetiredSpellingError, retirement_note
    from ..routing.declared import note_uri_target
    code_targets = [t for t in targets if _is_code_target(t)]
    for path in code_targets:
        if _is_sqlite_file(path):  # check, which the refusal below names, reads no database (BACK-3153)
            refuse_request('health', path, f'{path} is a SQLite database: use `reveal health sqlite://{path}`', args)
    if code_targets:
        try:
            retirement_note('target:health.code')
        except RetiredSpellingError as exc:  # name the code path given, not <path> (BACK-2971)
            raise exc.naming(code_targets[0]) from None
    # A retired URI spelling (metrics://, BACK-2955) is refused here, where the target is
    # read; the child that answers it says so in its own meta, which is not a fact about the target.
    for target in targets:
        if '://' in target:
            note_uri_target(target)

    for target in targets:
        try:
            result = _check_target(target, args)
        except Exception as exc:  # boundary-ok: broad-except -- one target's failure becomes a failed HealthResult (exit 2, 'error: ...') in the summary; it must not end the other targets
            # Visible via the 'summary' field appended to results below.
            result = HealthResult(2, f"error: {exc}", "failed")
        # The entry's exit_code is this target's own under health's contract, never the child's legacy code; how bad a
        # finding is (the child's warning or failure) is its severity (BACK-3051).
        results.append({'target': target, **asdict(result), 'severity': _severity(result),
                        'exit_code': _overall_exit([result], requested_fail_on(args))})
        checked.append(result)
    overall_exit = _overall_exit(checked, requested_fail_on(args))
    counts = {verdict: sum(1 for r in results if r['verdict'] == verdict) for verdict in HEALTH_VERDICTS}
    shown = _shown_rows(results, args)

    # 'runtime': a report of live state across targets of any kind; OUTPUT_CONTRACT's enum has no 'multi' (BACK-2979).
    # summary counts every target, so a row --only-failures or --summary leaves out is still disclosed.
    emit_subcommand_result({'results': shown, 'summary': counts, 'overall_exit': overall_exit}, args,
                           name='health', source=','.join(targets), source_type='runtime',
                           render=lambda report: _render_results(results, shown, counts))

    complete(args)  # the exit code is the result: the flag ledger still reports
    sys.exit(overall_exit)


# Verdicts that mean the requested check did not complete (D6: required analysis failed or is incomplete).
_LOST_VERDICTS = ('unavailable', 'incomplete', 'failed')


def _severity(result: HealthResult) -> Optional[str]:
    """How bad a target's adverse result is, from the child check's legacy code: ``warning`` (1) or ``failure`` (2 or
    more); None for a clean one. The text verdict (WARN or FAIL) and each row's icon read it."""
    if not result.exit_code:
        return None
    return 'failure' if result.exit_code >= 2 else 'warning'


def _requested_targets(args: Namespace) -> List[str]:
    """The targets this run checks: named, piped (--stdin) or listed in .reveal.yaml (--all). None at all, or
    --expiring-within with no ssl:// target to read it, is refused (exit 2)."""
    targets: List[str] = _stdin_targets(args) if getattr(args, 'stdin', False) else args.targets
    if getattr(args, 'health_all', False):
        targets = _all_targets(targets, args)
    elif not targets:
        refuse_request('health', '.', 'name a target: reveal health ssl://example.com, mysql://host, sqlite://app.db or '
                                      'an nginx .conf file; --stdin reads a list; --all checks the ones .reveal.yaml '
                                      'lists', args)
    targets = [lower_scheme(target) for target in targets]
    for target in targets:
        note_request(target)
    if getattr(args, 'expiring_within', None) and not any(t.startswith('ssl://') for t in targets):
        refuse_request('health', targets[0], '--expiring-within is read by ssl:// targets, and none was given', args)
    return targets


def _stdin_targets(args: Namespace) -> List[str]:
    """``reveal health --stdin``: the targets piped in, one per line; blank lines and ``#`` comments are skipped
    (BACK-3049, as ``reveal check --stdin`` reads paths). The list is the request, so a TARGET or --all beside it is
    refused."""
    for dest, spelling in (('targets', 'a TARGET'), ('health_all', '--all')):
        if getattr(args, dest, None):
            refuse_request('health', '.', f'--stdin checks the targets piped in, so {spelling} would be ignored: '
                                          'give one of them', args)
    lines = (line.strip() for line in sys.stdin)
    return [line for line in lines if line and not line.startswith('#')]


def _shown_rows(results: List[dict], args: Namespace) -> List[dict]:
    """The rows the answer lists: none for --summary, the targets that are not healthy for --only-failures, else
    every one."""
    if getattr(args, 'summary', False):
        return []
    if getattr(args, 'only_failures', False):
        return [r for r in results if r['verdict'] != 'healthy']
    return results


def _overall_exit(results: List[HealthResult], fail_on) -> int:
    """The process code from the targets' verdicts (BACK-2051, D6), never the maximum of their
    legacy severity codes: 3 when any check was lost, else 1 when a finding matches the gate, else 0.
    A target the check does not apply to is disclosed but never fails the run."""
    lost = [r for r in results if r.verdict in _LOST_VERDICTS]
    state = (AnalysisCompleteness.FAILED if len(lost) == len(results) else AnalysisCompleteness.INCOMPLETE) \
        if lost else AnalysisCompleteness.COMPLETE
    facts = ExecutionFacts(state, findings=any(r.verdict == 'finding' for r in results))
    return execution_exit_code(facts, fail_on=fail_on)


def _is_sqlite_file(path: str) -> bool:
    try:
        with open(path, 'rb') as handle:
            return handle.read(16) == b'SQLite format 3\0'
    except OSError:
        return False


def _is_code_target(target: str) -> bool:
    """A local path that is not an ops target (a URI, an nginx .conf, a missing path): check's, not health's."""
    if '://' in target:
        return False
    path = Path(target)
    return path.exists() and path.suffix.lower() not in ('.conf',)


def _check_target(target: str, args: Namespace):
    """Route a target to the appropriate health check."""
    # URI-based routing
    if '://' in target:
        scheme = target.split('://')[0]
        return _check_uri(scheme, target, args)

    # Local path routing
    path = Path(target)
    if path.exists():
        if path.suffix.lower() in ('.conf',):
            code, summary = _check_nginx(path, args)
            unreadable = 'cannot read' in summary
            if summary.startswith(_NGINX_UNPARSED):
                return HealthResult(1, summary, 'partial', verdict='incomplete')
            return HealthResult(code, summary, 'failed' if unreadable else 'ok',
                                verdict='unavailable' if unreadable else None)
        return _check_code(path, args)

    print(f"  ⚠  {target}: not found", file=sys.stderr)
    return HealthResult(1, f"not found: {target}", "failed", verdict='unavailable')


# Maximum supported files before health bails and tells the user to run reveal check directly.
# At this scale, capture_output=True in the subprocess double-buffers all output in the parent
# process which can exhaust RAM on machines with limited swap.
_HEALTH_MAX_FILES = 5000


def _reveal_child(*argv: str) -> tuple:
    """Command and env for a child `reveal` that runs this process's interpreter and imports (BACK-2125).

    A bare 'reveal' resolves through PATH, which can be another venv or version. The parent's
    sys.path goes on PYTHONPATH so the child sees the same package and dependencies even when
    HOME or the cwd differ (a source checkout that is not installed, a user site). ``-P`` keeps the
    cwd off the child's path: ``-m`` puts it first, so a file there named like a standard module ran (BACK-3155).
    """
    import os
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(entry for entry in sys.path if entry)
    return [sys.executable, '-P', '-m', 'reveal', *argv], env


def _check_code(path: Path, args: Namespace) -> HealthResult:
    """Use the same scan policy and the actual check result shapes."""
    import subprocess
    import json
    from reveal.cli.file_checker import collect_files_to_check
    from reveal.utils.gitignore import gitignore_enabled
    budget = ScanBudget(_HEALTH_MAX_FILES)
    count = len(collect_files_to_check(path.resolve()).files) if path.is_dir() else 1
    skipped = count > _HEALTH_MAX_FILES
    accounting = {**asdict(BudgetAccounting('scan', count, 0 if skipped else count)), 'limit': budget.limit,
                  'analyzed_files': 0, 'skipped': skipped}
    if skipped:
        return HealthResult(1,
            f"code: skipped — {count} files exceeds health check limit "
            f"({_HEALTH_MAX_FILES}). Use `reveal check {path}` directly.", 'skipped', accounting)
    select = getattr(args, 'select', None) or 'B,S,I,C'
    cmd, env = _reveal_child('check', str(path), f'--select={select}', '--only-failures', '--format=json')
    if not gitignore_enabled():
        cmd.append('--respect-gitignore=off')
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                            encoding='utf-8', errors='replace', env=env)
    try:
        data = json.loads(result.stdout)
        return _code_result(data, result.returncode, accounting)
    except (ValueError, TypeError, KeyError) as exc:
        if result.returncode != 0:
            # A checker that died (signal, traceback) produced no answer: FAIL, like the
            # same death inside a parsed answer and like a dead URI child (BACK-1828).
            return HealthResult(2, f'code: check failed (exit {result.returncode}'
                                   f'{_child_reason(result.stderr)})', 'failed', accounting)
        return HealthResult(2, f'code: could not parse check results ({exc})',
                            'failed', accounting)


@dataclass(frozen=True)
class CodeReport:
    total: int
    checked: int
    errors: int
    degraded: int
    detections: list
    disclosures: list


def _read_code_report(data: dict, candidates: int) -> CodeReport:
    """Normalize the two current check envelopes; reject unknown or malformed shapes."""
    summary = data.get('summary')
    if isinstance(summary, dict):
        total = summary['total_issues']
        files = data.get('files', [])
        if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
            raise ValueError('invalid file results')
        entries = [d for file in files for d in file.get('detections', [])]
        report = CodeReport(total, summary.get('files_checked', candidates),
                            summary.get('files_errored', 0), summary.get('files_degraded', 0),
                            entries, summary.get('scan_disclosures', []))
    else:
        report = CodeReport(data['total'], 1, int(bool(data.get('errors'))),
                            int(bool(data.get('warning'))), data['detections'],
                            data.get('scan_disclosures', []))
    counts = (report.total, report.checked, report.errors, report.degraded)
    if not all(type(n) is int and n >= 0 for n in counts):
        raise ValueError('invalid check counts')
    if (not isinstance(report.detections, list)
            or not all(isinstance(d, dict) for d in report.detections)
            or not isinstance(report.disclosures, list) or report.errors > report.checked):
        raise ValueError('invalid detections, disclosures or failed-file count')
    return report


def _code_result(data: dict, returncode: int, accounting: dict) -> HealthResult:
    """Interpret a validated answer before allowing a clean health result."""
    if not isinstance(data, dict):
        raise ValueError('check result is not an object')
    _relay_config_warnings(data)
    if outcome_of(data) == 'failed':
        return HealthResult(2, f"code: check failed ({data['error']})", 'failed', accounting)
    if outcome_of(data) == 'not_applicable':
        return HealthResult(1, 'code: check not applicable', 'not_applicable', accounting)
    report = _read_code_report(data, accounting['total'])
    changed = report.checked != accounting['returned']
    capped = bool(report.disclosures)
    accounting = {**accounting, 'preflight_files': accounting['total'],
                  'total': max(accounting['total'], report.checked),
                  'returned': report.checked, 'exact': accounting['exact'] and not changed and not capped,
                  'analyzed_files': report.checked - report.errors,
                  'failed_files': report.errors, 'degraded_files': report.degraded}
    if report.errors or returncode < 0:
        return HealthResult(2, f'code: check failed ({report.errors} errored files, exit {returncode})',
                            'failed', accounting)
    incomplete = _incomplete_code_result(data, report, accounting, changed, returncode)
    if incomplete is not None:
        return incomplete
    if returncode >= 2:
        return HealthResult(2, f'code: check failed (exit {returncode})', 'failed', accounting)
    return _completed_code_result(report, returncode, accounting)


def _completed_code_result(report: CodeReport, returncode: int, accounting: dict) -> HealthResult:
    """A complete scan: healthy, or a finding whose summary carries any capability note."""
    high = sum(1 for d in report.detections if d.get('severity') == 'high')
    critical = sum(1 for d in report.detections if d.get('severity') == 'critical')
    notes = f" — {'; '.join(str(d) for d in report.disclosures)}" if report.disclosures else ''
    if high or critical:
        return HealthResult(2, f'code: {report.total} violations ({high} high, {critical} critical){notes}', 'ok', accounting)
    if report.total:
        return HealthResult(1, f'code: {report.total} violations{notes}', 'ok', accounting)
    if returncode:
        return HealthResult(2, f'code: check failed (exit {returncode})', 'failed', accounting)
    return HealthResult(0, f'code: healthy{notes}', 'ok', accounting)


def _incomplete_code_result(data: dict, report: CodeReport, accounting: dict,
                            changed: bool, returncode: int) -> Optional[HealthResult]:
    """Retain child scope disclosures before judging violation severity. Disclosures count as
    lost evidence only when the child itself exited 3 (a capped or lost scan); a language-capability
    note leaves check at exit 0 or 1 and stays a note on the summary."""
    meta = data.get('meta') or {}
    if not isinstance(meta, dict):
        raise ValueError('invalid check metadata')
    if report.checked == 0:
        return HealthResult(1, 'code: no applicable files were checked', 'not_applicable', accounting)
    if changed or report.degraded or (report.disclosures and returncode == 3) or meta.get('errors') or _answer_warnings(meta):
        notices = [*report.disclosures, *(['file population changed between preflight and check'] if changed else [])]
        detail = '; '.join(str(d) for d in notices)
        return HealthResult(1, f'code: incomplete check ({report.total} violations, {report.degraded} degraded files)'
                            + (f' — {detail}' if detail else ''), 'partial', accounting)
    return None


def _check_uri(scheme: str, uri: str, args: Namespace) -> HealthResult:
    """Run URI-adapter health check."""
    import subprocess

    _URI_FLAGS: dict[str, list[str]] = {
        'ssl': ['--check', '--advanced', '--only-failures'],
        'mysql': ['--check', '--advanced', '--only-failures'],
        'domain': ['--check', '--only-failures'],
        'sqlite': ['--view', 'health'],  # its integrity and foreign-key checks, not the overview (BACK-3162)
        'metrics': [],
        'stats': [],
    }
    flags = list(_URI_FLAGS.get(scheme, []))
    if scheme == 'ssl' and getattr(args, 'expiring_within', None):
        flags += ['--expiring-within', str(args.expiring_within)]
    cmd, env = _reveal_child(uri, *flags, '--format=json')

    # Hard outer ceiling independent of what any individual adapter promises
    # internally -- this is the one health-check path reachable straight from
    # MCP's reveal_health(target) for network-facing targets (ssl/mysql/domain
    # today, whatever's added tomorrow), so a hung remote host can't block the
    # call forever. Mirrors _check_code's timeout=120 below.
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, encoding='utf-8', errors='replace',
                                env=env)
    except subprocess.TimeoutExpired:
        return HealthResult(2, f"{scheme}: timed out", 'failed')
    return _uri_health_result(scheme, result.returncode, result.stdout, result.stderr)


def _child_reason(stderr: Optional[str], first: bool = False) -> str:
    """One of the child's own stderr lines as ``: reason`` ('' when it said nothing): the
    last by default (a traceback ends on its cause), the first for a CLI error message."""
    text = stderr if isinstance(stderr, str) else ''
    lines = [line.strip() for line in text.splitlines() if line.strip()]  # boundary-ok: splitlines -- child stderr, not file content
    return f': {lines[0 if first else -1][:200]}' if lines else ''


def _unreached_result(scheme: str, data: dict) -> Optional[HealthResult]:
    """The probe could not reach or read its subject: the adapter's failure answer says why in a
    top-level ``error`` (BACK-3051). None when the answer carries no such error."""
    error = data.get('error')
    if not (isinstance(error, str) and error.strip()):
        return None
    return HealthResult(2, f"{scheme}: could not reach the target{_child_reason(error, first=True)}", 'failed',
                        verdict='unavailable')


def _verdict_rows(data: dict) -> Optional[list]:
    """A failure answer's verdict rows (``checks`` for one host, ``results`` for a certificate file or batch), or None
    when it has none or a ``results`` row failed with an ``error`` and so never reached a verdict (BACK-2288)."""
    rows: Optional[list] = next((data[key] for key in ('checks', 'results') if isinstance(data.get(key), list)), None)
    if rows is None or any(isinstance(r, dict) and r.get('status') == 'failure' and 'error' in r
                           for r in data.get('results', ())):
        return None
    return rows


def _failing_check_result(scheme: str, output: str) -> Optional[HealthResult]:
    """A completed health-check answer whose own verdict is ``failure`` (an expired certificate, a
    domain whose DNS answers that it does not exist) is a finding about the target, however the
    child's exit code reads. None when the child printed anything else.

    A completed answer carries its rows in ``checks`` (one host) or ``results`` (a certificate
    file or batch, BACK-2288); a bare ``status: failure`` with neither is not an answer. A
    ``results`` row that failed with an ``error`` (file missing, not parseable) never reached a
    verdict about the certificate: that is lost evidence, not a finding. So is an answer whose
    probe could not reach or read its subject, which the adapter says with a top-level ``error``
    (a refused connection, a host that does not resolve): that target is unavailable, exit 3, as
    health's exit table says (BACK-3051)."""
    import json
    try:
        data = json.loads(output)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get('status') != 'failure':
        return None
    unreached = _unreached_result(scheme, data)
    if unreached is not None:
        return unreached
    rows = _verdict_rows(data)
    if rows is None:
        return None
    failing = sum(1 for c in rows if isinstance(c, dict) and c.get('status') == 'failure')
    return HealthResult(2, f"{scheme}: checks failed" + (f" ({failing} failing)" if failing else ""),
                        'ok', verdict='finding')


def _answer_warnings(meta: dict) -> list:
    """The child's warnings about its answer. A retired spelling is noted by run_health, and
    a config warning is relayed into this run's answer (``_relay_config_warnings``); neither says
    anything about the answer's completeness, so neither entry is one."""
    return [w for w in meta.get('warnings') or []
            if not (isinstance(w, dict) and (w.get('code') == 'retired_spelling' or w.get('type') == CONFIG_WARNING))]


def _relay_config_warnings(data: dict) -> None:
    """A child's config warnings are this run's: they join its invocation log, so health's answer
    carries them (BACK-2659), as a pool worker's do."""
    meta = data.get('meta')
    for entry in (meta.get('warnings') or []) if isinstance(meta, dict) else []:
        if (isinstance(entry, dict) and entry.get('type') == CONFIG_WARNING
                and isinstance(entry.get('code'), str) and isinstance(entry.get('message'), str)):
            record_warning(entry)


def _completed_uri_result(scheme: str, returncode: int, output: str) -> HealthResult:
    """Judge a child that exited 0 or 1 by its parsed answer; ValueError/TypeError mean malformed."""
    import json
    data = json.loads(output)
    if not isinstance(data, dict):
        raise ValueError('expected an object')
    _relay_config_warnings(data)
    outcome = outcome_of(data)
    if outcome == 'failed':
        return HealthResult(1, f"{scheme}: {data['error']}", 'failed')
    if outcome == 'not_applicable':
        return HealthResult(1, f"{scheme}: not applicable", 'not_applicable')
    meta = data.get('meta') or {}
    if not isinstance(meta, dict):
        raise ValueError('invalid metadata')
    reported = data.get('exit_code')
    if type(reported) is int and reported >= 2:
        # The answer itself says it failed, whatever the process exit code was.
        return HealthResult(2, f"{scheme}: critical failure (reported exit {reported})", 'failed')
    if meta.get('errors') or _answer_warnings(meta) or data.get('warnings'):
        return HealthResult(1, f"{scheme}: incomplete or warning result", 'partial')
    if returncode:
        # A completed answer whose findings set the exit code is not partial.
        return HealthResult(1, f"{scheme}: warnings found", 'ok')
    return HealthResult(0, f"{scheme}: healthy", 'ok')


def _uri_health_result(scheme: str, returncode: int, output: str,
                       stderr: Optional[str] = None) -> HealthResult:
    """A failed child is failed; a partial or unavailable answer cannot be clean."""
    verdict = _failing_check_result(scheme, output) if returncode >= 0 else None
    if verdict is not None:
        return verdict
    if returncode < 0 or returncode >= 2:
        return HealthResult(2, f"{scheme}: critical failure (exit {returncode}{_child_reason(stderr)})",
                            'failed')
    try:
        return _completed_uri_result(scheme, returncode, output)
    except (ValueError, TypeError):
        return HealthResult(2, f"{scheme}: malformed check results (exit {returncode}"
                               f"{_child_reason(stderr, first=True)})", 'failed')


_NGINX_UNPARSED = 'nginx: could not be checked'


def _check_nginx(path: Path, args: Namespace):
    """Run nginx config health check via direct rule API (no subprocess)."""
    from reveal.rules import RuleRegistry

    try:
        content = path.read_text(errors='replace', encoding='utf-8')
    except OSError as exc:
        return 1, f"nginx: cannot read {path}: {failure_of(exc).cause}"

    # The rules read blocks: in a file that does not close, or holds no directive, they find nothing to fault (BACK-3162).
    if '\0' in content:
        return 1, f'{_NGINX_UNPARSED}: not a text file'
    if not is_balanced(content):
        return 1, f"{_NGINX_UNPARSED}: braces do not balance (an unterminated block or an extra '}}')"
    if not directives(content) and '{' not in strip_comments(content):
        return 1, f'{_NGINX_UNPARSED}: no directive in it'

    file_path = str(path)
    detections = RuleRegistry.check_file(file_path, None, content, select=['N'])

    if detections:
        return 1, f"nginx: {len(detections)} violation(s)"
    return 0, "nginx: healthy"


def _row_verdict(row: dict) -> str:
    """A rendered row's verdict; rows from before the verdict field derive it the way HealthResult does."""
    return row.get('verdict') or str(HealthResult(row['exit_code'], '', row.get('outcome', 'ok')).verdict)


def _row_severity(row: dict) -> Optional[str]:
    """A row's severity; a row without one (no verdict either: an older producer's shape) reads it from its legacy
    exit code, as ``_row_verdict`` reads the verdict."""
    if 'severity' in row:
        severity: Optional[str] = row['severity']
        return severity
    return _severity(HealthResult(row['exit_code'], ''))


def _icon(row: dict) -> str:
    verdict = _row_verdict(row)
    if verdict == 'healthy':
        return '✅'
    if verdict == 'not_applicable':
        return '➖'
    if verdict in ('finding', 'incomplete'):
        return '❌' if _row_severity(row) == 'failure' else '⚠️ '
    return '❌'


def _render_row(r: dict) -> None:
    """One target's two lines (and its scan budget, when the check was capped)."""
    print(f"  {_icon(r)}  {r['target']}")
    print(f"       {r['summary']}")
    budget = r.get('scan_budget')
    if budget:
        total = str(budget['total']) if budget['exact'] else f"at least {budget['total']}"
        print(f"       Scan: {total} candidate files, {budget['analyzed_files']} analyzed; limit {budget['limit']}")


def _render_results(results: list, shown: Optional[list] = None, counts: Optional[dict] = None) -> None:
    """Render health check results to stdout: a row per shown target (every one by default), the counts when rows were
    left out (--only-failures, --summary), then the verdict, always over every target."""
    shown = results if shown is None else shown
    print()
    for r in shown:
        _render_row(r)
    if counts is not None and len(shown) < len(results):
        print(f"  {len(results)} targets: " + ', '.join(f'{n} {verdict}' for verdict, n in counts.items() if n))
    print()

    verdicts = [_row_verdict(r) for r in results]
    found = {_row_severity(r) for r, v in zip(results, verdicts) if v == 'finding'}
    if any(v in _LOST_VERDICTS for v in verdicts):
        print("Health: INCOMPLETE — some checks failed or could not complete (see above)")
    elif 'failure' in found:
        print("Health: FAIL — see failed checks above")
    elif found:
        print("Health: WARN — review warnings above")
    else:
        print("Health: PASS")
    print()
