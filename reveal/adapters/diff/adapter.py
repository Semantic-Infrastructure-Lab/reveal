"""Core diff adapter for comparing two reveal resources."""

import os
from pathlib import Path
from reveal.errors import ElementNotFoundError, NotApplicableError, RequestValidationError
from typing import Dict, Any, Optional, Tuple, cast
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.path_utils import failure_records, hidden_entries_warning, traversal_failed_warning

from .parsing import parse_diff_uris, split_trailing_element
from .resolution import (resolve_uri, require_comparable, require_one_kind, extract_metadata, find_element, element_names,
                         directory_file_uri, element_source_uri, is_directory_side, read_element_source,
                         read_source_text)
from .help import PARAM_SPECS, RESOURCE_SPEC, get_schema as _get_schema, get_help as _get_help
from ..base import ResourceAdapter, register_adapter, register_renderer
from .renderer import DiffRenderer
from ...utils.query_binding import bound_constructor_params
from ...utils.results import (AnalysisCompleteness, FailureCause, ResultBuilder, lost_evidence,
                              result_execution_facts)
from ..ast.analysis import recovered_files_warning
from ...utils.query_parser import respect_gitignore_flag


def _failure_rank(error: Exception) -> int:
    return 0 if isinstance(error, RequestValidationError) else 2 if isinstance(error, NotApplicableError) else 1


@register_adapter('diff')
@register_renderer(DiffRenderer)
class DiffAdapter(ResourceAdapter):
    """Compare two reveal-compatible resources.

    Usage:
        reveal diff LEFT RIGHT[/ELEMENT]          # or diff://LEFT:RIGHT[/ELEMENT]

    Examples:
        reveal diff app.py backup/app.py          # File comparison
        reveal diff app.py old.py/handle_request  # Element-specific diff

    Compares every element category the analyzer emits: functions, classes, imports,
    and interfaces, structs, enums, types... by name (BACK-1732). A pair of files that
    differ outside every compared element is disclosed in ``meta.warnings``, never called
    clean. A resource whose structure has no functions, classes or imports (env://,
    sqlite://, mysql://, JSON/YAML files) is declined as not applicable, so it is not a
    schema- or config-drift check (BACK-1642, BACK-1689).
    """
    HELP_CLUSTER = 'Code Analysis'

    resource: str
    left_uri: str
    right_uri: str
    left_structure: Optional[Dict[str, Any]]
    right_structure: Optional[Dict[str, Any]]
    embedded_element: Optional[str] = None  # from diff://a.py:b.py/element; read by the CLI router

    ELEMENT_RESULT_TYPE = 'diff_element'  # verdict lives in 'change' (BACK-1637)

    LEGACY_INIT = False
    CLI_QUERY_FLAGS = respect_gitignore_flag()  # directory diffs walk (BACK-1386)
    CANONICAL_EMPTY_RESOURCE = ''
    # The declaration `reveal diff` and diff:// are both generated from (D20, BACK-2214): the resource is the pair,
    # ``reveal diff LEFT RIGHT`` or diff://LEFT:RIGHT, each side a path or a URI, with an optional /ELEMENT after the
    # right side; diff takes no control. A directory pair walks (the walk policy and --exclude apply).
    # diff's one control is the walk's exclude: any other keyword, URI key or flag is an invalid request naming it.
    BOUND_QUERY_CALL = True
    PARAM_SPECS: tuple = PARAM_SPECS
    RESOURCE_SPEC = RESOURCE_SPEC
    RESULT_TYPE = 'diff_comparison'
    # The pair's request answers the element its resource names (diff://L:R/ELEMENT): the type follows the resource,
    # which the scope path (``resource_path``) no longer spells, so the comparison's request admits the element's type.
    RESULT_TYPE_VARIANTS = {RESULT_TYPE: (ELEMENT_RESULT_TYPE,)}
    DEFAULT_FAIL_ON = 'none'
    FINDINGS_POLICIES = ('none',)

    @classmethod
    def uri_execution_facts(cls, resource: str):
        """Every pair shares D6: a side that does not exist, or an element neither side has, is an invalid request
        (exit 2); a side that could not be read is a failed analysis (exit 3)."""
        return cls.execution_facts

    @classmethod
    def uri_result_type(cls, resource: str) -> str:
        """The element's diff when the resource names one after its right side, else the comparison."""
        try:
            left, right = parse_diff_uris(resource.partition('?')[0])
        except ValueError:
            return cls.RESULT_TYPE
        return cls.ELEMENT_RESULT_TYPE if split_trailing_element(right, left)[1] else cls.RESULT_TYPE

    @classmethod
    def resource_path(cls, resource: str) -> str:
        """The filesystem path the pair names, for the walk's scope (--exclude, REVEAL_IGNORE) and the project config:
        the directory both local sides sit under, or the left local file when every local side is a file (a file pair
        has nothing to prune). A URI side (git://) names no working-tree path; a pair with no local side names none."""
        try:
            left, right = parse_diff_uris(resource.partition('?')[0])
        except ValueError:
            return resource
        right = split_trailing_element(right, left)[0]
        local = [side.removeprefix('file://') for side in (left, right)]
        local = [os.path.expanduser(side) for side in local if '://' not in side]
        if not local:
            return ''
        if all(os.path.isfile(side) for side in local):
            return local[0]
        absolute = any(os.path.isabs(side) for side in local)
        try:
            return os.path.commonpath([os.path.abspath(side) if absolute else os.path.normpath(side)
                                       for side in local]) or '.'
        except ValueError:  # sides on two Windows drives share no directory: the walk has no one root
            return ''

    @staticmethod
    def execution_facts(result):
        """Missing targets are invalid requests; failed required reads are analysis loss."""
        errors = result.get('meta', {}).get('errors', []) if isinstance(result, dict) else []
        cause = (FailureCause.INVALID_REQUEST if any(e.get('code') == 'invalid_request' for e in errors)
                 else FailureCause.ANALYSIS)
        # A file a side could not analyze, or read only through parser recovery, is lost evidence (D6, BACK-2680)
        lost = isinstance(result, dict) and lost_evidence(result.get('meta', {}).get('warnings'))
        return result_execution_facts(
            result, completeness=AnalysisCompleteness.INCOMPLETE if lost else AnalysisCompleteness.COMPLETE,
            failure_cause=cause)

    def __init__(self, resource: str = '', query: Optional[str] = None, *,
                 params: Optional[Dict[str, Any]] = None):
        """Initialize from the pair diff://LEFT:RIGHT[/ELEMENT] (``reveal diff LEFT RIGHT[/ELEMENT]``) names.

        Args:
            resource: ``LEFT:RIGHT``, each side a path or a URI, with an optional ``/ELEMENT`` after the right side
            query: The URI query, bound through the declaration: diff takes no control, so any key is an invalid request
            params: Already-bound or typed controls, in place of *query*

        Raises:
            TypeError: When no pair is given (the generic handler's no-argument pattern, V019)
            ValueError: When the pair has no ``:`` between two sides, or a control is given
        """
        self.query_params = bound_constructor_params(PARAM_SPECS, query, params)
        if not resource:
            raise TypeError("diff requires a pair: reveal diff LEFT RIGHT, or diff://LEFT:RIGHT")
        self.resource = resource
        # Two words (reveal diff LEFT RIGHT) are the sides as typed; one string is the pair as the URI spells it, which
        # parse_diff_uris splits (Windows drive letters and URI schemes included)
        parts: Tuple[str, ...] = getattr(resource, 'parts', ())
        # One side, or an empty one ('a.py:' resolved '' as the current directory), is a usage error: D6 exit 2
        # (it exited 3 as a failed analysis, or compared against '.') (BACK-2897)
        one_side = RequestValidationError(
            f"diff requires two sides: reveal diff LEFT RIGHT (one URI: diff://LEFT:RIGHT); got {str(resource)!r}. "
            "Example: reveal diff app.py backup/app.py")
        try:
            self.left_uri, self.right_uri = (parts[0], parts[1]) if len(parts) == 2 else parse_diff_uris(resource)
            self.right_uri, self.embedded_element = split_trailing_element(self.right_uri, self.left_uri)
        except ValueError:
            raise one_side from None
        if not self.left_uri or not self.right_uri:
            raise one_side
        self.left_structure = None
        self.right_structure = None

    @staticmethod
    def _parse_diff_uris(resource: str) -> Tuple[str, str]:
        """Parse left:right from diff resource string.

        Delegates to parsing.parse_diff_uris for backward compatibility.
        Tests may call this as DiffAdapter._parse_diff_uris().

        Args:
            resource: The resource string to parse

        Returns:
            Tuple of (left_uri, right_uri)

        Raises:
            ValueError: If parsing fails
        """
        return parse_diff_uris(resource)

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for diff:// adapter.

        Returns JSON schema for AI agent integration.
        """
        return _get_schema()

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for diff:// adapter.

        Help data loaded from reveal/adapters/help_data/diff.yaml
        to reduce function complexity.
        """
        return _get_help()

    def _sides(self, whole: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Both sides' structures. Each is judged before the pair is answered for either (BACK-3573): a side that is not
        there, or that reveal refuses, is the request's fault whatever the other one is; then a side that could not be
        read; then, where the *whole* sides are compared, a folder against a file (one element is found by its name,
        whatever file holds it); and only then is a pair declined because a side has nothing to compare."""
        structures, failures = [], []
        for uri in (self.left_uri, self.right_uri):
            try:
                structures.append(resolve_uri(uri))
            except Exception as error:  # boundary-ok: broad-except -- held while the other side is judged, and one is raised below: a side is any adapter's or analyzer's answer
                failures.append(error)
        if failures:
            raise min(failures, key=_failure_rank)  # the left one of two alike
        left, right = structures
        if whole:
            require_one_kind((self.left_uri, left), (self.right_uri, right))
        return require_comparable(left, self.left_uri), require_comparable(right, self.right_uri)

    def get_structure(self) -> Dict[str, Any]:
        """Get diff summary between two resources.

        Returns:
            {
                'type': 'diff',
                'left': {'uri': ..., 'type': ...},
                'right': {'uri': ..., 'type': ...},
                'summary': {
                    'functions': {'added': 2, 'removed': 1, 'modified': 3},
                    'classes': {'added': 0, 'removed': 0, 'modified': 1},
                    'imports': {'added': 5, 'removed': 2},
                    'interfaces': {...},  # any other category either side has
                },
                'diff': {
                    'functions': [...],  # Detailed function diffs
                    'classes': [...],    # Detailed class diffs
                    'imports': [...],    # Import changes
                    'interfaces': [...], # added/removed/modified by name
                },
                'meta': {'warnings': [{'type': 'not_compared', ...}]},  # only when needed
            }
        """
        from ...diff import compute_structure_diff

        if self.embedded_element:
            # diff://a.py:b.py/element names one element: the structure call answers it, as the CLI router does through
            # get_element (BACK-2764; the API answered the whole comparison).
            element = self.get_element(self.embedded_element)
            if element is None:
                raise ElementNotFoundError(self.embedded_element)
            return element

        # Resolve both URIs using existing adapter infrastructure
        left_struct, right_struct = self._sides(whole=True)

        # Compute semantic diff
        diff_result = compute_structure_diff(left_struct, right_struct)

        return ResultBuilder.create(
            result_type='diff_comparison',
            source=f"{self.left_uri} vs {self.right_uri}",
            source_type='runtime',
            contract_version=CONTRACT_VERSION,
            warnings=(self._uncompared_warnings(diff_result, left_struct, right_struct)
                      + self._unreported_warnings(diff_result, left_struct, right_struct)
                      + self._skipped_warnings(left_struct, right_struct)
                      + self._recovered_warnings(left_struct, right_struct)
                      + self._unlisted_warnings(left_struct, right_struct)
                      + self._hidden_warnings(left_struct, right_struct)) or None,
            data={
                'left': extract_metadata(left_struct, self.left_uri),
                'right': extract_metadata(right_struct, self.right_uri),
                'summary': diff_result['summary'],
                'diff': diff_result['details'],
            }
        )

    def _unreported_warnings(self, diff_result: Dict[str, Any], left_struct: Dict[str, Any],
                             right_struct: Dict[str, Any]) -> list:
        from .unreported import unreported_edits, unreported_warning
        warning = unreported_warning(*unreported_edits(
            diff_result, ((self.left_uri, left_struct), (self.right_uri, right_struct))))
        return [warning] if warning else []

    def _uncompared_warnings(self, diff_result: Dict[str, Any], left_struct: Dict[str, Any],
                             right_struct: Dict[str, Any]) -> list:
        """What the comparison could not see, so "no changes" is never a silent clean
        (BACK-1732): categories whose items have no name to match, and files that differ
        although no compared element does (a Python module-level constant is in no
        category; a body edit can stay under the function thresholds): a pair of single
        files, or each file two directory sides both analyzed with no reported change of
        its own (BACK-2854)."""
        warnings: list[Dict[str, Any]] = []
        if diff_result['not_compared']:
            warnings.append({
                'type': 'not_compared', 'field': 'categories',
                'message': (f"Categories not compared: {', '.join(diff_result['not_compared'])} "
                            "(their items have no name to match); they differ between the sides"),
            })
        categories = ', '.join(diff_result['summary'])
        reason = ("the change is outside every element (e.g. a module-level constant) or inside a body "
                  "below the change thresholds. Compare the text to see it")
        if is_directory_side(left_struct) and is_directory_side(right_struct):
            differing = self._files_differing_unreported(diff_result, left_struct, right_struct)
            if differing:
                shown = ', '.join(differing[:5]) + (f" and {len(differing) - 5} more" if len(differing) > 5 else '')
                warnings.append({
                    'type': 'not_compared', 'field': 'source', 'files': differing,
                    'message': (f"{len(differing)} file(s) differ between {self.left_uri} and {self.right_uri} "
                                f"in nothing diff:// compares ({categories}): {shown}; {reason}"),
                })
        elif not any(any(counts.values()) for counts in diff_result['summary'].values()):
            left, right = read_source_text(self.left_uri), read_source_text(self.right_uri)
            if left is not None and right is not None and left != right:
                warnings.append({
                    'type': 'not_compared', 'field': 'source',
                    'message': (f"{self.left_uri} and {self.right_uri} differ, but in nothing "
                                f"diff:// compares ({categories}): {reason}"),
                })
        return warnings

    @staticmethod
    def _files_differing_unreported(diff_result: Dict[str, Any], left_struct: Dict[str, Any],
                                    right_struct: Dict[str, Any]) -> list:
        """Files both directory sides analyzed whose text differs and that no reported change names."""
        reported = {entry.get('file') for entries in diff_result['details'].values()
                    for entry in entries if isinstance(entry, dict)}
        differing = []
        for rel in sorted(set(left_struct.get('files', ())) & set(right_struct.get('files', ()))):
            if rel in reported:
                continue
            left = read_source_text(directory_file_uri(left_struct, rel))
            right = read_source_text(directory_file_uri(right_struct, rel))
            if left is not None and right is not None and left != right:
                differing.append(rel)
        return differing

    def _hidden_warnings(self, left_struct: Dict[str, Any], right_struct: Dict[str, Any]) -> list:
        """A directory side whose walk .gitignore/--exclude emptied compares as empty: its elements
        read as all removed or all added, so the comparison names the cause (BACK-2848)."""
        warnings = []
        for side, uri, struct in (('left', self.left_uri, left_struct),
                                  ('right', self.right_uri, right_struct)):
            warning = hidden_entries_warning(struct.get('hidden_entries') or {}, struct.get('file_count', 1))
            if warning:
                warnings.append({**warning, 'field': side,
                                 'message': f"{side} side {uri}: {warning['message']}; it compares as empty"})
        return warnings

    def _skipped_warnings(self, left_struct: Dict[str, Any], right_struct: Dict[str, Any]) -> list:
        """Files a git directory side could not analyze: they are in neither side's element
        lists, so a file skipped on one side only reads as added or removed (BACK-1854)."""
        warnings = []
        for side, uri, struct in (('left', self.left_uri, left_struct),
                                  ('right', self.right_uri, right_struct)):
            skipped = struct.get('skipped_files') or {}
            if not skipped:
                continue
            names = sorted(skipped)
            shown = ', '.join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else '')
            warnings.append({
                'type': 'analysis_failed', 'field': side, 'count': len(names), 'files': names[:5],
                'failures': failure_records(skipped.items()),
                'message': (f"{len(names)} file(s) in {uri} could not be analyzed "
                            f"({', '.join(sorted({c.split(':', 1)[0] for c in skipped.values()}))}) -- "
                            f"their elements are missing from the {side} side, so the diff may show "
                            f"them as added or removed: {shown}"),
            })
        return warnings

    def _unlisted_warnings(self, left_struct: Dict[str, Any], right_struct: Dict[str, Any]) -> list:
        """Directories a side's walk could not list: everything in them reads as removed or added (BACK-3160)."""
        warnings = []
        for side, uri, struct in (('left', self.left_uri, left_struct),
                                  ('right', self.right_uri, right_struct)):
            warning = traversal_failed_warning(struct.get('unlisted') or (), Path(struct['path']) if 'path' in struct else None)
            if warning:
                warnings.append({**warning, 'field': side, 'message': f"{side} side {uri}: {warning['message']}"})
        return warnings

    def _recovered_warnings(self, left_struct: Dict[str, Any], right_struct: Dict[str, Any]) -> list:
        """Files whose syntax tree-sitter recovered from: their elements are what survived, so a file broken on one
        side only reads as added or removed, and one broken on both sides compares as "no change" (BACK-2680,
        COMMAND_MODEL 'Degraded input'). A file side is the one file; a directory side names its files."""
        warnings = []
        for side, uri, struct in (('left', self.left_uri, left_struct),
                                  ('right', self.right_uri, right_struct)):
            if is_directory_side(struct):
                paths = struct.get('recovered_files') or ()
            else:
                paths = (uri,) if struct.get('_has_errors') else ()
            warning = recovered_files_warning(paths)
            if warning:
                warnings.append({**warning, 'field': side,
                                 'message': f"{side} side {uri}: {warning['message']}"})
        return warnings

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get diff for a specific element (function, class, etc.).

        Args:
            element_name: Name of element to compare (e.g., 'handle_request')

        Keywords are accepted as the element contract has it, and handed to no side: each side's structure call
        takes none (one that takes no keyword answered a raw TypeError, BACK-2214).

        Returns:
            Detailed diff for that specific element, or None when neither side has it:
            the router fails the lookup (exit 1) and lists ``list_elements()``, as for any
            other element that does not exist (BACK-1639).
        """
        from ...diff import compute_element_diff

        left_struct, right_struct = self._sides()

        left_elem = find_element(left_struct, element_name)
        right_elem = find_element(right_struct, element_name)
        if left_elem is None and right_elem is None:
            return None

        result = compute_element_diff(left_elem, right_elem, element_name)
        if left_elem is not None and right_elem is not None:
            self._compare_bodies(result, (left_struct, left_elem), (right_struct, right_elem))
        # What a side could not analyze, parse cleanly or list may define the element too: disclosed, and the answer
        # incomplete (BACK-2910, BACK-3161).
        lost = (self._skipped_warnings(left_struct, right_struct) + self._recovered_warnings(left_struct, right_struct)
                + self._unlisted_warnings(left_struct, right_struct))
        # The whole answer, envelope included: a bare one had no ``meta`` when nothing was lost (BACK-3493).
        return cast(Dict[str, Any], ResultBuilder.create(
            result_type=result.pop('type'), source=f'diff://{self.resource}', source_type='runtime',
            contract_version=CONTRACT_VERSION, warnings=lost or None, data=result))

    def list_elements(self) -> list:
        """Element names on either side, left first: what a not-found lookup offers instead."""
        left, right = self._sides()
        return list(dict.fromkeys(element_names(left) + element_names(right)))

    def _compare_bodies(self, result: Dict[str, Any], left: Tuple[Dict[str, Any], Dict[str, Any]],
                        right: Tuple[Dict[str, Any], Dict[str, Any]]) -> None:
        """Fold a source-text comparison into a both-sides-present element diff.

        ``left`` and ``right`` are each side's (structure, element). Structural fields
        (signature, line count, complexity) miss body-only edits such as ``return 1`` ->
        ``return 10``. When both sources are readable and differ, the element is MODIFIED
        with a ``body`` change; when either is unreadable an "unchanged" verdict says so
        instead of claiming the elements are identical. A directory side's body is read
        from the file the element came from (BACK-2823).
        """
        (left_struct, left_elem), (right_struct, right_elem) = left, right
        left_uri = element_source_uri(self.left_uri, left_struct, left_elem)
        right_uri = element_source_uri(self.right_uri, right_struct, right_elem)
        old = read_element_source(left_uri, left_elem) if left_uri else None
        new = read_element_source(right_uri, right_elem) if right_uri else None
        if old is None or new is None:
            if result['change'] == 'unchanged':
                result['message'] = (f"Element '{result['name']}': signature and shape "
                                     "unchanged; body not compared (source unavailable)")
            return
        if old == new:
            return
        if result['change'] == 'unchanged':
            # A move is listed with the edit, as a modified element lists it (BACK-2281).
            result.update(change='modified', changes=result.pop('moved', {}), left=left_elem, right=right_elem)
            result.pop('message', None)
        result['changes']['body'] = {'old': old, 'new': new}

    def get_metadata(self) -> Dict[str, Any]:
        """Get metadata about the diff operation.

        Returns:
            Dict with diff metadata
        """
        return {
            'type': 'diff',
            'left_uri': self.left_uri,
            'right_uri': self.right_uri
        }
