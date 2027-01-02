"""Git repository inspection adapter.

Progressive disclosure for Git repositories with token-efficient output.
"""

import os
from pathlib import Path

from typing import Dict, Any, List, Optional, Tuple, Union

from ..base import ResourceAdapter, register_adapter, register_renderer
from ...errors import MissingResourceError, NotApplicableError, RequestValidationError
from ...utils.query import (
    parse_query_params,
    parse_result_control,
    ResultControl
)
from ...utils.query_binding import bound_constructor_params
from ...utils.query_parser import parse_where_filters, ResourceSpec, param_cli_flags, param_schema, QueryParams, filter_expression, mark_query_keys, peek_query_items
from ...utils.time_window import resolve_today

# Import modular components
from ...utils.path_utils import to_posix
from .renderer import GitRenderer
from . import refs, commits, files, queries
from .touches import path_touches
from .params import (COMMIT_FILTER_FIELDS, LIMIT, PARAM_SPECS, runtime_query, apply_aggregate_rows,
                     validate_resource_controls)
from .qualification import execution_facts, answer_requirement_error, qualify_source_evidence, portable_repository_paths


def _git_output_type(type_name: str, description: str, extra_props: dict) -> dict:
    base = {
        'contract_version': {'type': 'string'},
        'type': {'type': 'string', 'const': type_name},
        'source': {'type': 'string'},
        'source_type': {'type': 'string'},
        'meta': {'type': 'object'},
    }
    base.update(extra_props)
    return {'type': type_name, 'description': description,
            'schema': {'type': 'object', 'properties': base,
                       'required': ['contract_version', 'type', 'source', 'source_type', 'meta']}}

# Keys an answer has only in some requests: read ``jq '.element'`` as null without them.
_ELEMENT = {'type': 'string', 'description': 'With --element: the name as typed'}
_SHALLOW = {'type': 'boolean', 'description': 'true in a shallow clone, whose older history is not there; else absent'}
_SEARCH_LOST = {'type': 'array', 'description': 'With --where content~=TEXT when the changed-line search could not run; else absent'}
_TOTAL_MATCHES = {'type': ['integer', 'null'],
                  'description': 'Every matching commit, when the walk counted them all and lists fewer; else null'}
_AT_REF = {'path': {'type': 'string'}, 'ref': {'type': 'string'}}
_AT_COMMIT = {**_AT_REF, 'commit': {'type': 'string'}, 'commit_info': {'type': 'object'}}
_FILE_AT_COMMIT = {'source_type': {'type': 'string', 'const': 'file'}, **_AT_COMMIT,
                   'size': {'type': 'integer'}, 'lines': {'type': 'integer'}}
_PATH_HISTORY = {**_AT_REF, 'count': {'type': 'integer'}, 'commits': {'type': 'array'}, 'total_matches': _TOTAL_MATCHES,
                 'shallow_clone': _SHALLOW, 'warnings': _SEARCH_LOST}

# Held against real answers by tests/test_git_schema_page_back3554.py. ``error`` is on a failed answer of every type.
_SCHEMA_OUTPUT_TYPES = [
    _git_output_type('git_repository', 'Repository overview with branches, tags, and recent commits', {
        'source_type': {'type': 'string', 'const': 'directory'},
        'path': {'type': 'string'}, 'head': {'type': 'object'},
        'branches': {'type': 'object'}, 'tags': {'type': 'object'}, 'commits': {'type': 'object'},
        'stats': {'type': 'object'}, 'warnings': _SEARCH_LOST
    }),
    _git_output_type('git_ref', 'Branch/tag/commit history', {
        'ref': {'type': 'string'}, 'commit_info': {'type': 'object'}, 'commits': {'type': 'array'},
        'filter_applied': {'type': 'boolean'}, 'shallow_clone': _SHALLOW, 'warnings': _SEARCH_LOST
    }),
    _git_output_type('git_file_structure', 'File structure (functions, classes, imports) at specific ref', {
        **_FILE_AT_COMMIT,
        'structure': {'type': 'object'},
        'analyzer': {'type': 'object', 'description': 'Absent when no analyzer reads the file'},
        'relationships': {'type': 'object', 'description': 'As in the file view; absent when the file has none'}
    }),
    _git_output_type('git_file', 'File contents at specific ref (--detail raw)', {
        **_FILE_AT_COMMIT, 'content': {'type': 'string'}
    }),
    _git_output_type('git_file_history', 'File commit history', {**_PATH_HISTORY, 'element': _ELEMENT}),
    _git_output_type('git_directory_history', 'Directory commit history', _PATH_HISTORY),
    _git_output_type('git_file_diff', 'Unified changed-line diff at a ref versus its parent', {
        **_AT_COMMIT, 'diff_text': {'type': 'string'}, 'element': _ELEMENT
    }),
    _git_output_type('git_timeline', 'Bucketed commit/author counts over time for a file, directory, or repo', {
        'source_type': {'type': 'string', 'enum': ['file', 'directory', 'repository']},
        'path': {'type': ['string', 'null']}, 'ref': {'type': 'string'},
        'bucket': {'type': 'string', 'enum': ['week', 'month']},
        'buckets': {'type': 'array'},
        'commit_count': {'type': 'integer'}, 'distinct_author_count': {'type': 'integer'},
        'element': _ELEMENT, 'shallow_clone': _SHALLOW
    }),
    _git_output_type('git_file_blame', 'File blame with author attribution', {
        **_AT_REF, 'commit': _AT_COMMIT['commit'],
        'lines': {'type': 'integer'}, 'detail': {'type': 'string', 'enum': ['normal', 'full']},
        'hunks': {'type': 'array', 'description': 'Each with lines (start, count) and commit_info; clipped_lines with --element'},
        'file_content': {'type': 'array', 'description': "The file's lines"},
        'element': _ELEMENT,
        'element_range': {'type': 'object', 'description': 'With --element: the lines it covers, line_start and line_end'},
        'ignored': {'type': 'array', 'description': 'The commits left out (--ignore-commits, --auto-ignore); absent when none was'},
        'shallow_clone': _SHALLOW
    }),
    _git_output_type('git_ownership', 'Commit-share ownership for a file, directory, or repository', {
        'source_type': {'type': 'string', 'enum': ['file', 'directory', 'repository']},
        'path': {'type': 'string'}, 'ref': {'type': 'string'},
        'total_commits': {'type': 'integer'}, 'contributor_count': {'type': 'integer'},
        'primary_author': {'type': ['object', 'null']}, 'last_touch': {'type': ['string', 'null']},
        'authors': {'type': 'array'}, 'shallow_clone': _SHALLOW
    }),
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'git://.', 'description': 'Repository overview (branches, tags, commits)', 'output_type': 'git_repository'},
    {'uri': 'git://.@main', 'description': 'Branch/commit history', 'ref': 'main', 'output_type': 'git_ref'},
    {'uri': 'git://.@abc1234', 'description': 'Specific commit details', 'ref': 'abc1234', 'output_type': 'git_ref'},
    {'uri': 'git://src/app.py@v1.0', 'description': 'File structure at tag', 'ref': 'v1.0', 'output_type': 'git_file_structure'},
    {'uri': 'git://src/app.py@v1.0', 'description': 'File contents at tag', 'ref': 'v1.0', 'flags': '--detail raw', 'output_type': 'git_file'},
    {'uri': 'git://src/app.py', 'description': 'File commit history (50 commits)', 'flags': '--view history', 'output_type': 'git_file_history'},
    {'uri': 'git://src/app.py', 'description': 'File blame summary (contributors + key hunks)', 'flags': '--view blame', 'output_type': 'git_file_blame'},
    {'uri': 'git://src/app.py', 'description': 'File blame detailed (line-by-line)', 'flags': '--view blame --detail full', 'output_type': 'git_file_blame'},
    {'uri': 'git://src/app.py', 'description': 'Semantic blame (who wrote this function)', 'flags': '--view blame --element load_config', 'output_type': 'git_file_blame'},
    {'uri': 'git://src/app.py', 'description': 'Commit-share ownership of a file (primary author, contributors, last touch)', 'flags': '--view ownership', 'output_type': 'git_ownership'},
    {'uri': 'git://src/', 'description': 'Commit-share ownership of a directory', 'flags': '--view ownership', 'output_type': 'git_ownership'},
    {'uri': 'git://src/app.py', 'description': 'Monthly commit/author counts for a file', 'flags': '--view history --bucket month', 'output_type': 'git_timeline'},
    {'uri': 'git://src/', 'description': 'Weekly commit/author counts for a directory', 'flags': '--view history --bucket week', 'output_type': 'git_timeline'},
    {'uri': 'git://.', 'description': 'Monthly commit/author counts for the whole repo', 'flags': '--view history --bucket month', 'output_type': 'git_timeline'},
]

_SCHEMA_NOTES = [
    'Requires pygit2 library (pip install "reveal-cli[git]")',
    'Supports @ syntax for refs (branches, tags, commits)',
    'Options are flags after the resource: reveal git://path --view history (a query string exits 2 naming the flag)',
    'Semantic blame works with Python functions/classes'
]


# Check if pygit2 is available
try:
    import pygit2
    PYGIT2_AVAILABLE = True
except ImportError:
    PYGIT2_AVAILABLE = False
    pygit2 = None  # type: ignore[assignment]


def _query_parameter_items(query: Optional[Union[str, Dict[str, Any]]]) -> List[Tuple[str, Any]]:
    """Keep repeated raw keys until Git separates filters from operational controls."""
    if isinstance(query, str):
        return [item for part in query.split('&')
                for item in peek_query_items(parse_query_params(part))]
    return list(peek_query_items(query or {}))


def _absolute_directory_scope(directory: str) -> Tuple[str, Optional[str]]:
    """``(path, subpath)`` for an absolute directory: the repository, or a directory in its work tree.

    A directory below the work-tree root becomes the work tree plus the root-relative
    subpath, so every path view (ownership, history, blame, diff, the file view) answers
    for it exactly as its relative spelling does (BACK-1654), instead of for the whole
    repository (BACK-1690). The root itself, anything inside the git dir, and a bare
    repository stay the repository. Discovery is the call ``_open_repository`` makes;
    when it finds nothing or libgit2 refuses the repository, the directory stays the
    repository path and ``_open_repository`` reports that failure.
    """
    if not PYGIT2_AVAILABLE:
        return directory, None
    try:
        git_dir = pygit2.discover_repository(directory)
        workdir = pygit2.Repository(git_dir).workdir if git_dir else None
    except (pygit2.GitError, KeyError):  # reported by _open_repository on the same discovery
        return directory, None
    if not git_dir or not workdir:
        return directory, None
    target, root = Path(directory).resolve(), Path(workdir).resolve()
    if target == root or not target.is_relative_to(root) or target.is_relative_to(Path(git_dir).resolve()):
        return directory, None
    return workdir.rstrip('/\\'), target.relative_to(root).as_posix()


def _relative_target_scope(target: str) -> Tuple[str, Optional[str]]:
    """``(path, subpath)`` for a cwd-relative target: a repository root, else a path inside one.

    ``git://repo`` from the repo's parent names the repository, but parsed as the
    subpath ``repo`` of ``.`` it resolved to the work-tree root ``.``, which no commit
    touches (history: 0 commits, ownership: "Path not found", BACK-1760). A directory
    that ``_absolute_directory_scope`` (the BACK-1690 seam) reads as a repository
    stays the repository, spelled as typed so errors keep naming it; a directory below
    a work-tree root, a file and a path that does not exist stay a cwd-relative subpath.
    """
    if os.path.isdir(target):
        if _absolute_directory_scope(os.path.abspath(target))[1] is None:
            return target, None
    return '.', target


@register_adapter('git')
@register_renderer(GitRenderer)
class GitAdapter(ResourceAdapter):
    """
    Git repository inspection adapter.

    Provides progressive disclosure of Git repository structure:
    - Repository → Branches/Tags → Commits → Files → History/Blame

    Examples:
        git://.                    # Repository overview
        git://.@main               # Branch/commit history
        git://path/file.py@tag     # File at specific tag
        git://path/file.py --view history  # File history
        git://path/file.py --view blame    # File blame

    Requires: pip install "reveal-cli[git]"
    """
    HELP_CLUSTER = ('Code Analysis', 'Sessions & Docs')

    # every history (BACK-1645, BACK-3500); the repository overview nests its rows (BACK-2667)
    BUDGET_LIST_FIELD = ('commits', 'commits.recent')
    LEGACY_INIT = False
    BOUND_QUERY_CALL = True
    PARAM_SPECS = PARAM_SPECS
    RESOURCE_SPEC = ResourceSpec(walks=False, filesystem=False, address='@')  # git://app.py@main: @REF is an address
    RESULT_TYPE = 'git_repository'
    DEFAULT_FAIL_ON = 'none'
    FINDINGS_POLICIES = ('none',)
    LEGACY_CHECK_TRANSPORT = True
    execution_facts = staticmethod(execution_facts)
    def answer_requirement_error(self, result, expected_type, prior_facts=None):
        from .qualification import observation_counts, presentation_observations_error
        error = answer_requirement_error(result, expected_type, prior_facts)
        if error or result.get('error') or result.get('applicable') is False:
            return error
        if prior_facts is None:
            self._source_observations = observation_counts(result)
        return presentation_observations_error(result, self._source_observations)

    CLI_QUERY_FLAGS = {
        'since': 'since={value}', 'until': 'until={value}',  # BACK-1192
        **param_cli_flags(PARAM_SPECS),  # legacy --all lifts the history cap (BACK-1379)
        # --verbose is the legacy word verbose of detail (rule 4, BACK-2654); detail is view-scoped to --view blame.
    }

    @classmethod
    def result_type_at(cls, params, resource):
        from .qualification import selected_type
        return selected_type(cls._addressed(params, resource), params)

    @classmethod
    def _addressed(cls, params, resource):
        """What a bound request's resource names: its repository path, subpath and ref."""
        return cls._parse_resource_string(resource, inline_query=False,
                                          literal_paths=params._transport == 'typed')

    @classmethod
    def validate_request_at(cls, params, resource, args):
        """Before applicability judges the other controls, so a view with no file names that first (BACK-3500)."""
        from .qualification import refuse_view_without_its_path
        refuse_view_without_its_path(params, cls._addressed(params, resource)['subpath'])

    @classmethod
    def uri_result_type(cls, resource):
        from ...utils.query_binding import prepare_declared_params
        path, _, query = resource.partition('?')
        return cls.result_type_at(prepare_declared_params(PARAM_SPECS, query, 'uri'), path)

    @classmethod
    def validate_original_request(cls, params, resource):
        validate_resource_controls(params, cls._parse_resource_string(resource, inline_query=False)['subpath'])

    @classmethod
    def uri_execution_facts(cls, resource):
        return cls.execution_facts

    def _normalize_resource_parameter(self, resource: Optional[str],
                                       path: Optional[str]) -> str:
        """Normalize resource parameter handling backward compatibility.

        Args:
            resource: Resource string
            path: Backward compatibility path parameter

        Returns:
            Normalized resource string

        Raises:
            TypeError: If no resource provided
        """
        # Handle backward compatibility: path= parameter takes precedence
        if path is not None:
            resource = path

        # No-arg initialization should raise TypeError, not ValueError
        # This lets the generic handler try the next pattern
        if resource is None:
            raise TypeError("GitAdapter requires a resource path")

        return resource

    def _parse_and_initialize_attributes(self, resource: str, ref: Optional[str],
                                          subpath: Optional[str],
                                          query: Optional[Dict[str, Any]], *, inline_query=True, literal_paths=False) -> None:
        """Parse resource string or use explicit args to initialize attributes.

        Args:
            resource: Resource string or path
            ref: Git reference
            subpath: Path within repository
            query: Query parameters
        """
        # Parse resource string if it looks like a URI (has @ or is a file path)
        # This handles both "README.md@ref" and "README.md" (treated as subpath)
        # Also handles empty string from bare URIs like "git://"
        if subpath is None and resource is not None:
            # Parse resource string to extract path/subpath/ref
            parsed = self._parse_resource_string(resource, inline_query=inline_query, literal_paths=literal_paths)
            self.path = parsed['path']
            self._address_ref = parsed['address_ref']
            # A ref= keyword wins over an @ref in the resource string
            if ref is None:
                self.ref = parsed['ref']
            else:
                self.ref = ref
            self.subpath = parsed['subpath']
            # Merge parsed query with explicitly provided query; merging is not reading
            # (BACK-1537), so the merged dict keeps recording which keys a view reads.
            self.query: Dict[str, Any] = parsed['query']
            for key, value in peek_query_items(query or {}):
                self.query[key] = value
        else:
            # Old style: explicit arguments (all provided)
            self.path = resource
            self._address_ref = None
            self.ref = ref or 'HEAD'
            self.subpath = subpath
            self.query = query or {}

    def _separate_query_parameters(self) -> tuple:
        """Separate result control params from filter params.

        Returns:
            Tuple of (result_control_parts, filter_parts)
        """
        result_control_parts = []
        filter_parts = []

        # Routing a key is not reading it (BACK-1537): each key counts as used where it is
        # applied -- result control when a view reads the ResultControl, operational keys
        # when a view reads them, filters when parsed.
        for k, v in self._query_items:
            # Result control parameters
            if k in ['sort', 'limit', 'offset']:
                result_control_parts.append(f"{k}={v}")
            # Operational parameters (exclude from both)
            elif k in ['type', 'detail', 'element', 'ignore-commits', 'auto-ignore', 'raw', 'context',
                       'no_merges', 'merges', 'content', 'content~', 'bucket']:
                continue
            # ?ref= overrides the starting ref (alias for @ref in the URI)
            elif k == 'ref':
                self._join_address_ref(v)
                mark_query_keys(self.query, k)
            # ?since=YYYY-MM-DD — ergonomic alias for date>=YYYY-MM-DD
            # ?until=YYYY-MM-DD — ergonomic alias for date<=YYYY-MM-DD (BACK-1192,
            # symmetric with ?since= above — the CLI --until flag needs a target
            # to alias into; only date>= existed before this)
            elif k in ('since', 'until'):
                filter_parts.append(f"date{'>' if k == 'since' else '<'}={resolve_today(v)}")
                mark_query_keys(self.query, k)  # the filter parser records 'date'
            # Filter parameters (a key may already end with its operator: author~, date>). A part
            # with no '=' (`date>D`, `email!~x`) is a bare key; filter_expression keeps `=True` out
            # of its value (BACK-2213, BACK-2277).
            else:
                filter_parts.append(filter_expression(k, v))

        return result_control_parts, filter_parts

    def _initialize_result_control(self, result_control_parts: list) -> None:
        """Initialize result control from parts.

        Args:
            result_control_parts: List of result control parameter strings
        """
        result_control_query = '&'.join(result_control_parts)
        if result_control_query:
            _, self.result_control = parse_result_control(result_control_query)
        else:
            self.result_control = ResultControl()
        fields = vars(self.result_control)  # translating is not reading: the ledger still sees an unread limit
        if fields.get('limit') is not None and LIMIT.row_cap(fields['limit']) is None:
            fields.update(limit=None, uncapped=True)  # Caps row: limit=0 is every row

    def _initialize_query_filters(self, filter_parts: list) -> None:
        """Initialize query filters from parts.

        Args:
            filter_parts: List of filter parameter strings
        """
        # One filter per part, its value literal (BACK-2945). No fallback to "no filters": that would answer
        # an unfiltered query as if it were the filtered one (BACK-1059). A ValueError here fails the query.
        self.query_filters = parse_where_filters(filter_parts)

    def __init__(self, resource: Optional[str] = None,
                 query: Optional[Union[str, Dict[str, Any]]] = None, *,
                 ref: Optional[str] = None, subpath: Optional[str] = None,
                 path: Optional[str] = None, params=None):
        """
        Initialize Git adapter.

        Supports three initialization styles:
        1. Single resource string: GitAdapter("path/file.py@ref?type=history")
        2. The router's canonical call (BACK-907): GitAdapter("path/file.py@ref", "type=history")
        3. Keyword arguments: GitAdapter(path=".", ref="main", subpath="file.py", query={...})

        Args:
            resource: Either resource URI string or repository path (optional if path provided)
            query: The query string after '?', or an already parsed mapping. The second
                positional parameter is the query, never a ref: the router passes the query
                string there, and a query with no '=' (`?date>2026-01-01`) read as a ref was
                "Invalid ref" (BACK-2277).
            ref: Git reference (commit, branch, tag, HEAD~N)
            subpath: Path within repository (file or directory)
            path: Alias for resource (backward compatibility with tests)
        """
        # Normalize resource parameter
        resource = self._normalize_resource_parameter(resource, path)
        inline_query = resource.rsplit('?', 1)[1] if params is None and subpath is None and '?' in resource else ''
        explicit_items = _query_parameter_items(query)
        overridden = {key for key, _ in explicit_items}
        self._query_items = [(key, value) for key, value in _query_parameter_items(inline_query)
                             if key not in overridden] + explicit_items
        if isinstance(query, str):
            query = parse_query_params(query)

        # Parse and initialize attributes
        self._parse_and_initialize_attributes(resource, ref, subpath, query, inline_query=params is None,
                                              literal_paths=params is not None and getattr(params, '_transport', 'typed') == 'typed')
        legacy_query = '&'.join(filter_expression(key, value) for key, value in self._query_items)
        params = bound_constructor_params(PARAM_SPECS, legacy_query, params)
        validate_resource_controls(params, self.subpath)
        self.query_params = params
        self.query, self._query_items, self.aggregate_control = runtime_query(params)


        self.repo: Optional['pygit2.Repository'] = None

        # Parse query parameters
        result_control_parts, filter_parts = self._separate_query_parameters()

        # Initialize result control and filters
        self._initialize_result_control(result_control_parts)
        self._initialize_query_filters(filter_parts)

    def _join_address_ref(self, value: str) -> None:
        """``--ref``/``?ref=`` and the resource's ``@REF`` are one setting (COMMAND_MODEL "Conflicting values", ruling
        Q5): equal values are one, different values are an invalid request naming both."""
        if self._address_ref is not None and value != self._address_ref:
            raise RequestValidationError(f'ref {value} conflicts with @{self._address_ref} in the resource: the ref is '
                                         'set twice with different values; give it once')
        self.ref = value

    @staticmethod
    def _parse_resource_string(resource: str, *, inline_query=True, literal_paths=False) -> Dict[str, Any]:
        """Parse git resource string.

        Handles various git:// URI formats:
        - "." - current directory, default ref
        - ".@main" - current dir, main branch
        - "path/file.py@v1.0" - file at tag
        - "path/file.py?type=history" - file history
        - ".@HEAD~1/src/app.py?type=blame" - complex

        Args:
            resource: Resource string from URI

        Returns:
            Dict with path, ref, subpath, query
        """
        path = '.'
        ref = 'HEAD'
        address_ref = None  # the @REF the resource spells, if any (BACK-2616 Q5)
        subpath = None
        query: Dict[str, Any] = QueryParams()

        # Handle empty resource
        if not resource or resource == '':
            return {'path': path, 'ref': ref, 'subpath': subpath, 'query': query, 'address_ref': address_ref}

        # Extract query parameters first (?key=value)
        if inline_query and '?' in resource:
            resource, query_string = resource.rsplit('?', 1)
            query = parse_query_params(query_string)

        # Extract ref (@branch or @tag or @commit)
        if '@' in resource and not (literal_paths and os.path.exists(resource)):
            resource, ref = resource.rsplit('@', 1)
            address_ref = ref

        # What's left is path or subpath
        # Logic:
        #   "."             → repo root at CWD (bare overview)
        #   "/abs/repo"     → repo root at absolute path
        #   "/abs/repo/sub" → that directory of the repo, as "sub" from inside it (BACK-1690)
        #   "../other-repo" → repo root at relative path (no file extension heuristic)
        #   "./file.py"     → file path relative to CWD (strip leading ./)
        #   "path/file.py"  → file path relative to CWD
        if resource:
            if resource in ('.', './'):
                path = resource
                subpath = None
            elif resource.startswith('./'):
                # "./path/to/file.py" — a file path written with explicit ./ prefix
                path, subpath = _relative_target_scope(resource[2:])
            elif resource.startswith('/') or os.path.isabs(resource):
                # An absolute *directory* is the repo when it is the work-tree root,
                # else that directory of the repo (BACK-1690). An
                # absolute *file* path must be split into repo-dir + subpath, or
                # it silently falls through to a repo overview with the file and
                # @ref ignored — which then cascades into a bogus diff:// showing
                # every function removed (BACK-417). _repo_relative_subpath
                # converts the absolute subpath back to repo-root-relative.
                if os.path.isdir(resource):
                    path, subpath = _absolute_directory_scope(resource)
                else:
                    path = os.path.dirname(resource) or os.sep
                    subpath = resource
            else:
                # Resource looks like a file path, or a directory of the cwd's repo
                # or a repo root of its own (BACK-1760)
                path, subpath = _relative_target_scope(resource)

        return {'path': path, 'ref': ref, 'subpath': subpath, 'query': query, 'address_ref': address_ref}

    def _check_pygit2(self):
        """Check if pygit2 is available and provide helpful error."""
        if not PYGIT2_AVAILABLE:
            # One line (BACK-2320, Scott 2026-12-17: pygit2 stays the optional git extra for 1.0).
            raise ImportError('reveal git requires pygit2, the git extra: pip install "reveal-cli[git]"')

    def _open_repository(self) -> 'pygit2.Repository':
        """Open pygit2 repository. Lazy initialization."""
        self._check_pygit2()

        if self.repo is None:
            repo_path = None
            try:
                # Discover the repository from the target, not the cwd (BACK-1654)
                start = self._discovery_start()
                repo_path = pygit2.discover_repository(start)
                if not repo_path:
                    target = to_posix(os.path.normpath(os.path.join(self.path, self.subpath or '')))
                    if not os.path.lexists(os.path.join(self.path, self.subpath or '')):
                        # Not there at all: an invalid resource (exit 2), not a directory outside a
                        # repository, which keeps its genuine decline. A missing path inside a
                        # repository is still read at a ref (BACK-2533).
                        raise MissingResourceError(f"Path not found: {target}")
                    raise NotApplicableError(f"Not a git repository: {target}")
                self.repo = pygit2.Repository(repo_path)
            except (pygit2.GitError, KeyError) as e:
                raise ValueError(self._open_failure_message(e, repo_path)) from e
        return self.repo

    def _open_failure_message(self, cause: Exception, repo_path: Optional[str]) -> str:
        """Why the repository would not open, with the fix when libgit2 refused ownership.

        libgit2 won't open a repo owned by another UID (CVE-2022-24765): a bind-mounted
        host checkout read by a container user. Its own message names the refusal but not
        the remedy, so the router's one-line error was "Failed to open repository" with
        the cause only in a traceback nobody sees (BACK-1118).
        """
        detail = str(cause) or type(cause).__name__
        message = f"Failed to open repository: {self.path}: {detail}"
        if 'not owned by current user' in detail or 'safe.directory' in detail:
            repo_dir = (repo_path or self.path).rstrip('/\\')
            if repo_dir.endswith('.git'):  # libgit2 names the .git dir; trust its worktree
                repo_dir = os.path.dirname(repo_dir)
            message += (f"\nThe repository belongs to another user. Mark it trusted with: "
                        f"git config --global --add safe.directory {to_posix(repo_dir)}")
        return message

    def _discovery_start(self) -> str:
        """Where repository discovery begins: the target's nearest existing directory.

        A relative target parses as ``path='.'`` plus a cwd-relative ``subpath``
        (``repo/src`` from the repo's parent), so discovering from ``self.path`` alone
        looked at the cwd and missed the repo the target is in (BACK-1654). A subpath
        that no longer exists on disk (a deleted file read at a ref) climbs to the
        nearest directory that does.
        """
        candidate = os.path.abspath(os.path.join(self.path, self.subpath or ''))
        while not os.path.isdir(candidate):
            parent = os.path.dirname(candidate)
            if parent == candidate:
                break
            candidate = parent
        return candidate

    def _repo_relative_subpath(self, repo: 'pygit2.Repository') -> str:
        """Convert self.subpath (CWD-relative) to a repo-root-relative path.

        pygit2 tree/blame APIs require repo-root-relative paths. Returns the
        subpath unchanged for bare repos (no workdir).
        """
        git_subpath = self.subpath
        if repo.workdir:
            abs_file = os.path.abspath(os.path.join(self.path, self.subpath))
            repo_root = os.path.abspath(repo.workdir.rstrip('/\\'))
            git_subpath = os.path.relpath(abs_file, repo_root).replace(os.sep, '/')
        return git_subpath

    def get_structure(self) -> Dict[str, Any]:
        """The view of :meth:`_view_structure`, with repository paths as the caller spells them."""
        result = self._view_structure()
        result = qualify_source_evidence(portable_repository_paths(result, self.path))
        return apply_aggregate_rows(result, self.aggregate_control)

    def _view_subpath(self, repo: Any, query_type: Optional[str], content_pattern: Optional[str]) -> Dict[str, Any]:
        """A file or directory: its history, blame, diff, or content at the ref."""
        # Normalize subpath to be relative to the repo root, not CWD.
        # pygit2 tree/blame APIs require repo-root-relative paths.
        # self.path and self.subpath remain CWD-relative for filesystem ops
        # (historical semantic element reads resolve the selected Git blob).
        git_subpath = self._repo_relative_subpath(repo)

        # BACK-1225: 'log' (what overview:// sends for its "Recent changes"
        # section) is the same request as 'history' here -- it was never
        # recognized by this string check, so a directory subpath fell
        # through to the file-content branch below and failed with a
        # misdirected "git:// expects a file path" error blaming the
        # caller's syntax instead of this adapter's own missing alias.
        if query_type in ('history', 'log'):
            element_name = self.query.get('element')
            # Only labels the result (result_type/source_type): a file's and a directory's commits are found alike.
            subpath_is_dir = not element_name and os.path.isdir(
                os.path.join(self.path, self.subpath))
            element_text = (lambda commit: files._get_element_content_at_commit(
                repo, commit, git_subpath, element_name)) if element_name else None
            # --merges on is git log --full-history; omitted, a merge counts where git log lists it (BACK-3343).
            full = self.query.get('no_merges') in ('0', 'false', 'no')
            touches = path_touches(git_subpath, element_text, full=full)

            if 'bucket' in self.query:
                return files.get_file_timeline(
                    repo, self.ref, git_subpath, self.query,
                    commits.format_commit,
                    lambda cd: queries.matches_all_filters(cd, self.query_filters),
                    touches,
                    is_dir=subpath_is_dir,
                )

            result = files.get_file_history(
                repo, self.ref, git_subpath, self.query,
                self.result_control, self.query_filters,
                commits.format_commit,
                lambda cd: queries.matches_all_filters(cd, self.query_filters),
                touches,
                is_dir=subpath_is_dir,
            )
            files.require_history_target(repo, self.ref, git_subpath, element_name, result,
                                         filters=(self.query_filters, content_pattern), full=full)
            return result
        elif query_type == 'blame':
            return files.get_file_blame(
                repo, self.ref, git_subpath, self.query, self.path,
                lambda en, _path, _sub: files.get_element_line_range_at_ref(repo, self.ref, git_subpath, en)
            )
        elif query_type == 'diff':
            return files.get_file_diff(repo, self.ref, git_subpath, self.query)
        else:
            raw = self.query.get('raw') in ('1', 'true', 'yes')
            return files.get_file_at_ref(repo, self.ref, git_subpath, raw=raw,
                                         window=files.raw_window(self.query))

    def _view_structure(self) -> Dict[str, Any]:
        """
        Get repository structure using progressive disclosure.

        Returns different views based on what's specified:
        - No ref/subpath: Repository overview (branches, tags, recent commits)
        - With ref: Commit details or ref history
        - With subpath: File contents, history, or blame
        """
        repo = self._open_repository()

        # Check query type for special operations
        query_type = self.query.get('type', None)
        no_merges = self.query.get('no_merges') in ('1', 'true', 'yes')
        content_pattern = self.query.get('content~') or self.query.get('content') or None

        # Ownership works on a file, a directory, or the whole repo, so it is
        # routed before the subpath/ref branching below.
        if query_type == 'ownership':
            git_subpath = self._repo_relative_subpath(repo) if self.subpath else None
            return files.get_ownership(
                repo, self.ref, git_subpath, self.query, self.result_control
            )

        if self.subpath:
            result = self._view_subpath(repo, query_type, content_pattern)
            if self.query.get('element'):
                result['element'] = self.query['element']  # the name typed, on every view that reads one (BACK-3554)
            return result
        elif query_type == 'history' and 'bucket' in self.query:
            bucket = self.query.get('bucket', 'month')  # its declaration's choices bound it (BACK-2724)
            limit = LIMIT.row_cap(self.query.get('limit', 20000))
            return refs.get_ref_timeline(
                repo, self.ref, bucket,
                lambda repo, start_commit, _lim=limit, _nm=no_merges: \
                    commits.get_commit_timeline(
                        repo, start_commit, _lim,
                        commits.format_commit,
                        lambda cd: queries.matches_all_filters(cd, self.query_filters),
                        no_merges=_nm,
                    )
            )
        elif self.ref != 'HEAD' or query_type:
            return refs.get_ref_structure(
                repo, self.ref, self.query, self.query_filters,
                self.result_control,
                commits.format_commit,
                lambda cd: queries.matches_all_filters(cd, self.query_filters),
                lambda repo, start_commit, limit, _nm=no_merges, _cp=content_pattern: \
                    commits.get_commit_history(
                        repo, start_commit, limit,
                        commits.format_commit,
                        lambda cd: queries.matches_all_filters(cd, self.query_filters),
                        self.result_control,
                        self.query_filters,
                        no_merges=_nm,
                        content_pattern=_cp,
                    )
            )
        else:
            return commits.get_repository_overview(
                repo,
                refs.get_head_info,
                refs.list_branches,
                refs.list_tags,
                lambda repo, limit, _nm=no_merges, _cp=content_pattern: \
                    commits.get_recent_commits(
                        repo, limit,
                        commits.format_commit,
                        lambda cd: queries.matches_all_filters(cd, self.query_filters),
                        self.result_control,
                        self.query_filters,
                        no_merges=_nm,
                        content_pattern=_cp,
                    ),
                recent_limit=LIMIT.row_cap(self.query.get('limit', 10)),
            )

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """
        Extract specific element (commit, file, branch).

        Args:
            element_name: Name of element (commit hash, branch name, file path)
        """
        repo = self._open_repository()

        # Try as commit hash
        try:
            commit = repo.revparse_single(element_name)
            if isinstance(commit, pygit2.Commit):
                return commits.format_commit(commit, detailed=True)
        except (KeyError, pygit2.GitError):
            pass

        # Try as file path at current ref
        if '/' in element_name or '.' in element_name:
            old_subpath = self.subpath
            self.subpath = element_name
            try:
                result = files.get_file_at_ref(repo, self.ref, self.subpath)
                return result
            except ValueError:
                pass  # get_file_at_ref's "no such file at this ref"; fall through to return None
            finally:
                self.subpath = old_subpath

        return None

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for git:// adapter.

        Returns JSON schema for AI agent integration.
        """
        return {
            'adapter': 'git',
            'description': 'Git repository inspection with history, blame, and file tracking',
            'uri_syntax': 'git://<path>[/<subpath>][@<ref>] [--view VIEW] [--where EXPR]...',
            'query_params': param_schema(PARAM_SPECS),
            # The where fields (bare URI keys too), from the one declaration where reads (COMMAND_MODEL "Bare URI keys")
            'filter_fields': {field: {'type': kind, 'description': description}
                              for field, (kind, description) in COMMIT_FILTER_FIELDS.items()},
            'resource': GitAdapter.RESOURCE_SPEC.schema(),
            'elements': {},
            'cli_flags': [],
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for git:// adapter."""
        return {
            'name': 'git',
            'description': 'Explore Git repositories with progressive disclosure',
            'syntax': 'reveal git [path[@REF]] [--view VIEW] [--where EXPR]',
            'epilog': ('Views: history, blame, diff, ownership; omit --view for repository/file inspection.\n'
                       'blame needs a file and diff a file or directory; on a repository they exit 2.\n'
                       '--where repeats to AND commit predicates; content~=TEXT matches literal changed-line text.\n'
                       '--limit/--offset cap returned rows; --scan-limit bounds aggregate commit input (loss exits 3).\n'
                       'A legacy type= aggregate request binds its limit as scan-limit.\n'
                       '--detail raw reads historical file text. Git resolves paths in the requested revision.\n'
                       'A resource URI takes the same flags: reveal git://PATH[@REF] --view VIEW.'),
            'examples': [
                {'uri': 'git://.', 'description': 'Repository overview (branches, tags, commits)'},
                {'uri': 'git://.@main', 'description': 'Branch/commit history'},
                {'uri': 'git://.@abc1234', 'description': 'Specific commit details'},
                {'uri': 'git://src/app.py@v1.0', 'description': 'File structure at tag (functions, classes, imports)'},
                {'uri': 'reveal git://src/app.py@v1.0 --detail raw', 'description': 'File raw contents at tag'},
                {'uri': 'reveal git://src/app.py@abc1234 --view diff', 'description': 'What this commit changed in the file (vs parent)'},
                {'uri': 'reveal git://src/app.py@abc1234 --view diff --element load_config', 'description': 'Diff scoped to hunks touching a named element'},
                {'uri': 'reveal git://src/app.py@abc1234 --view diff --context 10', 'description': 'Diff with more context lines'},
                {'uri': 'reveal git://src/app.py --view history', 'description': 'File commit history (50 commits)'},
                {'uri': 'reveal git://src/app.py --view history --element load_config', 'description': 'Element-scoped history (only commits that changed this function)'},
                {'uri': 'reveal git://src/app.py --view blame', 'description': 'File blame summary (contributors + key hunks)'},
                {'uri': 'reveal git://src/app.py --view blame --detail full', 'description': 'File blame detailed (line-by-line)'},
                {'uri': 'reveal git://src/app.py --view blame --element load_config', 'description': 'Semantic blame (who wrote this function)'},
                {'uri': 'reveal git://src/app.py --view blame --ignore-commits 69b0093,f5fcac0', 'description': 'Blame suppressing noise commits (e.g. mass-formatting)'},
                {'uri': 'reveal git://src/app.py --view blame --element process_payment --ignore-commits 69b0093', 'description': 'Who really wrote this function, excluding a mass-format commit'},
                {'uri': 'reveal git://src/app.py --view blame --auto-ignore off', 'description': 'Raw blame: no .git-blame-ignore-revs, no noise heuristic'},
                {'uri': 'reveal git://src/app.py --view ownership', 'description': 'Commit-share ownership of a file (primary author, contributor count, last touch)'},
                {'uri': 'reveal git://src/ --view ownership', 'description': 'Commit-share ownership of a directory (aggregate over all files beneath it)'},
                {'uri': 'reveal git://. --view ownership', 'description': 'Commit-share ownership of the whole repository'},
                {'uri': 'reveal git://src/app.py --view ownership --merges on', 'description': 'Ownership including merge commits (excluded by default)'},
                {'uri': 'reveal git://. --where author=John', 'description': 'Filter commits by author name'},
                {'uri': "reveal git://. --where 'message~=bug'", 'description': 'Filter commits with "bug" in message (regex)'},
                {'uri': "reveal git://. --where author=John --where 'message~=fix'", 'description': 'Filter by author AND message'},
                {'uri': "reveal git://src/app.py --view history --where 'date>2026-01-01'", 'description': 'File history since a date (ISO format, operator form)'},
                {'uri': 'reveal git://src/app.py --view history --since 2026-01-01', 'description': 'File history since a date (--since, equivalent)'},
                {'uri': 'reveal git://src/app.py --view history --where author=John --since 2026-01-01', 'description': 'History since date AND by author'},
                {'uri': "reveal git://src/app.py --view history --where 'content~=MyClass'", 'description': 'Commits where the diff added or removed "MyClass" (pickaxe search)'},
                {'uri': "reveal git://. --where 'content~=AuditLog'", 'description': 'Repo-wide: find any commit whose diff contains "AuditLog"'},
                {'uri': 'reveal git://src/app.py --view history --merges off', 'description': 'File history excluding merge commits'},
                {'uri': 'reveal git://.@main --merges off', 'description': 'Branch history without merge noise'},
                {'uri': 'reveal git://src/app.py --view history --bucket month', 'description': 'Monthly commit/author counts for a file (is activity trending up or down?)'},
                {'uri': 'reveal git://src/ --view history --bucket week', 'description': 'Weekly commit/author counts for a directory'},
                {'uri': 'reveal git://. --view history --bucket month', 'description': 'Monthly commit/author counts for the whole repo'},
                {'uri': 'reveal git://. --view history --where author=John --bucket month', 'description': 'Monthly timeline filtered to one author'},
            ],
            'query_parameters': {
                'view': 'Operation: history, blame, diff or ownership (--view VIEW). blame needs a file and diff a file or directory: a repository has neither (exit 2). Omitted: the repository overview, a ref\'s history, or a file\'s structure at the ref.',
                'bucket': 'With --view history: "week" or "month" — buckets commits into periods (commit_count + distinct author_count per period) instead of returning a flat list. Works on a file, directory, or the whole repo. Rendering (bars, charts) is consumer-side.',
                'merges': 'on/off: include or exclude merge commits. Ownership excludes them by default (merges rarely represent authorship); every other commit list includes them. For a path, a commit counts when git log -- PATH lists it, and on counts what git log --full-history lists: every side branch, and each merge that differs from a parent.',
                'detail': 'For blame: full shows line-by-line (default normal). With no view on a file: raw returns its contents at the ref instead of its structure.',
                'element': 'For blame/diff/history: function/class name to scope output to that element (blame also takes a line range, L10-L20). For --view history, runs the analyzer at each commit — use --limit N on files with deep history.',
                'ignore-commits': 'For blame: commit hash prefixes to suppress, comma-separated or repeated (e.g. --ignore-commits 69b0093,f5fcac0). Any prefix length works — 4–7 chars is typical. Auto-ignore still applies unless --auto-ignore off.',
                'auto-ignore': 'For blame: on (default) or off. On suppresses the commits in .git-blame-ignore-revs and those the noise heuristic finds (mass formatting); off shows the raw blame, with or without --ignore-commits.',
                'context': 'For diff: number of context lines (default 3)',
                'limit': 'Returned rows (default: 10 recent commits, branches and tags for the repository view, 50 for history, 20 for refs); 0 = no cap. A cut history says so: "showing 50 of 51+" (at least 51).',
                'scan-limit': 'Commit-input budget for ownership and timelines (omitted: timeline 20,000, ownership unbounded; 0 = no budget). A cut that loses required history exits 3.',
                'sort': 'Order commits by a field: date, author, message (-field for descending). History is newest first without it; a sort reads all matching history before --limit cuts it.',
                'author': "--where field: author name (case-insensitive; ~= is a regex), e.g. --where 'author~=John'",
                'email': '--where field: author email (case-insensitive; ~= is a regex)',
                'message': '--where field: commit message (~= is a regex)',
                'hash': '--where field: a commit id or the first 4 or more characters of it (hash=a1b2c3d4e)',
                'date': "--where field: commit date — supports =, !=, >, <, >=, <= and a range =a..b with an ISO date or timestamp (e.g. --where 'date>2026-01-01'). A year, month or day bound is the whole period: date=2026-01-31 is any commit that day, date>2026-01 excludes January, date>=P and date<=P include it. A timestamp may use a space or T, and a zone (Z, +02:00) is converted to local time. --since/--until D are date>=D/date<=D, D being today (the local date), a period or a time; any other value exits 2. A where term on a field commits do not have (authr=x) exits 2 naming the fields.",
                'timestamp': "--where field: commit time in epoch seconds (e.g. --where 'timestamp>1767225600')",
                'content~': "Pickaxe search (--where 'content~=TEXT'): only commits where the diff added or removed the given string. Works on file history (--view history) and repo-wide (reveal git://. --where 'content~=X'). Independent of commit message wording.",
            },
            'notes': [
                'Requires pygit2: pip install "reveal-cli[git]"',
                'Read-only inspection (no write operations)',
                'Supports all Git references: commit hash, branch, tag, HEAD~N, etc.',
                'Use @ for ref specification: git://path@ref',
                'Options are flags after the resource: reveal git://path --view history',
                'Overview (git://.) shows 10 most recent items per category',
                'Use --limit N on history/element queries for more results (element history default: 50; consider --limit 20 for deep histories)',
                'Commit filtering: Use =, ~=, >, <, >=, <=, != operators',
                "Repeated --where terms AND: --where author=John --where 'message~=bug'",
                '~= uses substring regex match (e.g. message~=fix matches "fixes", "prefix-fix"). Use message~=\\bfix\\b for word-boundary match.',
                'For file-scoped history, use: reveal git://path/to/file.py --view history (not --log)',
            ],
            'see_also': [
                'reveal help://ast - Query code structure by complexity/size',
            ]
        }

    def get_metadata(self) -> Dict[str, Any]:
        """Get metadata about the resource.

        An open failure raises, as every other method does: ``NotApplicableError`` for
        "not a repository", ``ValueError`` for a repository libgit2 refuses (ownership /
        ``safe.directory``). It used to return metadata with no ``path`` for both, so
        callers read a refusal as "not a repository" (BACK-1845).
        """
        repo = self._open_repository()
        return {
            'type': 'git_repository',
            'path': repo.workdir or repo.path,
            'adapter': 'git',
        }
