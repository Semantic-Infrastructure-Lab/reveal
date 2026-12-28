"""What a run does when stdout cannot take its answer: a reader that closed is no failure, a full disk is exit 3."""
import errno
import os
import sys
from typing import Optional


def open_closed_streams() -> None:
    """Give a run started with a standard stream closed (``>&-``) the null device in its place, as ``> /dev/null`` would:
    Python leaves such a stream None, so using it is a traceback and what is printed to stderr goes to stdout."""
    for name, mode in (('stdin', 'r'), ('stdout', 'w'), ('stderr', 'w')):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, mode, encoding='utf-8'))


def is_closed_reader(exc: BaseException) -> bool:
    """A write failed because the reader closed (`| head`). Windows reports a closed pipe as
    EINVAL (WinError 232) where POSIX raises BrokenPipeError."""
    if isinstance(exc, BrokenPipeError):
        return True
    return os.name == 'nt' and isinstance(exc, OSError) and exc.errno in (errno.EINVAL, errno.EPIPE)


def detach_stdout() -> None:
    """Point stdout at the null device so buffered output and interpreter exit stop failing."""
    fd = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(fd, sys.stdout.fileno())
    finally:
        os.close(fd)


def settle_stdout(failed: Optional[BaseException] = None) -> Optional[str]:
    """Flush stdout, so what it cannot take is known now and not at interpreter exit, where it reads as exit 120
    (BACK-3164). Why the output was lost, or None: also for a reader that closed (``| head``), which had what it wanted.
    A broken stdout is pointed at the null device. *failed*: an error a write already raised; it is stdout's when stdout
    still cannot flush, or when it names no file and says there is no room."""
    try:
        sys.stdout.flush()
    except OSError as exc:
        failed = exc
    else:
        if not isinstance(failed, OSError) or failed.filename is not None or failed.errno not in (errno.ENOSPC, errno.EIO, errno.EFBIG, errno.EPIPE):
            return None
    detach_stdout()
    return None if failed is None or is_closed_reader(failed) else f'Error: Requested output failed: {failed}'
