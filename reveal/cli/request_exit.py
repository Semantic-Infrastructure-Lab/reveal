"""How one request ends: the one mapping of what a request raises to its exit code and its ``error:`` line."""

import sys
from collections.abc import Callable
from typing import Optional

from ..errors import ConfigLoadError, ConfigValidationError, NavRequestValidationError, TestLayoutValidationError
from .invocation import RetiredSpellingError


def request_exit(run: Callable[[], None]) -> Optional[int]:
    """Run one request and return the code it exited with instead of exiting (None when it returned without exiting):
    the process's command line and each line of a list (BACK-2707) end the same way. A failed write to stdout is not
    the request's: it belongs to the run that owns the stream, and goes on to it."""
    try:
        run()
    except (RetiredSpellingError, NavRequestValidationError, TestLayoutValidationError, ConfigValidationError) as exc:
        # Each owner supplies an explicit invalid-request origin and public diagnostic.
        message = exc.entry.text if isinstance(exc, RetiredSpellingError) else str(exc)
        print(f'error: {message}', file=sys.stderr)  # boundary-ok: print -- the invalid-invocation error line
        return 2
    except ConfigLoadError as exc:  # test_layout's required source included (TestLayoutConfigError)
        print(f'error: {exc}', file=sys.stderr)  # boundary-ok: print -- required selected configuration failure
        return 3
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            return exc.code or 0
        print(exc.code, file=sys.stderr)  # boundary-ok: print -- what the interpreter prints for a non-integer exit
        return 1
    return None
