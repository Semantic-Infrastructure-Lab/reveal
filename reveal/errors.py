"""Enhanced error classes with actionable suggestions.

This module provides error classes that include:
- Clear error messages
- Detailed context
- Actionable suggestions for resolution
- Consistent formatting
"""

from typing import TYPE_CHECKING, List, Optional, Dict, Any
from pathlib import Path

if TYPE_CHECKING:
    from .registry import NotAnalyzed


class RequestValidationError(ValueError):
    """An analysis owner rejected request data before beginning required work.

    This remains a ValueError for library callers; transports may classify the
    explicit validation fact without treating runtime ValueErrors as usage.
    """


class UnsupportedOverrideError(RequestValidationError, TypeError):
    """A typed keyword (``api.query(uri, NAME=...)``) that names no control the noun declares: rule 3's one message
    (COMMAND_MODEL "Unsupported controls", BACK-2654), a request validation error to every transport, and still the
    TypeError an unexpected keyword argument is to a library caller."""


class NavRequestValidationError(RequestValidationError):
    """The file-navigation owner rejected an unsupported analysis or depth control.

    Transports recognize this bounded origin without reclassifying legacy exits
    or unrelated validation failures.
    """


class UnreadControlError(RequestValidationError):
    """A control the selected answer does not read, or one given without the control value it requires
    (COMMAND_MODEL "Applicability", BACK-2656): an invalid request, exit 2, on every resource of a noun that declares
    its controls' answers, qualified or not. Only that declaration raises it, so transports classify this bounded
    origin without reclassifying an undeclared adapter's other validation failures."""


class MissingResourceError(RequestValidationError):
    """The resource a request names is not there (a path that does not exist).

    An invalid resource, exit 2 (D6), on a legacy operation too: transports classify this bounded
    origin without reclassifying other legacy validation failures. git:// raises it for a path that
    does not exist outside every repository, which answered 'not applicable', exit 0 (BACK-2533).
    """


class PathNotFoundError(MissingResourceError, FileNotFoundError):
    """The path a request names does not exist: an invalid resource, exit 2 (D6), and still the FileNotFoundError a
    library caller catches, as ``UnsupportedOverrideError`` is still a TypeError. The one class for a missing path on
    every transport (BACK-2325, D21); it is an ``OSError`` too, so MCP reads its message as public. Raise it with a
    message: ``ValueError`` comes first in its bases, so ``errno`` and ``filename`` stay None."""


class ElementNotFoundError(MissingResourceError):
    """The element a resource names is not there (``diff://a.py:b.py/nope``): an invalid request, exit 2, answered as
    every element miss is, with the adapter's element names (``available_elements``; the router's
    ``_fail_element_not_found``). For an adapter whose structure call answers an element its resource names (BACK-2214).
    *message*: what the miss says when it says more than the default (the path read's ``Element 'X' not found in
    PATH``, ``No element #3 found in PATH``: the Python API raises the CLI's message, BACK-2325)."""

    def __init__(self, element: str, message: Optional[str] = None):
        super().__init__(f"Element '{element}' not found" if message is None else message)
        self.element = element

    def __reduce__(self):
        # A copy or a pickle rebuilds the error from (element, message), not from its message alone (Answer keeps a
        # copy of the request's error, uri._detached).
        return type(self), (self.element, str(self)), self.__dict__


class ConfigValidationError(RequestValidationError):
    """A setting the answer reads cannot be used as given: ``REVEAL_CONFIG`` names a file that does not exist,
    or a value fails the config schema (``ignore: 5``, a non-integer ``REVEAL_C901_THRESHOLD``). An invalid
    request, exit 2, naming the file (or variable) and key (COMMAND_MODEL "Configuration failures", BACK-2677)."""


class ConfigLoadError(RuntimeError):
    """A config file that exists could not be read or parsed, so the settings in it are unknown: the answer
    cannot be complete, exit 3 (COMMAND_MODEL "Configuration failures", BACK-2677). Also a user config that a
    command asked to change could not be written (BACK-3261)."""


# A setting the answer reads could not be used. A handler that contains one rule's or one file's failure re-raises
# these: the whole request fails, never a clean or partial answer built without the setting (BACK-2681).
CONFIG_FAILURES = (ConfigValidationError, ConfigLoadError)


class InputParseError(ValueError):
    """A file the caller named could not be parsed. The message is reveal's own sentence: it names the file as the caller
    spelled it and where parsing stopped, never an exception class. Public on every transport (D23, BACK-2831); a bare
    ValueError stays masked on MCP (BACK-1992). A ValueError, so callers that caught the old one still do."""


class AnalysisFailedError(RuntimeError):
    """A required analysis or output failed (the CLI's exit 3, D6) and nothing raised a cause of its own, for a caller
    that receives answers instead of an exit code (the Python API's noun form, BACK-2717). ``result`` is the answer
    the CLI prints with that exit, so what was established stays readable; it is never a result to trust as complete."""

    def __init__(self, message: str, result: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.result = result


class TestLayoutValidationError(RequestValidationError):
    """A selected test/support declaration or unsupported adoption is invalid."""


class TestLayoutConfigError(ConfigLoadError):
    """A required test/support configuration source could not be loaded."""


class RevealError(Exception):
    """Base error class for Reveal with actionable suggestions.

    Attributes:
        message: The error message
        details: Optional detailed error information
        suggestions: List of actionable suggestions
        context: Optional context dictionary for debugging
    """

    def __init__(
        self,
        message: str,
        details: Optional[str] = None,
        suggestions: Optional[List[str]] = None,
        context: Optional[Dict[str, Any]] = None
    ):
        self.message = message
        self.details = details
        self.suggestions = suggestions or []
        self.context = context or {}
        super().__init__(self.message)

    def __str__(self) -> str:
        """Format error with details and suggestions."""
        parts = [f"Error: {self.message}"]

        if self.details:
            parts.append(f"\nDetails: {self.details}")

        if self.context:
            parts.append("\nContext:")
            for key, value in self.context.items():
                parts.append(f"  {key}: {value}")

        if self.suggestions:
            parts.append("\nSuggestions:")
            for suggestion in self.suggestions:
                parts.append(f"  - {suggestion}")

        return "\n".join(parts)


class NotApplicableError(RevealError):
    """Raised by an adapter when its query genuinely does not apply to the
    target — not a failure, a fact about the target (BACK-1210).

    E.g. patches --view pressure on a repo with no test directory, or git:// on an
    extracted source dump with no .git — the target really has no tests /
    isn't a git repo, which is itself a legitimate DD finding, not a
    crash. Distinct from every other exception an adapter can raise
    (a real bug, a permissions error, a corrupt file): those still mean
    "this broke" and keep exiting 1. Caught specially by
    cli/routing/uri.py's _render_structure() to emit a valid envelope
    with meta.applicable=False and exit 0, instead of the two being
    indistinguishable (both exit 1, empty stdout) to a scripted batch
    consumer.
    """

    def __init__(self, message: str, reason: Optional[str] = None):
        self.reason = reason or message
        super().__init__(message=message)


class AnalyzerNotFoundError(RevealError):
    """Error raised when no analyzer is found for a file type."""

    def __init__(
        self,
        path: str,
        allow_fallback: bool = True,
        similar_extensions: Optional[List[str]] = None,
        not_analyzed: Optional['NotAnalyzed'] = None,
    ):
        file_path = Path(path)
        ext = file_path.suffix or '(no extension)'
        file_name = file_path.name

        if not_analyzed is not None:
            # A file reveal could parse but deliberately does not (registry.not_analyzed,
            # BACK-2902): say why, and do not invite a support request for its extension.
            super().__init__(
                message=f"'{file_name}' is not analyzed: {not_analyzed.reason}",
                suggestions=["Read the rendered output instead (for a chart: helm template CHART)"],
                context={'file': path, 'extension': ext, 'not_analyzed': not_analyzed.label},
            )
            return

        message = f"No analyzer found for file '{file_name}' (extension: {ext})"

        suggestions = []

        if not allow_fallback:
            suggestions.append(f"Enable tree-sitter fallback: reveal {path} (without --fallback off)")

        suggestions.extend([
            "View all supported file types: reveal help://languages",
        ])

        if similar_extensions:
            suggestions.append(
                f"Similar supported extensions: {', '.join(sorted(similar_extensions)[:5])}"
            )

        suggestions.append(
            f"Request support for {ext}: https://github.com/Semantic-Infrastructure-Lab/reveal/issues"
        )

        context: Dict[str, Any] = {
            'file': path,
            'extension': ext,
        }
        if not allow_fallback:
            context['fallback_enabled'] = False

        super().__init__(
            message=message,
            suggestions=suggestions,
            context=context
        )
