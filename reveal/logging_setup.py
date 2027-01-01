"""Stderr logging configuration for reveal's own logger.

Lives outside main.py so worker processes can configure themselves without
importing the CLI. BACK-1231: the handler that supplies the "WARNING: " prefix
was installed only by main(), which a ProcessPoolExecutor worker never runs.
Under the `fork` start method the child inherits the already-installed handler
and the prefix survives, which is why this was invisible on Linux/CPython<=3.13;
under `spawn` (macOS, Windows) and `forkserver` (CPython 3.14+ Linux default)
the child starts with no handlers, logging.lastResort takes over, and every
warning raised inside a worker reaches stderr as a bare unprefixed message.
"""

import logging
import os
import sys
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator

_starting_children = threading.RLock()


class _CurrentStderrHandler(logging.StreamHandler):
    """Writes to whatever ``sys.stderr`` is when the record is emitted. A handler bound to the stream of
    the first call keeps it after a caller that swapped ``sys.stderr`` (a capture, MCP's request)
    closed it, and every later warning prints ``--- Logging error ---`` instead (BACK-1756)."""

    def __init__(self) -> None:
        logging.Handler.__init__(self)  # as logging's own _StderrHandler: StreamHandler would bind a stream

    @property
    def stream(self) -> Any:  # type: ignore[override]
        return sys.stderr


def configure_stderr_logging() -> None:
    """Give reveal's own logger.warning()+ calls a visible severity prefix.

    Without this, nothing under the CLI ever calls logging.basicConfig(),
    so Python's handler-of-last-resort takes over and prints just the bare
    message -- not even a generic "WARNING:" tag, let alone one a consumer
    could grep for (BACK-1231). Scoped to the 'reveal' logger, not root, so
    embedding reveal as a library doesn't have its host process's logging
    configuration overridden by importing this CLI module. Propagation is
    left at its default (True) -- disabling it would silently break any
    caller (including reveal's own test suite's caplog/assertLogs) that
    listens for 'reveal.*' records via the root logger.
    """
    reveal_logger = logging.getLogger('reveal')
    if reveal_logger.handlers:
        return
    handler = _CurrentStderrHandler()
    handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    reveal_logger.addHandler(handler)
    reveal_logger.setLevel(logging.WARNING)


def worker_init(inner=None, inner_args=()) -> Dict[str, Any]:
    """The initializer keywords every reveal pool takes: ``ProcessPoolExecutor(..., **worker_init(...))``.

    They carry the parent's environment as it is now, which ``worker_bootstrap`` applies (BACK-2681).
    """
    keywords = {'initializer': worker_bootstrap, 'initargs': (inner, inner_args, dict(os.environ))}
    _preload_fork_server()
    if _start_method() != 'fork' and os.name == 'posix':
        # The pool's locks start this helper process, before any worker: start it here instead.
        from multiprocessing import resource_tracker
        with child_start():
            resource_tracker.ensure_running()
    return keywords


def _start_method() -> str:
    import multiprocessing
    return multiprocessing.get_start_method(allow_none=True) or multiprocessing.get_all_start_methods()[0]


@contextmanager
def child_start() -> Iterator[None]:
    """Python processes multiprocessing starts meanwhile do not import from the current directory (BACK-3508).

    ``spawn``, the fork server and the resource tracker all begin with ``python -c``, which puts the current directory
    first on the child's path: a ``struct.py`` in the folder reveal was asked about ran in every worker. Only the
    child's environment can turn that off, so it is set for the start and no longer. A forked worker imports nothing.
    """
    if _start_method() == 'fork':
        yield
        return
    with _starting_children:
        before = os.environ.get('PYTHONSAFEPATH')
        os.environ['PYTHONSAFEPATH'] = '1'
        try:
            yield
        finally:
            if before is None:
                os.environ.pop('PYTHONSAFEPATH', None)
            else:
                os.environ['PYTHONSAFEPATH'] = before


def cwd_reaches_children() -> bool:
    """True when ``child_start`` cannot work: under ``python -E`` a child ignores its environment too. No pool then."""
    return bool(sys.flags.ignore_environment) and not sys.flags.safe_path and _start_method() != 'fork'


def _preload_fork_server() -> None:
    """Have a fork server import reveal once, for every worker it forks (``worker_preload``, BACK-1876). Under any
    other start method, once the server runs, or when the host chose its own preload list, this changes nothing."""
    import multiprocessing
    if _start_method() != 'forkserver':
        return
    from multiprocessing import forkserver
    if getattr(getattr(forkserver, '_forkserver', None), '_preload_modules', None) == ['__main__']:
        multiprocessing.set_forkserver_preload(['__main__', 'reveal.worker_preload'])


def worker_bootstrap(inner=None, inner_args=(), environ=None) -> None:
    """ProcessPoolExecutor initializer: adopt the parent's environment, configure logging, then run *inner*.

    BACK-1231: every pool in reveal needs the logging setup, and several
    already pass an initializer to seed their own caches. Composing here keeps
    one initializer per pool rather than making each site choose between the
    two. *inner* must be module-level so it stays picklable under spawn and
    forkserver, which is where this matters -- under fork the whole thing is
    inherited anyway.

    BACK-2681: under forkserver (the Linux default from Python 3.14) a worker inherits the environment of
    the fork server, which keeps the environment of the moment it started. A long-lived host that changed
    ``REVEAL_*`` (or HOME, which locates the config) after its first pool then had workers read the old
    settings, so a pooled ``check`` judged with values the serial path refuses. *environ* is the parent's
    environment when the pool was made (``worker_init``); applying it first makes every setting a worker
    reads the request's.

    BACK-3315: the run quotes a hostile file name on its own stderr (``request_masking``), which only a forked worker
    inherits. Wrapped here, each worker's is; a name quoted already is passed over, so a second wrap changes nothing.
    """
    if environ is not None and environ != os.environ:
        os.environ.clear()
        os.environ.update(environ)
    configure_stderr_logging()
    from .utils.shown_names import MessageStream
    if sys.stderr is not None:  # a Windows host with no console
        sys.stderr = MessageStream(sys.stderr)  # type: ignore[assignment]
    from .utils.invocation_log import open_worker_log
    open_worker_log()
    _exit_with_parent()
    if inner is not None:
        inner(*inner_args)


def _exit_with_parent() -> None:
    """End this pool worker when the process that owns the pool dies.

    BACK-1501: SIGTERM/SIGKILL to a reveal parent (a CI timeout, an MCP
    cancel, Popen.kill) left its workers running, reparented to init --
    one test harness piled up 272 of them. parent_process().sentinel becomes
    ready when the parent exits, under fork, spawn and forkserver alike, so a
    daemon thread waiting on it ends the worker without polling.
    """
    import multiprocessing

    parent = multiprocessing.parent_process()
    sentinel = getattr(parent, 'sentinel', None)
    if sentinel is None:
        return

    def _watch() -> None:
        from multiprocessing.connection import wait
        wait([sentinel])
        os._exit(1)

    threading.Thread(target=_watch, name='reveal-parent-watch', daemon=True).start()
