"""Parallel file scanning utilities for high-throughput text search."""

from __future__ import annotations

import functools
import logging
import os
import threading
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from ..logging_setup import child_start, cwd_reaches_children, worker_init
from .config_root import scanned_directory, scanning
from .env_settings import read_env_int
from .invocation_log import current_log, record_warning, task_log
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Sequence
from ..reveal_types import PathFailure
from .path_utils import failure_of, to_posix

logger = logging.getLogger(__name__)

# Files below this threshold scan sequentially; process-spawn overhead
# outweighs the parallelism benefit for tiny inputs.
_PARALLEL_THRESHOLD = 8

def pool_worker_count(default: int) -> int:
    """Worker processes for one of reveal's process pools; 1 means run serially.

    ``REVEAL_MAX_WORKERS`` overrides *default* everywhere reveal fans work out
    across processes (set it to 1 to force every serial path -- used by the test
    suite under pytest-xdist and for byte-identical verification; BACK-1004,
    BACK-1436). A non-integer value is ignored and *default* applies.
    """
    if cwd_reaches_children():
        return 1
    return read_env_int('REVEAL_MAX_WORKERS', max(1, default))


def submit_each(executor, fn, items: Iterable) -> list[Future]:
    """``executor.submit(fn, item)`` for every item: one Future per item, in order.

    A worker that dies while items are still being handed out breaks the pool, and
    every later ``submit`` raises BrokenProcessPool instead of returning a Future.
    Those items get a Future that already holds that error, so a caller's per-future
    handling treats them like the pending futures the dead worker failed: lost items,
    never a whole-run failure or a serial re-run of the culprit (BACK-1717, BACK-1718;
    seen only on a fast-dying worker, macOS under fork).

    What the worker recorded for the invocation (a config problem met only there: a nested
    ``.reveal.yaml`` no parent-side read reaches) comes back with its result and joins the
    parent's invocation log before the Future resolves; the worker never prints it (BACK-2659). The
    task also runs in the parent's answer format, and knows the directory being scanned (``_carrying_warnings``).

    A pool starts its processes from ``submit``, so this is where they are kept off the current directory
    (``child_start``, BACK-3508).
    """
    log = current_log()
    json_answer = log is not None and log.json_answer  # the worker answers in the parent's format
    futures = []
    with child_start():
        for item in items:
            try:
                carried = executor.submit(functools.partial(_carrying_warnings, fn, json_answer, scanned_directory()), item)
            except BrokenProcessPool as e:
                refused: Future = Future()
                refused.set_exception(e)
                futures.append(refused)
                continue
            answer: Future = Future()
            carried.add_done_callback(functools.partial(_settle, answer, log))
            futures.append(answer)
    return futures


def _carrying_warnings(fn, json_answer: bool, scanned: Path | None, item) -> tuple:
    """Worker side of ``submit_each``: ``fn(item)`` and the invocation warnings it recorded first.
    The task runs in the submitting invocation's answer format, so a per-file line the JSON states
    is not printed by the worker either (``json_answer_running``)."""
    with task_log() as log, scanning(scanned):
        before, was_json = set(log.warnings), log.json_answer
        log.json_answer = json_answer
        try:
            result = fn(item)
        finally:
            log.json_answer = was_json
        return result, [entry for key, entry in log.warnings.items() if key not in before]


def _settle(answer: Future, log, carried: Future) -> None:
    """Parent side: record the worker's warnings in *log* (the submitting invocation's, captured at
    submit time: this runs on the pool's management thread), then resolve the caller's Future."""
    try:
        result, warnings = carried.result()
    except Exception as e:  # boundary-ok: broad-except -- whatever the worker raised (or BrokenProcessPool) reaches the caller through its Future, as the bare submit did
        answer.set_exception(e)
        return
    for entry in warnings:
        record_warning(entry, log)
    answer.set_result(result)


# What starting a process pool raises where the platform cannot run one (no sem_open, a sandbox
# that forbids fork or spawn): the jobs the pool did not deliver run in this process.
_POOL_START_ERRORS = (OSError, NotImplementedError, RuntimeError, ImportError)


def chunked(items: Sequence, workers: int) -> list[Sequence]:
    """*items* in order as a few chunks per worker: balances load without a round trip per item."""
    size = max(1, len(items) // (workers * 8))
    return [items[i:i + size] for i in range(0, len(items), size)]


def run_jobs(fn: Callable, jobs: Sequence, workers: int, what: str) -> Iterator[tuple]:
    """``(job, fn(job), None)`` per job, in order, from a pool of *workers*; ``(job, None, error)`` for a job
    whose worker died or raised, which the caller records as that job's lost files. *fn* must be picklable.

    A pool that cannot run at all is not a loss: the jobs it did not deliver run here, and one warning
    naming *what* says so."""
    from concurrent.futures import ProcessPoolExecutor  # read per call: the name tests replace
    delivered = 0
    try:
        with ProcessPoolExecutor(max_workers=workers, **worker_init()) as executor:
            for job, future in zip(jobs, submit_each(executor, fn, jobs)):
                answer: tuple
                try:
                    answer = (job, future.result(), None)
                except Exception as e:  # boundary-ok: broad-except -- future.result() re-raises whatever the worker raised (BrokenProcessPool when it died); the error is handed to the caller, which discloses the job's files as lost
                    answer = (job, None, e)
                delivered += 1
                yield answer
    except _POOL_START_ERRORS as e:
        # A worker that dies inside a running pool is a lost job above and never lands here.
        logger.warning("parallel %s failed (%s: %s); extracting the rest serially", what, type(e).__name__, e)
        for job in jobs[delivered:]:
            yield job, fn(job), None


# A scan that parses files starts in this process, and hands the rest to a pool once it has parsed this many
# and at least POOL_MIN_REMAINING are left (BACK-3067). Counting parses, not files, keeps a warm scan, whose
# structures come from the disk cache, from paying for a pool it does not need. 100 is where spawn and
# forkserver (macOS, Windows, Python 3.14) break even; fork does at fewer.
POOL_AFTER_PARSES = 24
POOL_MIN_REMAINING = 100
POOL_MAX_WORKERS = 8
_parses = threading.local()  # .count: files parsed on this thread, by whichever reader calls note_parse


def note_parse(analyzer: Any) -> None:
    """Count *analyzer*'s file for ``read_files`` if it had to be parsed (a cached structure was not)."""
    if getattr(analyzer, '_tree_parsed', False):
        _parses.count = getattr(_parses, 'count', 0) + 1


def read_files(read: Callable, items: Sequence, what: str) -> Iterator[tuple]:
    """``(item, read(item), None)`` per item, in order, whichever process read it; ``(item, None, error)`` for one
    lost with its pool worker. *read* must be picklable and call ``note_parse``; *what* names the work."""
    workers = pool_worker_count(min(POOL_MAX_WORKERS, os.cpu_count() or 1))
    parsed_before = getattr(_parses, 'count', 0)
    done = 0
    for item in items:
        if (workers > 1 and len(items) - done >= POOL_MIN_REMAINING
                and getattr(_parses, 'count', 0) - parsed_before >= POOL_AFTER_PARSES):
            break
        yield item, read(item), None
        done += 1
    chunks = chunked(items[done:], workers) if done < len(items) else []
    if not chunks:
        return
    for chunk, answers, error in run_jobs(functools.partial(_read_chunk, read), chunks, workers, what):
        for item, answer in zip(chunk, answers if error is None else [None] * len(chunk)):
            yield item, answer, error


def _read_chunk(read: Callable, chunk: Sequence) -> list:
    return [read(item) for item in chunk]


# The non-ASCII characters whose str.lower() contains an ASCII character: U+0130 lowers to 'i' plus
# U+0307 and U+212A (KELVIN SIGN) to 'k' (checked over every code point by
# tests/test_claude_search_prefilter_back2918.py). Every other character lowers to non-ASCII text, and
# UTF-8 never spells non-ASCII with ASCII bytes, so in a file holding neither, bytes.lower() leaves the
# ASCII runs exactly as decode-lower-encode does and decides an ASCII needle with the same answer.
_LOWERS_TO_ASCII = ('İ', 'K')


def _lowered(data: bytes, ascii_needles: bool) -> bytes:
    """*data* under Unicode lowercase, as UTF-8; raises UnicodeDecodeError for a file that is not UTF-8."""
    if data.isascii():
        return data.lower()
    text = data.decode('utf-8')
    if ascii_needles and not any(c in text for c in _LOWERS_TO_ASCII):
        return data.lower()
    return text.lower().encode('utf-8')


_LINE_BLOCK = 1 << 18


def _line_blocks(handle) -> Iterable[bytes]:
    """*handle*'s bytes in blocks of about 256 KiB that end at a newline (the last at EOF). A needle
    without a newline lies within one block, and a block boundary is never inside a UTF-8 character
    or between a CR and its LF."""
    pending: list[bytes] = []
    while True:
        chunk = handle.read(_LINE_BLOCK)
        if not chunk:
            if any(pending):
                yield b''.join(pending)
            return
        cut = chunk.rfind(b'\n') + 1
        if cut:
            yield b''.join([*pending, chunk[:cut]])
            pending = [chunk[cut:]]
        else:
            pending.append(chunk)


def _scan_one(args: tuple) -> Path | PathFailure | None:
    """Return a matching path, a read failure, or a proven nonmatch.

    Must be module-level (not a closure or lambda) so multiprocessing can
    pickle it across process boundaries.

    Args:
        args: ``(path, needles)``, ``(path, needles, inconclusive)`` or ``(path, needles,
            inconclusive, stop_when_found)``. *needles* is a tuple of lowercased ``bytes`` objects,
            one per search term; *inconclusive*, when given, is a module-level predicate over the
            file's raw bytes: a file it accepts is returned as a match whatever the needles say,
            because the caller's matcher could find a term the bytes do not spell. With
            *stop_when_found* (and no needle holding a newline) the file is read in line blocks
            and reading stops once every needle was seen (``grep_files``).

    Returns:
        *path* if every needle was found, ``None`` for a nonmatch, or the
        candidate's ``PathFailure`` when its content could not be read or decoded.
    """
    path: Path = args[0]
    needles: tuple[bytes, ...] = args[1]
    inconclusive: Callable[[bytes], bool] | None = args[2] if len(args) > 2 else None
    stop_when_found = len(args) > 3 and args[3] and not any(b'\n' in n for n in needles)
    try:
        with open(path, 'rb') as f:
            blocks = _line_blocks(f) if stop_when_found else iter((f.read(),))
            missing, seen, ascii_needles = set(needles), [], all(n.isascii() for n in needles)
            for block in blocks:
                # Match the body reader's universal-newline view before rejecting candidates.
                if b'\r' in block:
                    block = block.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
                seen.append(block)
                lowered = _lowered(block, ascii_needles)
                missing = {n for n in missing if n not in lowered}
                if not missing:
                    return path
        return path if inconclusive is not None and inconclusive(b''.join(seen)) else None
    except (OSError, UnicodeDecodeError) as e:
        failure = PathFailure(to_posix(path), failure_of(e).cause)
        # Returned, and disclosed by the caller (markdown's unreadable_files): a warning line would print it again on
        # stderr, with the absolute path (BACK-2614 B10).
        logger.debug("grep_file_worker failed for %s: %s", failure.path, failure.cause)
        return failure


class GrepResult(list):
    """The matching paths (a plain list to every caller) plus ``lost``: the paths a dead
    pool worker kept from being scanned, which are not matches and not non-matches
    (BACK-1754). ``unreadable`` separately retains read and UTF-8 decoding failures.
    Neither kind of failure establishes that a file did not match."""

    lost: list[Path]
    unreadable: list[PathFailure]

    def __init__(self, matches=(), lost=(), *, unreadable=()):
        super().__init__(matches)
        self.lost = list(lost)
        self.unreadable = list(unreadable)


def _record_scan(result: GrepResult, path: Path, outcome: Path | PathFailure | None) -> None:
    if isinstance(outcome, PathFailure):
        result.unreadable.append(outcome)
    elif outcome is not None:
        result.append(path)


def _scans_in_process(n_files: int, workers: int) -> bool:
    return n_files < _PARALLEL_THRESHOLD or workers <= 1 or cwd_reaches_children()


def _grep_sequential(paths: list[Path], needles: tuple[bytes, ...], inconclusive=None,
                     stop_when_found: bool = False) -> GrepResult:
    result = GrepResult()
    for path in paths:
        _record_scan(result, path, _scan_one((path, needles, inconclusive, stop_when_found)))
    return result


def worker_lost_warning(lost: Iterable, consequence: str, base: Path | None = None) -> dict[str, Any] | None:
    """One ``worker_lost`` meta warning for files a dead pool worker kept from being
    processed (BACK-1753/1754); None when nothing was lost. *consequence* says what is
    missing from the result, so the same disclosure reads right for imports and for grep."""
    from .path_utils import failure_records, to_posix, to_relative_display
    paths = sorted(str(p) for p in lost)
    if not paths:
        return None
    shown = [to_relative_display(p, base) if base else to_posix(p) for p in paths[:5]]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    return {
        'type': 'worker_lost',
        'count': len(paths),
        'files': shown,
        'failures': failure_records([(p, None) for p in paths], base, cause='worker_lost'),
        'message': f"{len(paths)} file(s) not processed, a pool worker died -- {consequence}: "
                   f"{', '.join(shown)}{more}",
    }


def grep_files(
    paths: Sequence[Path] | Iterable[Path],
    terms: str | Iterable[str],
    *,
    workers: int = 8,
    inconclusive: Callable[[bytes], bool] | None = None,
    stop_when_found: bool = False,
) -> GrepResult:
    """Return paths where all *terms* appear under Unicode lowercase matching.

    Uses parallel worker processes for large corpora. Falls back to sequential
    scanning for small inputs where process-spawn overhead exceeds the benefit,
    and when *workers* is 1.

    This is a **whole-file UTF-8 scan** — it does not distinguish frontmatter from
    body content.  Use it as a fast pre-filter; callers that need body-only
    matching should run a secondary check on the returned paths.

    Args:
        paths: File paths to scan.  Accepts any iterable; converted to a list
            internally.
        terms: One term (``str``) or multiple terms (iterable of ``str``).
            All terms must be present for a file to match (AND logic).
        workers: Maximum number of parallel worker processes.  Defaults to 8.
        inconclusive: Optional module-level predicate over a file's raw bytes (after the
            newline normalisation), asked only when a term is missing. A file it accepts is a
            match: for a caller whose matcher reads text the bytes do not spell literally
            (decoded JSON escapes, for one), it names the files the byte scan cannot rule out.
        stop_when_found: Read each file in line blocks and stop once every term was seen, for a
            caller that reads its matches again anyway. A file whose undecodable bytes lie after
            that point is then a match rather than an ``unreadable`` entry; the caller's own read
            meets them. Ignored when a term holds a newline.

    Returns:
        Subset of *paths* where all terms were found, in input order. A file
        that could not be read, or was lost to a dead pool worker, is logged
        as a warning and left out. ``unreadable`` contains read/decode failures;
        ``lost`` contains paths lost to a dead worker (BACK-1754).

    Example::

        from reveal.utils.parallel import grep_files
        matches = grep_files(Path('/docs').rglob('*.md'), 'authentication')
        matches = grep_files(all_files, ['deploy', 'production'])
    """
    paths_list = list(paths)
    if not paths_list:
        return GrepResult()

    # Normalise terms → tuple of lowercased bytes (empty strings skipped).
    if isinstance(terms, str):
        terms = [terms]
    needles = tuple(t.lower().encode() for t in terms if t)

    if not needles:
        return GrepResult(paths_list)  # no constraints → everything matches

    # Sequential fast path for small inputs.
    if _scans_in_process(len(paths_list), workers):
        return _grep_sequential(paths_list, needles, inconclusive, stop_when_found)

    # Parallel scan, one future per file, read in input order. A file lost to a
    # dead worker (which fails every pending future) gets the warning a file
    # _scan_one cannot read gets, and is not a match (BACK-1726).
    with ProcessPoolExecutor(
        max_workers=min(workers, len(paths_list)), **worker_init(),
    ) as pool:
        futures = submit_each(pool, _scan_one, [(p, needles, inconclusive, stop_when_found) for p in paths_list])
        matches, lost = GrepResult(), []
        for path, future in zip(paths_list, futures):
            try:
                _record_scan(matches, path, future.result())
            except Exception as e:  # boundary-ok: broad-except -- future.result() re-raises whatever the worker raised; the lost file is reported by the warning below
                lost.append((path, e))
    if lost:
        logger.debug("grep_files: %d file(s) not scanned, a pool worker died (%s: %s): %s%s",
                     len(lost), type(lost[0][1]).__name__, lost[0][1],
                     ', '.join(str(p) for p, _ in lost[:5]), ' ...' if len(lost) > 5 else '')
    matches.lost = [p for p, _ in lost]
    return matches
