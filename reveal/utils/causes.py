"""The cause text of a failure: the one rule, below every module that reports one.

``path_utils.failure_of`` records a failure with it, and the analyzer and adapter registries, which
``path_utils`` itself imports, describe a plugin that did not load with it (BACK-2659).
"""


def failure_cause(error: BaseException) -> str:
    """``Type: message``. ``str(OSError)`` embeds the absolute filename (``[Errno 13] Permission denied:
    '/abs/dir'``), so an ``OSError`` with a ``strerror`` is described by its class and ``strerror``
    alone; an OSError without one keeps its message, which names no path of its own."""
    return f'{type(error).__name__}: {failure_message(error)}'


def failure_message(error: BaseException) -> str:
    """The message of :func:`failure_cause` without the class name, for a record that keeps the class in a field of
    its own (``{'cause': 'PermissionError', 'message': ...}``, BACK-2920)."""
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error)
