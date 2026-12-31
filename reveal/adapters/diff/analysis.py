"""One file's structure for a side of a diff, or why it has none."""

from typing import Any, Dict, Optional, Tuple, cast

from ...errors import RequestValidationError
from ...utils.results import outcome_of


def no_analyzer(path: str) -> RequestValidationError:
    """The refusal of a side that names a file no analyzer reads: an invalid request (exit 2), as ``reveal FILE`` is
    (BACK-3554; it was a failed analysis, exit 3)."""
    return RequestValidationError(f"No analyzer found for file: {path}")


def file_structure(analyzer_class: type, path: str) -> Tuple[Dict[str, Any], Optional[str]]:
    """Analyze *path* with *analyzer_class*: ``(structure, failure)``.

    An analyzer that reports failure in its result (``outcome_of`` 'failed', e.g. the notebook analyzer on
    invalid JSON) gives ``({}, its error)``, as ``ast.analysis.analyze_file_outcome`` reads it (BACK-2672).
    An analyzer that raises still raises: each directory side records that failure with its own context.
    """
    structure = analyzer_class(path).get_structure()
    if outcome_of(structure) == 'failed':
        return {}, str(structure['error'])
    return cast(Dict[str, Any], structure.get('structure', structure)), None
