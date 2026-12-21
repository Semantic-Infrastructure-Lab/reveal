"""The cause text of a failure: the one rule, below every module that reports one.

``path_utils.failure_of`` records a failure with it, and the analyzer and adapter registries, which
``path_utils`` itself imports, describe a plugin that did not load with it (BACK-2659).
"""

from concurrent.futures import BrokenExecutor  # BrokenProcessPool's base, without importing multiprocessing


class EnvironmentalCause(str):
    """A cause text whose failure came from the environment, not the file's content: an ``OSError``
    such as a denied permission, or a lost pool worker. A later run can succeed with the file's mtime
    and size unchanged (``chmod`` moves only ctime), so no stat-validated cache may keep it (BACK-2093)."""

    __slots__ = ()


def is_environmental(cause: str) -> bool:
    """Whether :func:`failure_cause` built *cause* from an environmental error. The text says nothing about it."""
    return isinstance(cause, EnvironmentalCause)


def failure_cause(error: BaseException) -> str:
    """``Type: message``. ``str(OSError)`` embeds the absolute filename (``[Errno 13] Permission denied:
    '/abs/dir'``), so an ``OSError`` with a ``strerror`` is described by its class and ``strerror``
    alone; an OSError without one keeps its message, which names no path of its own. The text of an
    environmental failure is an :class:`EnvironmentalCause`, which also crosses a process pool."""
    text = f'{type(error).__name__}: {failure_message(error)}'
    return EnvironmentalCause(text) if isinstance(error, (OSError, BrokenExecutor)) else text


def failure_message(error: BaseException) -> str:
    """The message of :func:`failure_cause` without the class name, for a record that keeps the class in a field of
    its own (``{'cause': 'PermissionError', 'message': ...}``, BACK-2920)."""
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error)
