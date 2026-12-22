"""Saying that an answer was read from a recovered parse (BACK-1729, BACK-3100)."""
import sys

from reveal.utils.results import PARSE_RECOVERED, outcome_of


def parse_recovered(structure) -> bool:
    """The parse went through with errors (`_has_errors`) rather than failing outright."""
    return (isinstance(structure, dict) and bool(structure.get('_has_errors'))
            and outcome_of(structure) != 'failed')


ELEMENT_PARSE_RECOVERY_NOTICE = ("Parse recovered from syntax tree-sitter could not read: this answer may be cut short "
                                 "or wrong (a grammar gap or a real syntax error).")


def element_recovered(analyzer) -> bool:
    """Whether the file an element was read from parsed only through error recovery (BACK-3100)."""
    from ..treesitter import TreeSitterAnalyzer  # noqa: I006
    if isinstance(analyzer, TreeSitterAnalyzer) and analyzer.tree:
        return analyzer._has_recovery_artifacts()
    return parse_recovered(analyzer.get_structure())


def note_recovery(document: dict) -> None:
    """Record a recovered parse in an element answer's ``meta``, as the outline's does."""
    meta = dict(document.get('meta') or {})
    meta['parse_recovered'] = True
    meta['warnings'] = [*meta.get('warnings', []),
                        {'type': PARSE_RECOVERED, 'message': ELEMENT_PARSE_RECOVERY_NOTICE}]
    document['meta'] = meta


def print_recovery_notice() -> None:
    """The text form of ``note_recovery``: on stderr, so stdout stays the unit (or its view)."""
    print(f'⚠️  {ELEMENT_PARSE_RECOVERY_NOTICE}', file=sys.stderr)
