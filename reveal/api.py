"""Public Python API for Reveal.

Provides programmatic access to Reveal's analysis without subprocess overhead.

Usage::

    from reveal import analyze, element, query, check

    # Read a file as `reveal myfile.py --format json` does: the outline is under "structure"
    doc = analyze("myfile.py")
    for fn in doc["structure"].get("functions", []):
        print(fn["name"], fn["line"])

    # One element, as `reveal myfile.py my_function --format json` prints it
    func = element("myfile.py", "my_function")
    print(func["content"])

    # Ask a noun, as `reveal calls myproject --callers main` does
    result = query("calls", "myproject", callers="main")

    # A resource is named by its URI and takes the same keywords
    history = query("git://myfile.py", view="history", limit=5)

    # Check code quality — returns list of Detection objects
    findings = check("myfile.py", select=["C", "M"])
    for f in findings:
        print(f.rule_code, f.message)
"""

import errno
import functools
import os
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, TypeVar, Union, cast

_Entry = TypeVar('_Entry', bound=Callable[..., Any])


def _api_exit(entry: _Entry) -> _Entry:
    """The API's exit for a spelling retired at the error stage (BACK-2803): the CLI exits 2 with the row's text, so the
    caller gets ``RequestValidationError`` with that text, as for every other exit 2, the ``RetiredSpellingError`` its
    cause. Mapped here, after the request: ``RetiredSpellingError`` is not a ``ValueError``, so no ``except ValueError``
    inside the request (the one around ``request_note``) takes the cut for a request that may go on.

    And for the mark of a file's name that text prints quoted: the caller's answer holds plain ``str`` (``plain_strings``, BACK-3315)."""
    @functools.wraps(entry)
    def answer(*args: Any, **kwargs: Any) -> Any:
        from .cli.invocation import RetiredSpellingError
        from .errors import AnalysisFailedError, RequestValidationError
        from .utils.shown_names import plain_strings
        try:
            return plain_strings(entry(*args, **kwargs))
        except AnalysisFailedError as failed:
            failed.result = plain_strings(failed.result)
            raise
        except RetiredSpellingError as retired:
            raise RequestValidationError(str(retired)) from retired
    return cast(_Entry, answer)


@_api_exit
def analyze(path: str, **kwargs: Any) -> Dict[str, Any]:
    """The JSON document ``reveal PATH --format json`` prints, for a file or a directory.

    ``analyze("app.py", head=5)`` is ``reveal app.py --head 5 --format json``: the same answer, run through the CLI's
    own path-read route, returned instead of printed (D21, BACK-2325). A file answers its envelope (``type``,
    ``contract_version``, ``source``, ``meta``, its outline under ``structure``); a directory answers its tree
    (``type`` ``directory_tree``, ``entries``).

    Args:
        path: The file or directory to read.
        **kwargs: The flags of ``reveal PATH`` with ``-`` written as ``_`` (``head=2``, ``range="2-4"`` or
            ``range=(2, 4)``, ``outline=True``, ``depth=1``, ``links=True``, ``link_type="external"``,
            ``respect_gitignore=False``); a flag that takes no value takes True. An unknown keyword raises
            ``UnsupportedOverrideError``, and so do the output options (``format``, ``output``), the modes that
            read no path (``check``, ``meta``) and an element's controls (``view``, ``section``): an element is
            :func:`element`'s.

    Each call is one host request, like :func:`query`.

    Returns:
        The CLI's JSON document. An incomplete answer (a directory with a file it could not read) is returned and
        says so in ``meta.warnings``, as the CLI's JSON does.

    Raises:
        PathNotFoundError: *path* does not exist (a ``RequestValidationError`` and still a ``FileNotFoundError``).
        RequestValidationError: Every request the CLI exits 2 on, with the CLI's message: no analyzer reads the file,
            a file that is not the document its type needs (a notebook that is not one, a ``.docx`` that is not a
            zip), an invalid value, a flag retired at its cut.
        UnsupportedOverrideError: An unknown keyword (also a ``TypeError``).
        AnalysisFailedError: A file whose analysis failed (an XML or notebook parse error), where the CLI exits 3;
            its ``result`` is the CLI's document. A file that could not be read raises its ``OSError``.

    Example::

        doc = analyze("mymodule.py")
        for fn in doc["structure"].get("functions", []):
            print(fn["name"], fn["line"])
    """
    from .cli.routing.typed import answer_path_read
    from .utils.invocation_log import log_scope
    from .utils.request_cache import host_request
    with host_request(), log_scope(to_stderr=False):
        return answer_path_read(path, kwargs)


@_api_exit
def element(
    path: str,
    name: str,
    **kwargs: Any,
) -> Optional[Dict[str, Any]]:
    """The JSON document ``reveal PATH NAME --format json`` prints: one element of a file, or one view of it.

    ``element("app.py", "load_config")`` is ``reveal app.py load_config --format json``, run through the CLI's own
    element route and returned instead of printed (D21, BACK-2325), so every element syntax the CLI reads answers:
    a name, ``Class.method``, ``:LINE`` or ``:START-END``, ``TYPE:N`` (the Nth of a kind, ``function:2``) and ``@N``.
    ``element("app.py", "load_config", view="boundary")`` is ``reveal app.py load_config --view boundary --format
    json`` (BACK-2627).

    Args:
        path: Path to the file.
        name: The element, as ``reveal PATH NAME`` names it.
        **kwargs: The flags of ``reveal PATH NAME`` with ``-`` as ``_``, as :func:`analyze` takes the path read's:
            the element views (``view="effects"``, ``in_loops=True``, ``kind=["if", "loop"]``, ``transitive=True``,
            ``depth=3``, ``nesting_depth=1``, ``range="9-14"``), the standalone operations (``inputs=True``,
            ``varflow="total"``, ``callsites="10-14"``, ``around=2`` on a ``:LINE``) and the element's slices
            (``head=2``). A flag that takes no value takes True. An old flag's keyword (``boundary=True``) raises, as the flag exits 2,
            naming its replacement. An unknown keyword raises
            ``UnsupportedOverrideError``, and so do the output options (``format``) and the modes that read no element.

    Each call is one host request, like :func:`query`.

    Returns:
        The element's document: ``"source"`` the path, ``"content"`` the extracted text, ``"line_start"``,
        ``"line_end"``, ``"name"``.

    Raises:
        ElementNotFoundError: Nothing in the file matches *name* (a ``RequestValidationError``), with the CLI's message.
        PathNotFoundError: *path* does not exist (a ``RequestValidationError`` and still a ``FileNotFoundError``).
        RequestValidationError: Every other request the CLI exits 2 on, with its message: no analyzer reads the file,
            a directory, a file that is not the document its type needs (a ``.docx`` that is not a zip), an invalid
            or unread control (``view="nope"``, ``head=2`` beside a view).
        UnsupportedOverrideError: An unknown keyword (also a ``TypeError``); a removed one says so in its RETIREMENTS row's words.
        AnalysisFailedError: The file's parse failed (an XML or notebook parse error), where the CLI exits 3; its
            ``result`` is the CLI's document. A file that could not be read raises its ``OSError``.

    Example::

        func = element("mymodule.py", "load_config")
        print(func["content"])
    """
    from .cli.routing.typed import answer_path_read
    from .utils.invocation_log import log_scope
    from .utils.request_cache import host_request
    _refuse_removed_keywords('element', kwargs)
    with host_request(), log_scope(to_stderr=False):
        return answer_path_read(path, kwargs, name)


def _refuse_removed_keywords(function: str, keywords: Dict[str, Any]) -> None:
    """A keyword whose ``python:<function>.<keyword>`` RETIREMENTS row says it was removed raises
    ``UnsupportedOverrideError`` in the row's words, as :func:`query` refuses a removed control
    (``_refuse_removed_controls``): the generic unknown-keyword list never stands in for the reason."""
    from .cli.invocation import RETIREMENTS
    from .errors import UnsupportedOverrideError
    for word in keywords:
        entry = RETIREMENTS.get(f'python:{function}.{word}')
        if entry is not None and entry.removed:
            raise UnsupportedOverrideError(f'unsupported control {word!r}: {entry.text}')


def _noted_answer(scheme: str, uri: str, overrides: Dict[str, Any], answer, element_note: Optional[str] = None):
    """Answer inside an invocation scope that notes every retired spelling the request uses, as the CLI does:
    RETIREMENTS is the one source (its scheme, parameters, values and typed keywords), and the notes reach the
    result's ``meta.warnings`` as the CLI's JSON carries them (BACK-2654; it used to note declared aliases only).
    A URI request that retires says it once, as the Python call that replaces it (BACK-2716): that note covers the
    per-key notes of the controls it renders. A request that says no request note (a resource URI with no query string)
    says each legacy keyword's own row: nothing else would. The answer carries what the request's query-key log
    recorded too (a parser's ``unknown_query_param``), as the CLI's JSON and the noun form do (``json_answer``).
    *element_note*: the row of a legacy element joined onto the URI (``_declared_element_uri``), said after the URI's
    own keys and before the request note, the CLI's order (BACK-2813)."""
    from .cli.invocation import (Invocation, invocation_scope, note_uri_spelling, request_noted,
                                 retirement_note, uri_retirement_keys)
    from .utils.json_utils import json_answer
    by_request = request_noted(scheme)
    says_request = _says_request_note(scheme, uri)
    keys = uri_retirement_keys(uri) + [f'param:{scheme.lower()}.{key}' for key in overrides]
    with invocation_scope(Invocation.parse(['reveal', uri]), retirements_to_stderr=False, form='python'):
        for key in keys:
            (note_uri_spelling if by_request and says_request else retirement_note)(key)
        if element_note:
            retirement_note(element_note)
        _note_retired_where_fields(scheme, uri, overrides)
        if by_request:
            _note_uri_request(scheme, uri, overrides)
        # The parser warnings, the retirement notes and every config_warning this invocation recorded (BACK-2659).
        return json_answer(answer())


@contextmanager
def _query_key_log(respect_gitignore: Optional[bool] = None) -> Iterator[None]:
    """The URI form's query-key log, as the CLI's dispatch (``ledger.dispatching``) and the noun form open one
    (BACK-2792): the reads it records let a declined answer name the given controls it never read
    (``control_unread_by_data``, BACK-2696), and a query parser's warning is kept for the answer, which carries it as
    the CLI's JSON does (``_noted_answer``). A given ``?respect_gitignore=`` (*respect_gitignore* not None) the answer
    never read is an ``unused_query_param`` there, as on the CLI's URI route (BACK-2742). Nothing is printed: the library
    API returns what it recorded in its result, as with its invocation warnings (``log_scope(to_stderr=False)``,
    BACK-2799). A request inside a caller's log joins it, as one inside a host request does: that log records the reads
    and owns its warnings."""
    from .cli.routing.ledger import unread_walk_policy
    from .utils.gitignore import gitignore_policy_reads
    from .utils.query_parser import collect_query_keys, query_key_recorder
    if query_key_recorder() is not None:
        yield
        return
    unused = unread_walk_policy(respect_gitignore is not None, gitignore_policy_reads())
    with collect_query_keys(warnings_to_stderr=False, unused_warnings=unused):
        yield


def _bound_uri_params(scheme: str, uri: str, overrides: Dict[str, Any]):
    """(declared adapter, resource, bound params, walk policy) of a declared noun's URI request with its keywords, bound
    as the answer's own path binds them; None for an undeclared scheme or a request binding rejects (the answer says
    why)."""
    from .cli.routing.declared import declared_adapter_class
    from .utils.gitignore import split_respect_gitignore
    from .utils.query_binding import apply_declared_overrides, prepare_declared_params
    adapter = declared_adapter_class(scheme)
    if adapter is None:
        return None
    # The walk policy is split off before binding, as the answer's own path does, and repeated as its flag.
    split, walk_policy = split_respect_gitignore(uri.partition('://')[2])
    resource, _, query = split.partition('?')
    try:
        params = apply_declared_overrides(adapter.PARAM_SPECS, prepare_declared_params(adapter.PARAM_SPECS, query, 'uri'),
                                          overrides)
    except (ValueError, TypeError):
        return None
    return adapter, resource, params, walk_policy


def _note_retired_where_fields(scheme: str, uri: str, overrides: Dict[str, Any]) -> None:
    """A where term on a retired field notes its row, as on the CLI (``note_retired_where_fields``, BACK-2613)."""
    bound = _bound_uri_params(scheme, uri, overrides)
    if bound is not None:
        from .cli.routing.declared import note_retired_where_fields
        note_retired_where_fields(scheme, bound[0].PARAM_SPECS, bound[2], 'uri')


def _says_request_note(scheme: str, uri: str) -> bool:
    """Whether a URI request says the one request note: an analysis-only scheme always, any other scheme when the URI
    spells a query string (a bare resource URI is no retiring request)."""
    from .adapters.base import get_adapter_class
    return bool(uri.partition('?')[2]) or bool(getattr(get_adapter_class(scheme), 'ANALYSIS_ONLY', False))


def _note_uri_request(scheme: str, uri: str, overrides: Dict[str, Any]) -> None:
    """The one note of a retiring URI request (``_says_request_note``), rendered from the request the URI and its
    keywords bind. An invalid request is not noted: the answer raises it."""
    from .cli.invocation import request_note
    from .cli.routing.canonical import render_uri_request
    from .cli.routing.declared import create_declared_parser
    if not _says_request_note(scheme, uri):
        return
    bound = _bound_uri_params(scheme, uri, overrides)
    if bound is None:
        return
    adapter, resource, params, walk_policy = bound
    parser = create_declared_parser(scheme)
    try:
        request_note(scheme, lambda form: render_uri_request(form, scheme, resource, params, parser=parser,
                                                             adapter=adapter, walk_policy=walk_policy),
                     query_only=not getattr(adapter, 'ANALYSIS_ONLY', False))
    except ValueError:
        return  # no canonical form (a control no flag spells, or one binding rejects): the answer says why, not this note


def _refuse_removed_controls(scheme: str, uri: str, overrides: Dict[str, Any]) -> None:
    """A control whose RETIREMENTS row says it was removed (no adapter reads it any more) is an unsupported control, and
    the refusal says why in the row's words (plan rule 7, BACK-2752): a URI key raises ``RequestValidationError`` and a
    typed keyword ``UnsupportedOverrideError``, as any key or keyword the noun does not declare does, before the request
    binds or names an element, so the generic list of supported controls never stands in for the reason. The CLI
    already refuses such a URI key with the row's text (``_note_retired_spellings``); no CLI flag spells a typed one."""
    from .cli.invocation import RETIREMENTS, uri_retirement_keys
    from .errors import RequestValidationError, UnsupportedOverrideError
    keys = [(key, RequestValidationError) for key in uri_retirement_keys(uri) if key.startswith('param:')]
    keys += [(f'param:{scheme.lower()}.{word}', UnsupportedOverrideError) for word in overrides]
    for key, error in keys:
        entry = RETIREMENTS.get(key)
        if entry is not None and entry.removed:
            raise error(f"unsupported control {key.partition('.')[2]!r}: {entry.text}")
    _refuse_retired_typed_values(scheme, overrides)


def _refuse_retired_typed_values(scheme: str, overrides: Dict[str, Any]) -> None:
    """A typed keyword whose value a ``value:`` RETIREMENTS row retires answers as that row does on the CLI (git
    ``detail=True`` is ``--detail true``: refused naming ``--detail full``; BACK-2737), so the URI form and the noun form
    agree. A boolean is spelled as the word the CLI flag would carry."""
    from .cli.invocation import RETIREMENTS, retirement_note
    for word, value in overrides.items():
        if isinstance(value, bool):
            spelled = 'true' if value else 'false'
        elif isinstance(value, str):
            spelled = value
        else:
            continue
        key = f'value:{scheme.lower()}.{word}={spelled}'
        if key in RETIREMENTS:
            retirement_note(key)


def _walk_scope(adapter_class: Any, resource: str, bound: Any):
    """(walk root, patterns) a declared walking noun's URI request publishes for its walk (COMMAND_MODEL "Walk
    exclusion", BACK-2730): the ``exclude`` it bound, from the URI or a keyword, joined with REVEAL_IGNORE and config
    ``ignore`` as the CLI's routes join them (``dispatch_scope``); none when the request names no exclusion."""
    from .utils.exclusions import dispatch_scope
    from .utils.query_parser import peek_query_items, split_exclude_param
    spec = getattr(adapter_class, 'RESOURCE_SPEC', None)
    if spec is None or not spec.walks:
        return None, []
    value = dict(peek_query_items(getattr(bound, 'query_params', None) or {})).get('exclude')
    patterns = [pattern for item in (value if isinstance(value, (list, tuple)) else [value])
                for pattern in split_exclude_param(item)]
    if not patterns:
        return None, []
    return dispatch_scope(_scope_path(adapter_class, resource), patterns)


def _scope_path(adapter_class: Any, resource: str) -> str:
    """The filesystem path a declared noun's URI *resource* names (its query string dropped), bound as the answer's own
    path binds it (``bind_resource_path``, then ``scope_path_of``: calls' ``path:name`` names ``path``)."""
    import os
    from .adapters.factory import scope_path_of
    from .utils.query_binding import bind_resource_path
    path = resource.partition('?')[0] or getattr(adapter_class, 'CANONICAL_EMPTY_RESOURCE', '.')
    spec = getattr(adapter_class, 'RESOURCE_SPEC', None)
    if spec is not None:
        path = bind_resource_path(spec, path, transport='uri', resolve=getattr(adapter_class, 'resource_path', None),
                                  validate_kind=False)
    return os.path.expanduser(scope_path_of(adapter_class, path))


def _query_declared_uri(scheme: str, uri: str, element_name: Optional[str],
                        controls: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from .cli.routing.declared import declared_adapter_class
    if declared_adapter_class(scheme) is None:
        return None
    from .cli.routing.typed import answer_declared_uri
    from .utils.invocation_log import log_scope
    from .utils.request_cache import host_request
    with host_request(), log_scope(to_stderr=False):
        return answer_declared_uri(uri, element_name, controls)


def _query_noun(noun: str, target: Optional[str], controls: Dict[str, Any]) -> Dict[str, Any]:
    """The noun form, in one host request and invocation log as the URI form (and an MCP tool call) is."""
    from .cli.routing.typed import answer_typed_request
    from .utils.invocation_log import log_scope
    from .utils.request_cache import host_request
    _refuse_removed_controls(noun, f'{noun}://', controls)
    with host_request(), log_scope(to_stderr=False):
        return answer_typed_request(noun, target, controls)


def _legacy_element(adapter_class: Any, scheme: str, element_name: Optional[str]) -> Optional[str]:
    """The RETIREMENTS row of a positional element a declared noun refuses as a retired spelling, or None. A declared
    noun reads no positional element: the CLI's refusal, before the adapter is built, never in get_element (V020: a
    missing element is None there); plugin subclasses keep forwarding (BACK-2687). A scheme whose element is a legacy
    spelling (``target:SCHEME.element``) answers it with its note (BACK-2767, BACK-2768): help:// and diff:// through
    the URI the CLI joins (``_declared_element_uri``, BACK-2813), reveal:// through get_element."""
    if not element_name:
        return None
    from .adapters.factory import uses_bound_query_call
    from .cli.invocation import element_retirement
    legacy = element_retirement(scheme)
    if legacy is None and uses_bound_query_call(adapter_class):
        from .adapters.base import unread_element_message
        from .errors import RequestValidationError
        raise RequestValidationError(unread_element_message(adapter_class, scheme, element_name))
    return legacy


def _declared_element_uri(scheme: str, uri: str, element_name: str) -> Optional[str]:
    """The URI a declared noun's legacy positional element names, joined as the CLI's declared route joins it
    (``legacy_element_resource``: ``diff://L:R`` and ``NAME`` are ``diff://L:R/NAME``, ``help://`` and ``quick`` are
    ``help://quick``), its query kept, so the request is answered by the route that answers the joined URI, as at the
    CLI: its walk exclusion, decline, failure mapping and envelope (D21, BACK-2813). None for a scheme the CLI answers
    otherwise (reveal://, whose element its get_element reads)."""
    from .cli.routing.declared import declared_adapter_class, legacy_element_resource
    if declared_adapter_class(scheme) is None:
        return None
    head, separator, query = uri.partition('?')
    joined = legacy_element_resource(scheme, head.partition('://')[2], element_name)
    return None if joined is None else f'{scheme}://{joined}{separator}{query}'


def _join_legacy_element(scheme: str, uri: str, element_name: Optional[str], legacy_element: Optional[str]):
    """(uri, element, legacy element row, element note) the request answers by: a declared noun's legacy element
    joined onto its URI (``_declared_element_uri``), no element left and its row the note the bound route says;
    otherwise the request as given."""
    joined = _declared_element_uri(scheme, uri, element_name) if legacy_element and element_name else None
    if joined is None:
        return uri, element_name, legacy_element, None
    return joined, None, None, legacy_element


@_api_exit
def query(
    noun_or_uri: str,
    target: Optional[str] = None,
    /,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Ask a noun about a target, or query a resource by its URI; returns the answer as a dict.

    ``query("calls", "src", callers="main")`` is ``reveal calls src --callers main --format json``: the same
    answer, run through the CLI's own dispatch, returned instead of printed (BACK-2717). Each keyword is the
    noun's long flag with ``-`` written as ``_`` (``test_framework=``; ``--from`` is ``**{"from": NAME}``); a
    flag that takes no value takes True. ``query("git://app.py@main", view="history", limit=5)`` names a resource by
    its URI. The noun or URI and the target are given by position only, so every keyword is the noun's own (BACK-3494).

    Args:
        noun_or_uri: A noun (``"calls"``, ``"imports"``, ``"ast"``, ``"metrics"``, ``"overview"``...), or the URI of a
            resource, ``scheme://resource``: ``"git://app.py@main"``, ``"claude://session/NAME"``,
            ``"sqlite://app.db/users"``, ``"json://data.json/key"``, ``"help://quick"``. A URI query
            (``?callers=main``) is the older spelling of the noun's keywords.
        target: With a noun, its target, the CLI's positional (``"src"``; omitted, the noun's default,
            usually ``"."``). With a URI, an element for an adapter whose ``get_element`` reads one (plugins and
            undeclared adapters); a declared noun reads no element and refuses it as an invalid request
            (``RequestValidationError``) naming the URI form, as at the CLI. A legacy element a noun retired is
            refused as the CLI refuses it, naming the replacement: ``query("help://", "quick")`` is
            ``help://quick``, ``query("diff://a.py:b.py", "f")`` is ``diff://a.py:b.py/f``.
        **kwargs: With a noun, its flags as keywords (above): an unknown keyword raises
            ``UnsupportedOverrideError``; an invalid request (a value outside its choices, a control the
            answer does not read, a target that matches nothing, a path that does not exist) raises
            ``RequestValidationError`` with the CLI's message, where the CLI exits 2; a failed analysis raises
            its cause, or ``AnalysisFailedError`` (its ``result`` is the CLI's document), where the CLI exits 3.
            An incomplete answer and findings are returned and say so in themselves, as the CLI's JSON does.
            Output options (``format``, ``output``, ``fail_on``) are not keywords: the answer itself is returned.
            With a URI: typed query controls. On a declared noun they bind as its URI query keys do and meet
            the same checks before analysis: an unknown keyword raises
            ``UnsupportedOverrideError``, and one the selected answer does not read raises
            ``UnreadControlError`` (OUTPUT_CONTRACT, "Ignored inputs"). Plugins and undeclared adapters
            forward them to ``get_structure()`` or ``get_element()``.
            Surface accepts type, source_only, by, depth and top; Contracts accepts
            abstract_only, implementations and implementations_limit.
            AST accepts where (a string or list of ANDed expressions), kind, view,
            builtins, reveal-type, sort, limit and offset, using the existing AST parser.
            Calls accepts its declared mode and analysis/presentation controls; mode
            validation uses the effective URI plus typed overrides. Imports accepts its
            declared view modes and analysis/presentation controls (False is not selected).
            Metrics accepts its declared controls (view, hotspots, top, code_only, the min_/max_
            thresholds, churn, since, no_merges, tests, summary_only, sort, limit and offset);
            operator filters such as lines>50 stay in the URI.
            Explicit values override
            validated URI controls; None selects the declared default.

    Each call is one host request with the MCP server's evidence lifetime: an edit
    made between two calls is seen by the second, and an unchanged tree's indexes are
    reused. Calls are serialized across threads.

    Returns:
        The answer dict; for a noun, the CLI's JSON document for the same request. A request that does not apply to its
        target (patches with no test files, git outside a repository) is no failure: a noun and a declared noun's URI
        return the declined document (``applicable: false``, the reason, a ``not_applicable`` warning), as the CLI
        exits 0 on it.

    Raises:
        ValueError: If the first argument is neither a noun nor a URI, or the URI's scheme is not supported.
        ImportError: If an optional dependency required by the adapter is missing.
        RequestValidationError: A ValueError for a request a declared noun cannot answer as written: an
            element, an unread control (``UnreadControlError``) or an unsupported keyword; with a noun or a
            declared noun's URI, every request the CLI exits 2 on (a missing path is ``PathNotFoundError``, still a
            ``FileNotFoundError``; a spelling retired at its cut says its row's text, the retirement its cause).
        TypeError: If a declared noun gets an unsupported keyword (``UnsupportedOverrideError`` is both), or the target
            is given as ``element_name=``, its keyword before 1.0.
        AnalysisFailedError: With a noun or a declared noun's URI, a failed analysis that raised no cause of its
            own (the CLI's exit 3); its ``result`` is the answer's document.

    Example::

        callers = query("calls", "src", callers="process_order", depth=2)
        biggest = query("ast", "src", kind="function", sort="-lines", limit=5)
        sessions = query("claude", "sessions")
        history = query("git://app.py", view="history", limit=5)
    """
    from . import adapters as _adapters  # noqa: F401 — triggers adapter registrations
    from .adapters.base import _default_from_uri, get_adapter_class

    if 'element_name' in kwargs:  # an adapter that ignores it would answer the whole resource for one element
        from .errors import UnsupportedOverrideError
        raise UnsupportedOverrideError(
            "unsupported control 'element_name': give the target as the second positional argument, query(NOUN_OR_URI, TARGET)")
    uri, element_name = noun_or_uri, target
    if "://" not in uri:
        return _query_noun(uri, element_name, kwargs)

    from .utils.gitignore import gitignore_scope, split_respect_gitignore

    scheme, resource = uri.split("://", 1)
    # A scheme at the error stage is refused before its parser or binder reads the rest, as on the CLI: their own
    # complaints (a required flag, an unknown key) must not answer for a retired spelling (BACK-2937).
    from .cli.invocation import RetiredSpellingError, refused_noun_row, retirement_note
    if refused_noun_row(scheme.lower()) is not None:
        try:
            retirement_note(f"scheme:{scheme.lower()}")
        except RetiredSpellingError as exc:  # name the caller's resource, not <path> (BACK-2971)
            raise exc.naming(resource.split('?', 1)[0]) from None
    # BACK-1386: same ?respect_gitignore= handling as the CLI's handle_uri.
    resource, respect_gitignore = split_respect_gitignore(resource)
    adapter_class = get_adapter_class(scheme)
    if adapter_class is None:
        from .cli.invocation import current_schemes
        supported = ", ".join(f"{s}://" for s in current_schemes(requests=True))
        raise ValueError(
            f"Unsupported URI scheme: {scheme}://\n"
            f"Supported schemes: {supported}"
        )

    _refuse_removed_controls(scheme, uri, kwargs)
    declared_result = _query_declared_uri(scheme, uri, element_name, kwargs)
    return declared_result if declared_result is not None else _query_undeclared_uri(
        adapter_class, scheme, uri, resource, element_name, respect_gitignore, kwargs)


def _query_undeclared_uri(
    adapter_class: Any,
    scheme: str,
    uri: str,
    resource: str,
    element_name: Optional[str],
    respect_gitignore: Optional[bool],
    kwargs: Dict[str, Any],
) -> Dict[str, Any]:
    from .adapters.base import _default_from_uri
    from .adapters.factory import _canonical_init, uses_bound_query_call
    from .utils.gitignore import gitignore_scope, split_respect_gitignore
    legacy_element = _legacy_element(adapter_class, scheme, element_name)
    # A declared noun's legacy element joins its URI as on the CLI and takes the bound route below (its row noted by
    # _noted_answer).
    uri, element_name, legacy_element, element_note = _join_legacy_element(scheme, uri, element_name, legacy_element)
    resource, respect_gitignore = split_respect_gitignore(uri.split("://", 1)[1])

    from .utils.request_cache import host_request
    from .utils.invocation_log import answer_is_json, log_scope
    from .cli.routing.uri import _echo_source

    def _spelled(result: Dict[str, Any]) -> Dict[str, Any]:
        """``source`` as the caller named the target, as the CLI's URI route reports it (BACK-1366)."""
        _echo_source(result, adapter_class, resource)
        return result

    # One host request, as an MCP tool call is: owner-registered caches (the calls
    # indexes among them) are reset or revalidated against the tree first (BACK-2093).
    # One invocation log for the whole call, so a config problem met while the adapter is
    # built reaches the answer as the CLI's JSON carries it (BACK-2659).
    # One query-key log, as the CLI's dispatch opens: what the answer read and what its parsers warned (BACK-2792).
    with host_request(), log_scope(to_stderr=False), gitignore_scope(respect_gitignore), _query_key_log(respect_gitignore):
        # The answer is a JSON document, so its diagnostics are in it and a per-file stderr line is not printed, as
        # with --format json and the noun form (BACK-2799).
        answer_is_json(True)
        if uses_bound_query_call(adapter_class) and legacy_element is None:
            bound = _canonical_init(adapter_class, resource, overrides=kwargs)

            def bound_answer(bound=bound):
                from .utils.exclusions import exclusion_scope
                with exclusion_scope(*_walk_scope(adapter_class, resource, bound)):  # the URI's exclude (BACK-2730)
                    result = bound.get_structure()
                facts_of = getattr(type(bound), 'execution_facts', None)
                if callable(facts_of) and isinstance(result, dict):
                    from .utils.results import note_completeness
                    note_completeness(result, facts_of(result))
                return result
            bound_result: Dict[str, Any] = _noted_answer(scheme, uri, kwargs, bound_answer, element_note)
            return _spelled(bound_result)
        # Only a class's own declaration adopts the check, as with BOUND_QUERY_CALL: a plugin subclass that inherits
        # PARAM_SPECS keeps forwarding its keywords to its own structure call.
        declarations = vars(adapter_class).get('PARAM_SPECS') if isinstance(adapter_class, type) else None
        if (not element_name or legacy_element) and kwargs and declarations is not None:
            # A declared noun whose structure call takes the overrides itself: an undeclared one is the same invalid
            # request, with the same message, as on a bound noun (rule 3, BACK-2654).
            from .utils.query_binding import reject_unsupported_overrides
            reject_unsupported_overrides(declarations, kwargs)
        if isinstance(adapter_class, type) and hasattr(adapter_class, "from_uri"):
            adapter = adapter_class.from_uri(scheme, resource, element_name)
        else:
            adapter = _default_from_uri(adapter_class, scheme, resource, element_name)

        if element_name:
            def element_answer():
                if legacy_element:
                    from .cli.invocation import retirement_note
                    retirement_note(legacy_element)  # inside the scope, so it reaches meta.warnings
                return adapter.get_element(element_name, **kwargs)
            result = _noted_answer(scheme, uri, kwargs, element_answer)
            if result is None:
                raise ValueError(f"Element {element_name!r} not found in {uri}")
            return _spelled(result)

        structure: Dict[str, Any] = _noted_answer(scheme, uri, kwargs, lambda: adapter.get_structure(**kwargs))
        return _spelled(structure)


def check(
    path: str,
    select: Union[str, Sequence[str], None] = None,
    ignore: Union[str, Sequence[str], None] = None,
) -> List:
    """Run quality checks on a file.

    Equivalent to ``reveal check myfile.py --severity low`` at the CLI, but returns a list of
    :class:`~reveal.rules.base.Detection` objects instead of printing them. A list cannot say that the check did not
    happen, so a check the CLI exits 2 or 3 on raises: an empty list means the file was checked and is clean.

    Args:
        path: Path to the file to check.
        select: Rule codes or prefixes to include (e.g. ``["C", "M101"]``, or ``"C,M101"`` as ``--select`` takes it).
            When ``None`` all applicable rules run, but I002, which reads the whole project: select it by name.
        ignore: Rule codes or prefixes to exclude (e.g. ``["E501"]``); an empty list or tuple excludes none, and ``""`` raises.

    Returns:
        List of :class:`~reveal.rules.base.Detection` objects.  Each has
        ``.rule_code``, ``.message``, ``.line``, ``.column``, ``.severity``,
        and ``.suggestion`` attributes.  Call ``.to_dict()`` for JSON-safe output.

    Each call is one host request, like :func:`query`: an edit made between two calls is
    seen by the second, including by project-wide rules such as I002.

    Raises:
        FileNotFoundError: If *path* does not exist on disk. A file that could not be read raises its ``OSError``.
        RequestValidationError: *path* is blank, *select* or *ignore* names a rule reveal does not have, *select* names
            none, or no analyzer reads the file, with the CLI's message.
        AnalysisFailedError: The file could not be checked in full, where the CLI exits 3: it did not parse, a rule
            crashed, or a project-wide scan a rule needs was cut or lost a file. Its ``result`` is the CLI's document,
            the findings there were included. D005 compares the file with its neighbours, so a neighbour that does not
            parse raises too: ``ignore=["D005"]``, or a *select* without it, leaves the neighbours out.

    Example::

        findings = check("mymodule.py", ignore=["E501"])
        errors = [f for f in findings if f.severity.value == "high"]
    """
    from .checks import check_source, file_check_answer
    from .errors import AnalysisFailedError, AnalyzerNotFoundError, CONFIG_FAILURES, RequestValidationError
    from .file_handler import analyzer_class_for
    from .registry import not_analyzed
    from .utils.causes import failure_cause
    from .utils.request_cache import host_request
    from .utils.shown_names import plain_strings

    if not str(path).strip():
        raise RequestValidationError('PATH is blank: give it a value')
    if not Path(path).exists():
        raise FileNotFoundError(f"File not found: {path}")
    if Path(path).is_dir():
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(path))
    path_str = str(path)

    # One host request, as query() and an MCP tool call are: project-wide rule memos
    # (I002's import graph among them) are revalidated against the tree first (BACK-2093).
    with host_request():
        ignores_nothing = not ignore and not isinstance(ignore, str)  # None, or an empty list or tuple
        selected, ignored = _rules_named(select), _rules_named(None if ignores_nothing else ignore)
        analyzer_class = analyzer_class_for(path_str, True)
        if analyzer_class is None:
            raise RequestValidationError(AnalyzerNotFoundError(path_str, not_analyzed=not_analyzed(path_str)).message)
        try:
            checked = check_source(analyzer_class(path_str), path_str, selected, ignored)
        except (OSError, RequestValidationError, *CONFIG_FAILURES):
            raise
        except Exception as error:  # boundary-ok: broad-except -- an analyzer is arbitrary per-language code; its failure is raised as the one a failed analysis has
            raise AnalysisFailedError(f'{path_str}: {failure_cause(error)}') from error
        if checked.incomplete:
            raise AnalysisFailedError(checked.why_incomplete(), file_check_answer(checked))
        return [replace(found, **plain_strings(vars(found))) for found in checked.detections]


def _rules_named(given: Union[str, Sequence[str], None]) -> Optional[List[str]]:
    """A rule selection as the CLI judges ``--select``: ``RequestValidationError`` for a rule reveal does not have, or for
    none at all. None: no selection was given."""
    from .errors import RequestValidationError
    from .rules import known_patterns
    if given is None:
        return None
    try:
        return known_patterns(given.split(',') if isinstance(given, str) else given, names_one=True)
    except ValueError as error:
        raise RequestValidationError(str(error)) from None
