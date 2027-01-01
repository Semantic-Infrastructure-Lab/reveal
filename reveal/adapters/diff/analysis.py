"""One file's structure for a side of a diff, or why it has none."""

from typing import Any, Dict, Optional, Tuple, cast

from ...errors import RequestValidationError
from ...registry import not_analyzed
from ...utils.results import outcome_of


def no_analyzer(path: str) -> RequestValidationError:
    """The refusal of a side that names a file ``reveal FILE`` does not read: an invalid request (exit 2), as there
    (BACK-3554; it was a failed analysis, exit 3)."""
    return RequestValidationError(f"No analyzer found for file: {path}")


def structure_without_analyzer(path: str, text: bool) -> Dict[str, Any]:
    """The structure of a side no analyzer reads: none for plain *text*, which ``reveal FILE`` reads as lines, so that
    ``resolution.require_comparable`` declines it as it declines JSON (BACK-3573). Raises ``no_analyzer`` for the rest."""
    if text and not not_analyzed(path):
        return {'type': 'text'}
    raise no_analyzer(path)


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
