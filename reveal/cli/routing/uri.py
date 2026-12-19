"""URI adapter dispatch for reveal CLI.

Handles routing from URI schemes (env://, ast://, help://, etc.)
to the appropriate adapter + renderer pair.
"""

import logging
import os
import re
import sys
from argparse import Namespace
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Callable, Dict, Iterable, Iterator, List, NoReturn, Optional, Sequence, Tuple, cast

from ...errors import (ConfigLoadError, ConfigValidationError, ElementNotFoundError, MissingResourceError,
                       NotApplicableError, RequestValidationError, TestLayoutValidationError, UnreadControlError)
from ...adapters.base import unread_element_message
from ...rendering.base import emit_rendered
from ...reveal_types import CONTRACT_VERSION, RevealResult
from ...utils import print_json_result, write_also_json
from ...utils.invocation_log import current_log
from ...utils.json_utils import attach_provenance, write_requested_artifact
from ...utils.path_utils import to_posix
from ...utils.warning_render import render_meta_warnings
from ...display.formatting import print_result_control_notes
from ...utils.results import (ExecutionFacts, FailureCause, Outcome, ResultBuilder, echo_source,
                             dotted_holder, failure_execution_facts, grouped_rows, note_truncation, outcome_of, regroup_rows,
                             restate_shown_counts, slice_items, text_view, truncations_of)
from ..invocation import RetiredSpellingError, uri_retirement_keys
from .flag_specs import exclude_fragment, inject_query_flags, reject_unreceived_controls, strip_result_control_keys
from .ledger import FlagLedger, complete, delegate, ledger_of, mark, peek
from .formats import declared_output_formats, require_supported_format
from reveal.utils.lines import split_lines

logger = logging.getLogger(__name__)


@dataclass
class Answer:
    """One URI query's answer, before anything is printed (BACK-1554).

    ``kind`` is the call that produced ``result``: 'structure', 'element', 'check', or
    'router' when the router built it (the adapter raised, declined, or has no such
    element). ``emit`` prints it the way the CLI does and exits as its outcome says.
    handle_uri emits; the --stdin document reads ``result`` and aggregates, so both answer a URI
    through the same resolution.

    ``printer`` is called with the answer it prints, so it never closes over the answer: a
    printer that did formed a reference cycle that kept the answer and its adapter alive past
    the request, until a garbage collection on another MCP thread finalized the adapter (a
    SQLite connection closed off its thread) inside a later call's captured stderr (BACK-2674).
    """
    result: Any
    kind: str
    printer: Callable[..., None]
    execution_facts: Optional[ExecutionFacts] = None
    exception: Optional[Exception] = field(default=None, repr=False)
    public_diagnostic: Optional[str] = None
    # The request's own validation error behind an invalid-request answer (UnreadControlError...), kept apart from
    # ``exception``, which MCP reads as an internal failure: the noun form of api.query raises it (BACK-2720).
    request_error: Optional[RequestValidationError] = field(default=None, repr=False)
    private_diagnostic: Optional[str] = field(default=None, repr=False)
    # The JSON document this answer prints with --format json, when its renderer builds that document from more than
    # ``result`` (a file's envelope, BACK-2325): called only by a reader that wants the document (the Python API), never
    # by emit, so a text answer never builds it. None: the document is json_answer(result); a callable that returns None:
    # the answer prints no JSON document (--related-flat prints paths). Like ``printer``, it must not close over the
    # answer (BACK-2674).
    document: Optional[Callable[[], Optional[Dict[str, Any]]]] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.request_error is not None:
            self.request_error = _detached(self.request_error)

    def emit(self, **options: Any) -> None:
        # The open invocation log keeps the last answer (one, so a long --stdin run holds no list of results), and a
        # host running the CLI's own dispatch (MCP reveal_run) maps the CLI's outcome facts instead of deciding one
        # itself (COMMAND_MODEL "Transports").
        log = current_log()
        if log is not None:
            log.last_answer = self
        self.printer(self, **options)


def _detached(error: RequestValidationError) -> RequestValidationError:
    """*error* without its traceback, context or cause: the same class, message and attributes (what api.query raises),
    holding no frame, since a frame between the raise and the router can reference the Answer that keeps the error, a
    cycle that outlives the request (BACK-2674). A copy, so the caller's exception keeps its traceback."""
    import copy
    try:
        kept = copy.copy(error)
    except (TypeError, copy.Error):  # a constructor that rejects its own args: strip the error itself in place
        kept = error
    kept.__traceback__ = None
    kept.__context__ = kept.__cause__ = None
    return kept


class _Answered(Exception):
    """Ends resolution with a result the router built (_fail, _decline). _answer turns it
    into the query's Answer, so a query that stops early is answered like one that ends."""

    def __init__(self, result: RevealResult, detail: Optional[Callable[[], None]] = None,
                 exception: Optional[Exception] = None, execution_facts: Optional[ExecutionFacts] = None,
                 test_layout_failure: bool = False, request_error: Optional[RequestValidationError] = None):
        super().__init__(result.get('error') or result.get('reason'))
        self.result = result
        self.detail = detail
        self.exception = exception
        self.execution_facts = execution_facts
        self.test_layout_failure = test_layout_failure
        # Detached here, not only on the Answer: the router's frame that builds the Answer would otherwise hold the
        # raised error, whose traceback reaches that frame back through f_back (BACK-2674).
        self.request_error = _detached(request_error) if request_error is not None else None


class UriUsageError(Exception):
    """The query is malformed before any adapter is chosen: no ``://``, an unknown scheme.
    handle_uri prints it on stderr and exits 2, an invalid invocation (D6; it exited 1, the
    findings code, until BACK-2532). resolve_uri raises it so a batch records the error and
    goes on."""

    def __init__(self, message: str, hint: str = '', exit_code: int = 2):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.exit_code = exit_code


def _call_adapter(call: Callable[[], Any], scheme: str, resource: str,
                  adapter_class: Any = None, *, classify_validation=False, adapter: Any = None,
                  result_type: Optional[str] = None) -> Any:
    """Run one call into an adapter; what it raises becomes a result like any returned one.

    Every call the router makes into an adapter goes through here: constructing it,
    --base-path, check(), get_element(), get_structure() and post_process(). A raise ends
    the query as a failed result (legacy exit 1), and a NotApplicableError as a not-applicable one
    (exit 0, BACK-1210). Qualified operations supply explicit analysis/validation facts,
    so both read the same as a returned result: one stderr line, one
    JSON envelope, --also-json written. Each site used to catch for itself, print its own
    error line (three spellings) and hand-build its own envelope, so a raised error printed
    twice in text, carried contract_version 1.0 and source_type 'file', and wrote no
    --also-json (BACK-1553). The result leaves as an _Answered, not an exit, so stdin
    the --stdin document gets it as a result too (BACK-1554). *adapter* is the instance being called, if any: a decline names the
    declared controls it gave and never read (BACK-2696). *result_type* is the type the failed result keeps, when the
    owner predicts its answer's identity (``uri_result_type``); without one it is the scheme.
    """
    try:
        return call()
    except RetiredSpellingError:
        # A spelling at the error stage that the owner recognizes as it binds (help://search/TERM, BACK-2773) ends the
        # request as every retired spelling does: exit 2 with its text, no answer (main.run_contained), not a failed one.
        raise
    except NotApplicableError as e:
        _decline(scheme, resource, e.reason, adapter_class, adapter)
    except ElementNotFoundError as e:
        if adapter is None:
            _fail(scheme, resource, str(e), adapter_class=adapter_class, result_type=result_type, code='element_not_found',
                  request_error=e, failure_cause=FailureCause.INVALID_REQUEST)
        # An element the resource names (diff://a.py:b.py/nope) misses as a named element does: its names listed.
        _fail_element_not_found(adapter, e.element, None, resource, scheme, request_error=e)
    except Exception as e:  # boundary-ok: broad-except -- the router's boundary for every adapter: the query ends as a failed result via _fail, exit 1
        logger.debug('%s:// adapter call raised', scheme, exc_info=True)
        # A setting that cannot be used is the request's fault (2) or unknown input (3) on every operation, legacy
        # ones included (COMMAND_MODEL "Configuration failures", BACK-2677), as test_layout's already were.
        # An applicability refusal is invalid on every resource of a declaring noun, qualified or not (BACK-2656).
        invalid = (isinstance(e, (TestLayoutValidationError, ConfigValidationError, MissingResourceError,
                                  UnreadControlError))
                   or (classify_validation and isinstance(e, RequestValidationError)))
        code = 'invalid_request' if invalid else 'adapter_error'
        _fail(scheme, resource, _exception_message(e), adapter_class=adapter_class, result_type=result_type,
              test_layout_failure=isinstance(e, (TestLayoutValidationError, ConfigValidationError, ConfigLoadError)),
              exception=None if code == 'invalid_request' else e, code=code,
              request_error=e if invalid and isinstance(e, RequestValidationError) else None,
              failure_cause=(FailureCause.INVALID_REQUEST if invalid else
                             FailureCause.ANALYSIS if isinstance(e, ConfigLoadError) else None))


def _exception_message(e: Exception) -> str:
    """The error text for a raised exception. The router prints ``Error (scheme://): ``, so a
    message's own leading ``Error: `` (RevealError.__str__ adds one) is dropped. An exception
    with no message is named by its type: an empty ``error`` would read as success."""
    message = str(e).strip()
    if message.startswith('Error: '):
        message = message[len('Error: '):]
    return message or type(e).__name__


def _source_type_of(resource: str, adapter_class: Any = None) -> str:
    """What a result the router builds says its source is. Only an existing directory or file
    is known; anything else (a missing path, a ref, a host, an env var) is 'unknown', not
    the 'file' that auto-detection on a nonexistent path would claim."""
    path = resource.partition('?')[0]
    resolve = getattr(adapter_class, 'resource_path', None) if isinstance(adapter_class, type) else None
    if resolve is not None:  # calls:// path:name (BACK-1499)
        path = resolve(path)
    if path and os.path.isdir(path):
        return 'directory'
    if path and os.path.isfile(path):
        return 'file'
    return 'unknown'


def _router_result(scheme: str, resource: str, adapter_class: Any = None, *,
                   result_type: Optional[str] = None, **fields: Any) -> RevealResult:
    """The result the router builds when an adapter gave none: it raised, declined, or has no
    such element. ``type`` is *result_type* if the caller knows the answer's identity, else the scheme."""
    return ResultBuilder.create(
        result_type=result_type or scheme,
        source=resource,
        contract_version=CONTRACT_VERSION,
        source_type=_source_type_of(resource, adapter_class),
        **fields,
    )


def _fail(scheme: str, resource: str, message: str, *,
          adapter_class: Any = None, code: str = 'adapter_error', result_type: Optional[str] = None,
          detail: Optional[Callable[[], None]] = None,
          exception: Optional[Exception] = None, failure_cause: Optional[FailureCause] = None,
          test_layout_failure: bool = False, request_error: Optional[RequestValidationError] = None,
          **fields: Any) -> NoReturn:
    """End the query with an error result; its selected policy decides the exit.

    ``meta.errors`` carries the error once more with a code (``adapter_error`` for a raise,
    ``element_not_found``, ...), which is how JSON tells a router-built failure from one an
    adapter returned. ``detail`` prints hints after the error line, on stderr, in text only.
    """
    result = _router_result(scheme, resource, adapter_class, result_type=result_type,
                            errors=[{'code': code, 'message': message}], error=message, **fields)
    facts = failure_execution_facts(failure_cause) if failure_cause is not None else None
    raise _Answered(result, detail, exception, facts, test_layout_failure=test_layout_failure, request_error=request_error)


def _decline(scheme: str, resource: str, reason: str, adapter_class: Any = None, adapter: Any = None) -> NoReturn:
    """End the query 'not applicable' when it genuinely does not apply to the target
    (testability:// with no tests, git:// outside a repository): a recorded answer that
    exits 0, not a failure (BACK-1210). The declared controls the request gave and the answer
    never read are named in the one shared warning only the data decides (COMMAND_MODEL
    "Applicability", Q2), not by the unused-input ledger (BACK-2696)."""
    from ...utils.query_binding import declined_controls_warning
    warnings = [{'type': 'not_applicable', 'code': 'not_applicable', 'message': reason}]
    params = getattr(adapter, 'query_params', None)
    unread = declined_controls_warning(getattr(adapter_class, 'PARAM_SPECS', ()), params) if params is not None else None
    if unread:
        warnings.append(unread)
    result = _router_result(scheme, resource, adapter_class, warnings=warnings, applicable=False, reason=reason)
    raise _Answered(result)


# Router-authored rejections whose message is safe to show an SDK/MCP caller: it names only what the caller sent.
_PUBLIC_REJECTION_CODES = frozenset({'invalid_request', 'element_not_found'})


def _answer(resolve: Callable[[], Answer], scheme: str, args: 'Namespace', *,
            result_type: Optional[str] = None, source_path: Optional[str] = None,
            facts_of: Optional[Callable] = None, default_fail_on=None) -> Answer:
    """Run one resolution; a query it ended early (_Answered) is answered by the router's result."""
    try:
        return resolve()
    except _Answered as e:
        result, detail, exception = e.result, e.detail, e.exception  # `e` is unbound once the handler ends
        request_error = e.request_error
        facts = e.execution_facts
        test_layout_failure = e.test_layout_failure
    if result_type is not None:
        result['type'] = result_type
    if source_path is not None:
        echo_source(result, source_path)
        result['source_type'] = ('directory' if os.path.isdir(source_path) else
                                 'file' if os.path.isfile(source_path) else 'unknown')
    facts = facts or (facts_of(result) if facts_of is not None else None)
    if facts is not None and facts_of is None and default_fail_on is None:
        # A router-classified failure (test layout, element miss) on a legacy operation has no findings policy.
        default_fail_on = 'none'
    return Answer(result, 'router',
                    lambda answer, *, announce_error=True: _emit_result(
                        result, args, scheme, _render_router_result, execution_facts=facts,
                        execution_answer=answer, announce_error=announce_error, detail=detail,
                        default_fail_on=default_fail_on),
                    execution_facts=facts, exception=exception, request_error=request_error,
                    public_diagnostic=(result.get('error') if facts is not None and
                                       any(e.get('code') in _PUBLIC_REJECTION_CODES
                                           for e in result['meta']['errors']) else None))


def _render_router_result(result: Any, output_format: str,
                          detail: Optional[Callable[[], None]] = None) -> None:
    """Render a result the router built. JSON is the envelope. Text says 'not applicable' on
    stdout, since that is the answer; for a failure it prints nothing on stdout, as for an
    error an adapter returns, because _emit_result has already printed the error line on
    stderr. BACK-1209 had a raised error also print a copy on stdout, so the error printed
    twice; its reason, a scripted consumer finding no artifact, is met by the JSON envelope
    and --also-json."""
    if output_format == 'json':
        print_json_result(result)
        return
    if outcome_of(result) == 'not_applicable':
        print(f"({result['type']}://) not applicable: {result['reason']}")
        render_meta_warnings(result, skip_types=frozenset({'not_applicable'}))  # the controls it left unread (BACK-2696)
    elif detail is not None:
        detail()


def _parse_text_headings(text: str) -> List[dict]:
    """Extract ATX headings from a markdown text string."""
    headings = []
    for i, line in enumerate(split_lines(text), 1):
        m = re.match(r'^(#{1,6})\s+(.+)$', line)
        if m:
            headings.append({'line': i, 'level': len(m.group(1)), 'name': m.group(2).strip()})
    return headings


def _parse_text_links(text: str) -> List[dict]:
    """Extract markdown inline links [text](url) from a text string."""
    links = []
    for i, line in enumerate(split_lines(text), 1):
        for m in re.finditer(r'\[([^\]]+)\]\(([^)\s]+)[^)]*\)', line):
            url = m.group(2).strip()
            ltype = ('email' if url.startswith('mailto:')
                     else 'external' if url.startswith(('http://', 'https://'))
                     else 'internal')
            links.append({'line': i, 'text': m.group(1), 'url': url, 'type': ltype})
    return links


def _parse_text_frontmatter(text: str) -> Optional[dict]:
    """Extract YAML frontmatter (---...---) from a markdown text string.

    Returns {'data': dict, 'line_start': int, 'line_end': int, 'raw': str}
    or None if no frontmatter block is present at all.

    Raises:
        ValueError: a frontmatter block IS present but isn't valid YAML — a
            distinct case from "no frontmatter" (BACK-989: previously
            swallowed to None, indistinguishable from a doc that never had
            frontmatter — `reveal doc.md --frontmatter` told the user "No
            YAML frontmatter found" even when they had a block with a typo).
    """
    if not text.startswith('---'):
        return None
    end_match = re.search(r'\n---\s*\n', text[3:])
    if not end_match:
        return None
    yaml_content = text[3:end_match.start() + 3]
    import yaml
    try:
        data = yaml.safe_load(yaml_content)
    except yaml.YAMLError as e:
        raise ValueError(f"frontmatter block found but failed to parse as YAML: {e}") from e
    if not isinstance(data, dict):
        return None
    line_end = text[:end_match.start() + 3].count('\n') + 2
    return {'data': data, 'line_start': 1, 'line_end': line_end, 'raw': yaml_content.strip()}


def _note_retired_spellings(uri: str) -> None:
    """The URI route's retirement hook: the scheme, each query parameter and each parameter
    value the URI spells, looked up after parsing and before anything runs (ground rule 7).
    A spelling at the ``error`` stage raises RetiredSpellingError (exit 2, the note's text)."""
    from ..invocation import RetiredSpellingError, begin_uri_request, note_uri_spelling, request_noted, retirement_note
    begin_uri_request()
    # A covered row is said once, after binding, by the request note (or its own row). Only a scheme that says the
    # request note covers anything; any other says each row now, as api.query says them (BACK-2898).
    say = note_uri_spelling if request_noted(uri.partition('://')[0].lower()) else retirement_note
    try:
        for key in uri_retirement_keys(uri):
            say(key)
    except RetiredSpellingError as exc:  # name the user's resource, not <path> (BACK-2971)
        raise exc.naming(uri.partition('://')[2].partition('?')[0], via_uri=True) from None
    _note_retired_uri_flags(uri.partition('://')[0].lower())


def _note_retired_uri_flags(scheme: str) -> None:
    """A main-parser flag typed with a URI of a scheme with no subcommand, whose ``flag:<scheme>.<flag>`` row retires
    it (``reveal:// --head``, BACK-2963), in the order typed and before anything runs. A declared noun's URI is read
    by its own parser, which notes its flag-only modifiers (``declared._note_retired_flags``)."""
    from ..invocation import RETIREMENTS, current_invocation, retirement_note
    invocation = current_invocation()
    for token in invocation.argv if invocation is not None else ():
        if token == '--':
            break
        key = f"flag:{scheme}.{token.partition('=')[0]}"
        if key in RETIREMENTS:
            retirement_note(key)



def handle_uri(uri: str, element: Optional[str], args: 'Namespace',
               consumed: Iterable[str] = (), *, answer_consumer=None) -> None:
    """Answer a URI query (env://, ast://, ...) and print it.

    Args:
        uri: Full URI (e.g., env://, env://PATH)
        element: Optional element to extract
        args: Parsed command line arguments
        consumed: Flags the caller applied itself (``--stdin``), so the flag ledger does not
            report them as having no effect on the adapter

    A spelling at the error stage (the scheme, a key or value, or one an owner says as it binds) is answered as every
    refusal of the route (``answer_retired_spelling``, BACK-2627): in JSON with the route's invalid-request document;
    in text mode and to a consumer it goes on to the process's one ``error:`` line (BACK-2802: this route printed its
    own, which MCP then labelled twice).
    """
    from .declared import answer_retired_spelling, declared_adapter_class, run_declared_uri

    def refusal(text: str) -> Answer:
        return _retired_spelling_refusal(uri, text, args)
    scheme = uri.partition('://')[0]
    try:
        _note_retired_spellings(uri)
    except RetiredSpellingError as exc:
        answer_retired_spelling(exc, args, refusal, answer_consumer)
    declared = declared_adapter_class(scheme)
    legacy_check = getattr(declared, 'LEGACY_CHECK_TRANSPORT', False) and peek(args, 'check', False)
    # A --stdin line is the same request as the direct command (COMMAND_MODEL 'Transports'): routing
    # it around the declared path lost its execution facts, so incomplete answers exited 0 (BACK-2325).
    if declared is not None and not legacy_check:
        run_declared_uri(uri, element, args, consumed, answer_consumer=answer_consumer)
        return
    try:
        with ExitStack() as dispatch:
            try:
                adapter_class, scheme, resource, args = dispatch.enter_context(_dispatch(uri, element, args, consumed))
            except (OSError, ValueError) as exc:
                answer = _preparation_answer(uri, element, args, exc)
                if answer is None:
                    raise
                (answer_consumer or (lambda result: result.emit()))(answer)
                return
            consumer = {'answer_consumer': answer_consumer} if answer_consumer is not None else {}
            handle_adapter(adapter_class, scheme, resource, element, args, **consumer)
    except RetiredSpellingError as exc:  # an owner's row said as it binds (help://search/TERM, BACK-2773)
        answer_retired_spelling(exc, args, refusal, answer_consumer)
    except UriUsageError as e:
        print(f"Error: {e.message}", file=sys.stderr)
        if e.hint:
            print(e.hint, file=sys.stderr)
        if answer_consumer is None and getattr(args, 'format', None) == 'json':
            from .declared import _invalid_answer
            text = f"{e.message}\n{e.hint}" if e.hint else e.message
            answer = cast(Answer, _invalid_answer(None, scheme.lower(), uri, text, args,
                                                  result_type='invalid_request', default_fail_on='none'))
            answer.emit(announce_error=False)
        sys.exit(e.exit_code)


def _retired_spelling_refusal(uri: str, text: str, args: 'Namespace') -> Answer:
    """The URI route's invalid-request Answer saying a retired spelling's *text*: a declared noun's own (the document its
    usage errors answer, ``invalid_uri_request``), else typed by the adapter's predicted answer, or by the scheme when
    no adapter is left (a removed scheme: python://)."""
    from ...adapters.base import get_adapter_class
    from .declared import _invalid_answer, invalid_uri_request
    declared = invalid_uri_request(uri, text, args)
    if declared is not None:
        return cast(Answer, declared)
    scheme, _, resource = uri.partition('://')
    adapter_class = get_adapter_class(scheme)
    default = getattr(adapter_class, 'RESULT_TYPE', None) or scheme.lower()
    select = getattr(adapter_class, 'uri_result_type', None)
    try:
        result_type = select(resource) if select is not None else default
    except ValueError:  # the selector reads a query the request never got to bind: the default answer
        result_type = default
    return cast(Answer, _invalid_answer(adapter_class, scheme.lower(), resource.partition('?')[0], text, args,
                                        result_type=result_type, default_fail_on='none'))


def _uri_execution_facts(adapter_class, resource, element, args):
    """Select owner evidence only for qualified direct URI operations."""
    select = getattr(adapter_class, 'uri_execution_facts', None) if isinstance(adapter_class, type) else None
    excluded = element or any(peek(args, key, False) for key in ('stdin', 'check'))
    return select(resource) if select is not None and not excluded else None


def _uri_result_type(adapter_class, resource):
    """Ask the qualified operation owner for identity before construction."""
    select = getattr(adapter_class, 'uri_result_type', None)
    return select(resource) if select is not None else adapter_class.RESULT_TYPE


def _preparation_answer(uri, element, args, exception) -> Optional[Answer]:
    """Classify failures entering the dispatch scope, before adapter execution."""
    from ...adapters.base import get_adapter_class
    from .declared import _invalid_answer
    scheme, _, resource = uri.partition('://')
    adapter_class = get_adapter_class(scheme)
    if _uri_execution_facts(adapter_class, resource, element, args) is None:
        # A request rejected before analysis (a global flag conflicting with the URI, BACK-2654) is answered as
        # invalid (exit 2) on an adapter with no resource declaration, which used to raise out of the router.
        if getattr(adapter_class, 'RESOURCE_SPEC', None) is None:
            if not isinstance(exception, RequestValidationError):
                return None
            return _answer(lambda: _fail(scheme, resource, _exception_message(exception), adapter_class=adapter_class,
                                         code='invalid_request', failure_cause=FailureCause.INVALID_REQUEST),
                           scheme, args)
        # These modes keep the existing legacy failed-answer boundary, except that a refused request is an invalid one
        # (exit 2, D6) here as everywhere: a control the noun does not read, with --check, exited 1 (BACK-2983).
        if isinstance(exception, RequestValidationError):
            return _answer(lambda: _fail(scheme, resource, _exception_message(exception), adapter_class=adapter_class,
                                         code='invalid_request', failure_cause=FailureCause.INVALID_REQUEST),
                           scheme, args)
        return _answer(lambda: _fail(scheme, resource, _exception_message(exception),
                                    adapter_class=adapter_class, exception=exception), scheme, args)
    path = resource.partition('?')[0]
    cause = (FailureCause.INVALID_REQUEST
             if isinstance(exception, RequestValidationError) or '\x00' in path else FailureCause.ANALYSIS)
    return cast(Answer, _invalid_answer(
        adapter_class, scheme, path, _exception_message(exception), args, cause,
        default_fail_on=getattr(adapter_class, 'DEFAULT_FAIL_ON'),
        result_type=_uri_result_type(adapter_class, resource), error=exception))


def resolve_uri(uri: str, args: 'Namespace', consumed: Iterable[str] = ()) -> Answer:
    """Answer a URI query without printing it (BACK-1554), for callers that aggregate
    several (the --stdin document). The same dispatch as handle_uri: the flag injection, the walk
    scope and the flag ledger, from_uri, the missing-path check, check() arguments, and
    element lookup, with a raise or a missing element as a failed result. Raises
    UriUsageError for a URI with no ``://`` or an unknown scheme, and RetiredSpellingError for
    a retired spelling.
    """
    _note_retired_spellings(uri)
    from .declared import declared_adapter_class, run_declared_uri
    declared = declared_adapter_class(uri.partition('://')[0])
    if declared is not None and not (getattr(declared, 'LEGACY_CHECK_TRANSPORT', False) and peek(args, 'check', False)):
        # The same declared request handle_uri answers, captured instead of emitted, so the batch
        # reads its execution facts (COMMAND_MODEL 'Transports', BACK-2325).
        answers: List[Answer] = []
        run_declared_uri(uri, None, args, consumed, answer_consumer=answers.append)
        if answers:
            return answers[-1]
    with ExitStack() as dispatch:
        try:
            adapter_class, scheme, resource, args = dispatch.enter_context(_dispatch(uri, None, args, consumed))
        except (OSError, ValueError) as exc:
            prepared = _preparation_answer(uri, None, args, exc)
            if prepared is None:
                raise
            return prepared
        answer = resolve_adapter(adapter_class, _renderer_class_of(scheme), scheme, resource, None, args)
    return answer


def _validate_display_limit(renderer_class: Optional[type], resource: str) -> None:
    """Reject a bad ``?top=`` before an adapter or renderer runs, for every renderer
    that declares ACCEPTS_TOP (the declaration _render_structure_top_kwargs also reads)."""
    if getattr(renderer_class, 'ACCEPTS_TOP', False) is not True or '?' not in resource:
        return
    from ...utils.query_parser import nonnegative_display_limit, parse_query_params
    params = parse_query_params(resource.partition('?')[2])
    if 'top' not in params:
        return
    try:
        nonnegative_display_limit(params['top'])
    except ValueError as exc:
        raise UriUsageError(str(exc), exit_code=2) from None


@contextmanager
def _dispatch(uri: str, element: Optional[str], args: 'Namespace',
              consumed: Iterable[str]) -> Iterator[Tuple[type, str, str, 'Namespace']]:
    """Everything around one adapter dispatch: parse the URI, start its flag ledger, inject
    flags into the query, look up the adapter, and hold the walk scope while the body runs.
    Yields (adapter class, scheme, final resource, tracked args); the ledger reports when
    the body ends without an error exit."""
    if '://' not in uri:
        raise UriUsageError(f"Invalid URI format: {uri}")

    scheme, resource = uri.split('://', 1)

    # BACK-1514: every flag and query key the user set is used by this dispatch or named in
    # one note at the end (see ledger.py). A nested call shares the outer call's ledger.
    ledger = None
    if ledger_of(args) is None and isinstance(args, Namespace):
        ledger = FlagLedger(args)
        args = ledger.track(args)
        mark(args, *consumed)

    # Expand a leading ~/... in the resource path before dispatch. A single-quoted
    # 'scheme://~/dir?query' never reaches shell tilde expansion (the ? forces
    # quoting), and only some adapters called expanduser() themselves — centralize
    # it here so every scheme behaves consistently instead of adapter-by-adapter
    # opt-in. os.path.expanduser is a no-op unless the string leads with ~/~user,
    # so this is safe for non-path resources (env://VAR, help://topic, etc.).
    # Query string is left untouched so a literal '~' in a query value survives.
    _path_part, _sep, _query_part = resource.partition('?')
    resource = os.path.expanduser(_path_part) + _sep + _query_part

    # --grep is only implemented for file-path targets (routing/file.py).  Warn rather
    # than silently ignoring so users know their filter didn't apply (BACK-351).
    if getattr(args, 'grep', None):
        pipe_uri = uri if '?' not in uri else f"'{uri}'"
        print(
            f"Note: --grep is not supported for URI schemes. "
            f"Use: reveal {pipe_uri} | grep '{args.grep}'",
            file=sys.stderr,
        )

    # --sort/--limit/--since/--until/... become query fragments here (flag_specs.FLAG_SPECS);
    # a different value already in the URI is an invalid request naming both (BACK-2654); an equal one is one request.
    # Resolve the adapter before preparing its filesystem scope. Resource codecs
    # bind paths without serializing decoded '?' characters back into the URI.
    from ...adapters.base import get_adapter_class
    from ..invocation import current_schemes
    # Import adapters package to trigger all registrations (single source of truth)
    from ... import adapters as _adapters  # noqa: F401

    adapter_class = get_adapter_class(scheme)
    if not adapter_class:
        schemes = ', '.join(f"{s}://" for s in current_schemes(core_only=True))
        raise UriUsageError(f"Unsupported URI scheme: {scheme}://",
                            f"Supported schemes: {schemes}\nOther resources: reveal help://adapters")
    from ...utils.exclusions import clear_active_exclusions
    from ...utils.gitignore import gitignore_scope, split_respect_gitignore
    try:
        reject_unreceived_controls(adapter_class, args)
        resource = _inject_exclude_flag(resource, scheme, args, adapter_class=adapter_class)
        resource = inject_query_flags(resource, scheme, args)
        from ...adapters.base import get_renderer_class
        _validate_display_limit(get_renderer_class(scheme), resource)

        # BACK-1385: sort=/limit=/offset= typed on an adapter that cannot receive them would be glued
        # onto its resource ("Element '?limit=2' not found"). Strip them with the same warning every
        # other adapter gives an unsupported param, and run the query.
        resource, stripped_keys = strip_result_control_keys(resource, adapter_class)

        # Dispatch to scheme-specific handler. BACK-1257: the --exclude walk scope
        # _inject_exclude_flag published is process-global, so it must not outlive
        # this dispatch -- under the MCP server (one long-lived process, many
        # requests over different trees) a leaked scope would silently filter an
        # unrelated later query.
        # BACK-1386: ?respect_gitignore= (typed, or injected from --no-gitignore)
        # applies to every walker for this dispatch.
        resource, respect_gitignore = split_respect_gitignore(resource)
        accounting = ledger.dispatching(resource, scheme) if ledger is not None else nullcontext()
        with gitignore_scope(respect_gitignore), accounting:
            if stripped_keys:
                from ...utils.query_parser import warn_unknown_query_params
                schema = adapter_class.get_schema() if hasattr(adapter_class, 'get_schema') else None
                known = (schema.get('query_params') or {}) if isinstance(schema, dict) else None
                warn_unknown_query_params(dict.fromkeys(stripped_keys, True), known, adapter=scheme)
            yield adapter_class, scheme, resource, args
            if ledger is not None:
                ledger.complete = True
    finally:
        clear_active_exclusions()
        if ledger is not None and ledger.complete:
            ledger.report(scheme)


def _declares_exclude(adapter_class: Optional[type]) -> bool:
    """Whether the scheme declares the shared walk control ``exclude`` (``exclude_param``): its URI key is the walk
    control (COMMAND_MODEL "Walk exclusion", BACK-2730), read from the declaration, never a table of scheme names."""
    return any(getattr(spec, 'name', None) == 'exclude' for spec in getattr(adapter_class, 'PARAM_SPECS', None) or ())


def _uri_exclude_patterns(resource: str) -> List[str]:
    """The patterns of every ``exclude=`` key in the URI's query, decoded as the control decodes them (BACK-1380)."""
    from ...utils.query_parser import query_key, split_exclude_param
    patterns: List[str] = []
    for part in resource.partition('?')[2].split('&'):
        if query_key(part) == 'exclude':
            patterns += [pattern for pattern in split_exclude_param(part.partition('=')[2]) if pattern not in patterns]
    return patterns


def _inject_exclude_flag(resource: str, scheme: str, args: 'Namespace', *,
                         adapter_class: Optional[type] = None) -> str:
    """Inject --exclude into the URI query string of a scheme that declares the walk control ``exclude``
    (BACK-1187/BACK-1192; the declaration, not a hand-typed scheme table: BACK-2730), so the flag reaches the query
    the adapter binds. Every other scheme accepted the CLI flag via argparse and silently discarded it before
    BACK-1192 -- "the caller believes the scope was applied" is exactly the failure mode a scoping flag must never
    have. --exclude is action='append' (a list); ?exclude= takes one comma-separated value (BACK-1042). Skip injection
    if the URI already has an explicit exclude= param -- URI takes precedence, same as --sort/--limit.
    """
    declares = _declares_exclude(adapter_class)
    exclude_values = list(peek(args, 'exclude') or [])

    if exclude_values and declares and 'exclude=' not in resource:
        sep = '&' if '?' in resource else '?'
        resource = f"{resource}{sep}{exclude_fragment(exclude_values)}"
        delegate(args, 'exclude', 'exclude')

    # BACK-1257: every path-walking scheme gets exclusion by publishing the scope for the shared directory-pruning
    # predicate (see utils/exclusions.py), rather than 13+ per-adapter query params; the URI's own exclude= joins it,
    # the one walk control however spelled (BACK-2730). Schemes whose resource is not a filesystem path (env://,
    # help://, git://, sqlite://, ssl://, ...) never walk, so they keep the advisory.
    # BACK-1266: the scope also carries REVEAL_IGNORE / config 'ignore:'.
    from ...utils.exclusions import dispatch_scope, set_active_exclusions
    scope_path = resource.partition('?')[0]
    if adapter_class is not None:
        from ...utils.query_binding import bind_resource_path
        from ...adapters.factory import scope_path_of
        spec = getattr(adapter_class, 'RESOURCE_SPEC', None)
        if spec is not None:
            scope_path = bind_resource_path(spec, scope_path, transport='uri',
                                            resolve=getattr(adapter_class, 'resource_path', None), validate_kind=False)
        scope_path = scope_path_of(adapter_class, scope_path)
    uri_values = _uri_exclude_patterns(resource) if declares else []
    walk_root, combined_values = dispatch_scope(os.path.expanduser(scope_path),
                                                exclude_values + [p for p in uri_values if p not in exclude_values])

    if not combined_values:
        return resource
    if walk_root is not None:
        # Used only if a walk consults the scope (the ledger checks exclusions_consulted).
        set_active_exclusions(walk_root, combined_values)
    elif exclude_values and not declares:
        mark(args, 'exclude')
        print(
            f"Note: --exclude has no effect on {scheme}:// -- it does not walk a "
            f"filesystem tree. Pre-filter the target or scope to a narrower path.",
            file=sys.stderr,
        )
    return resource


def _reject_missing_path(adapter_class: type, scheme: str, resource: str, *, classify_validation=False) -> None:
    """Fail the query when a path-taking adapter (RESOURCE_IS_PATH) is given a path that
    does not exist (BACK-1321). One shared check instead of per-adapter ones, so
    a typo'd path can no longer read as a clean empty result with exit 0."""
    if getattr(adapter_class, 'RESOURCE_IS_PATH', False) is not True:
        return
    path = resource.partition('?')[0]
    spec = getattr(adapter_class, 'RESOURCE_SPEC', None)
    if spec is not None:
        from ...utils.query_binding import bind_resource_path
        path = _call_adapter(lambda: bind_resource_path(spec, path, transport='uri',
                                                      resolve=getattr(adapter_class, 'resource_path', None), validate_kind=False),
                             scheme, resource, adapter_class, classify_validation=classify_validation)
    resolve = getattr(adapter_class, 'resource_path', None)  # BACK-1499: calls:// path:name
    if resolve is not None:
        path = resolve(path)
    path = os.path.expanduser(path)
    if classify_validation and path:
        from pathlib import Path
        try:
            Path(path).stat()
        except (FileNotFoundError, NotADirectoryError):
            _fail(scheme, resource, f"Path not found: {to_posix(path)}", adapter_class=adapter_class, code='invalid_request',
                  failure_cause=FailureCause.INVALID_REQUEST)
        except ValueError as exc:
            cause = FailureCause.INVALID_REQUEST if '\x00' in path else FailureCause.ANALYSIS
            _fail(scheme, resource, _exception_message(exc), adapter_class=adapter_class, code=cause.value,
                  failure_cause=cause)
        except OSError as exc:
            _fail(scheme, resource, _exception_message(exc), adapter_class=adapter_class, exception=exc)
        return
    if not path or os.path.exists(path):
        return
    # A path that is not there is an invalid resource, exit 2 (D6, rule 9), for a legacy operation
    # too, as a legacy element miss already is (BACK-2521): markdown://MISSING exited 1 (BACK-2533).
    # boundary-ok: display-path -- a str the user typed in the URI, never a Path
    _fail(scheme, resource, f"Path not found: {path}", adapter_class=adapter_class,
          code='invalid_request', failure_cause=FailureCause.INVALID_REQUEST)


def generic_adapter_handler(adapter_class: type, renderer_class: type[Any],
                           scheme: str, resource: str, element: Optional[str],
                           args: 'Namespace', *, answer_consumer=None) -> None:
    """Answer a query on any adapter/renderer pair and print it.

    Args:
        adapter_class: The adapter class to instantiate
        renderer_class: The renderer class for output
        scheme: URI scheme (for building full URI if needed)
        resource: Resource part of URI
        element: Optional element to extract
        args: CLI arguments
    """
    # An unsupported --format is a usage error, so it comes before any adapter work. Check
    # mode renders through render_check, which declares no formats.
    if not _check_mode(adapter_class, args):
        require_supported_format(args, declared_output_formats(adapter_class), f"{scheme}://")
    answer = resolve_adapter(adapter_class, renderer_class, scheme, resource, element, args)
    if answer_consumer is not None and answer.execution_facts is not None:
        answer_consumer(answer)
    else:
        answer.emit()


def resolve_adapter(adapter_class: type, renderer_class: type[Any], scheme: str,
                    resource: str, element: Optional[str], args: 'Namespace') -> Answer:
    """Answer a query on an adapter without printing it (see resolve_uri)."""
    facts_of = _uri_execution_facts(adapter_class, resource, element, args)
    policy = getattr(adapter_class, 'DEFAULT_FAIL_ON') if facts_of is not None else None
    return _answer(lambda: _resolve(adapter_class, renderer_class, scheme, resource, element, args,
                                    facts_of=facts_of, default_fail_on=policy),
                   scheme, args, facts_of=facts_of, default_fail_on=policy,
                   result_type=_uri_result_type(adapter_class, resource) if facts_of is not None else None)


def _check_mode(adapter: Any, args: 'Namespace') -> bool:
    """Whether this query runs the adapter's check(): --check, or a flag the adapter
    lists in CHECK_IMPLIED_BY because it means nothing outside one (BACK-1593:
    `ssl://host --expiring-within 30`, the form the docs teach, was a no-op). The same
    holds for the query-param spelling an instance lists in CHECK_IMPLIED_BY_PARAMS
    (`ssl://host?expiring-within=30`, BACK-2288), so flag and param cannot disagree."""
    if not hasattr(adapter, 'check'):
        return False
    implied = getattr(adapter, 'CHECK_IMPLIED_BY', ())
    implied = implied if isinstance(implied, tuple) else ()  # as _declared() does: a Mock has every attr
    implied_params = getattr(adapter, 'CHECK_IMPLIED_BY_PARAMS', ())
    implied_params = implied_params if isinstance(implied_params, tuple) else ()
    params = getattr(adapter, 'query_params', None)
    params = params if isinstance(params, dict) else {}
    return (bool(peek(args, 'check', False)) or any(peek(args, flag) is not None for flag in implied)
            or any(key in params for key in implied_params))


def _resolve(adapter_class: type, renderer_class: type[Any], scheme: str, resource: str,
             element: Optional[str], args: 'Namespace', *, facts_of=None, default_fail_on=None) -> Answer:
    # Initialize adapter via from_uri.  Use _default_from_uri when adapter_class is
    # not a real type (e.g. a Mock callable in tests) or lacks from_uri.
    from ...adapters.base import _default_from_uri
    _reject_missing_path(adapter_class, scheme, resource, classify_validation=facts_of is not None)
    # Canonical construction ignores the element; the legacy try-chain may still read it (BACK-948). A class that binds
    # its query as a declared noun reads none, whatever its renderer offers (BACK-2694).
    from ...adapters.factory import uses_bound_query_call
    from ..invocation import element_retirement
    # A scheme whose element is a legacy spelling refuses it by its row, whether or not it binds its
    # query (help://, reveal:// BACK-2764; diff:// BACK-2768); without a row, a bound noun refuses it.
    legacy_element = element_retirement(scheme) if element else None
    if element and legacy_element is None and (uses_bound_query_call(adapter_class) or (
            not hasattr(renderer_class, 'render_element') and not getattr(adapter_class, 'LEGACY_INIT', True))):
        _fail_unread_element(adapter_class, scheme, resource, element)
    # A class that binds its query in its constructor refuses a control it does not take there: the request's fault
    # (exit 2) whether or not its operation is qualified (help://, reveal://; BACK-2764).
    binds_query = facts_of is not None or uses_bound_query_call(adapter_class)
    if isinstance(adapter_class, type) and hasattr(adapter_class, 'from_uri'):
        adapter = _call_adapter(lambda: adapter_class.from_uri(scheme, resource, element),
                                scheme, resource, adapter_class, classify_validation=binds_query)
    else:
        adapter = _call_adapter(lambda: _default_from_uri(adapter_class, scheme, resource, element),
                                scheme, resource, adapter_class, classify_validation=binds_query)

    _configure_base_path(adapter, args, scheme, resource, adapter_class, qualified=facts_of is not None)

    if _check_mode(adapter, args):
        mark(args, 'check')
        return _check_answer(adapter, renderer_class, args, scheme, resource)

    # An adapter may carry the element inside its resource (diff://a.py:b.py/func).
    embedded = getattr(adapter, 'embedded_element', None)
    if not element and isinstance(embedded, str):
        element = embedded

    return _view_answer(adapter, renderer_class, scheme, resource, element, args,
                        facts_of=facts_of, default_fail_on=default_fail_on)


def _configure_base_path(adapter, args, scheme, resource, adapter_class, *, qualified=False):
    """Apply the shared explicit/environment store override before reading an answer."""
    # Apply --base-path override for adapters that support it (e.g., claude://)
    # REVEAL_CLAUDE_BASE_PATH env var acts as a persistent default for --base-path.
    path_override = peek(args, 'base_path') or os.environ.get('REVEAL_CLAUDE_BASE_PATH')
    if path_override and hasattr(adapter, 'reconfigure_base_path'):
        mark(args, 'base_path')
        from pathlib import Path as _Path
        _call_adapter(lambda: adapter.reconfigure_base_path(_Path(path_override)),
                      scheme, resource, adapter_class, classify_validation=qualified)



def _build_check_kwargs(adapter, args: 'Namespace') -> dict:
    """Build kwargs for adapter.check() by inspecting signature.

    Args:
        adapter: Adapter with check() method
        args: CLI arguments

    Returns:
        Dict of kwargs to pass to check()
    """
    import inspect

    sig = inspect.signature(adapter.check)
    kwargs = {}
    has_var_keyword = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

    # Helper to add param if supported
    def add_if_supported(param_name, arg_name=None):
        arg_name = arg_name or param_name
        if (has_var_keyword or param_name in sig.parameters) and hasattr(args, arg_name):
            value = getattr(args, arg_name)
            if value is not None:
                # Split comma-separated strings
                if param_name in ('select', 'ignore') and isinstance(value, str):
                    value = value.split(',')
                kwargs[param_name] = value

    add_if_supported('select')
    add_if_supported('ignore')
    add_if_supported('advanced')
    add_if_supported('validate_nginx')
    add_if_supported('local_certs')
    add_if_supported('expiring_within')
    add_if_supported('probe_http')
    add_if_supported('severity')
    add_if_supported('only_failures')

    return kwargs


def _build_render_opts(renderer_class: type[Any], args: 'Namespace', query_params: Optional[dict] = None) -> dict:
    """Build render options by inspecting renderer signature.

    Args:
        renderer_class: Renderer class
        args: CLI arguments
        query_params: Optional URI query params (e.g. from adapter.query_params); CLI args take precedence

    Returns:
        Dict of options to pass to render method
    """
    import inspect

    if not hasattr(renderer_class, 'render_check'):
        return {}

    render_sig = inspect.signature(renderer_class.render_check)
    opts = {}

    # Map CLI args to render options
    for opt_name in ['only_failures', 'summary', 'expiring_within']:
        if opt_name in render_sig.parameters and hasattr(args, opt_name):
            value = getattr(args, opt_name)
            if value is not None:
                opts[opt_name] = value

    # Merge URI query params as base defaults — CLI args already set above take precedence
    if query_params:
        for opt_name in ['only_failures', 'summary', 'expiring_within']:
            if opt_name not in opts and opt_name in render_sig.parameters:
                raw = query_params.get(opt_name) or query_params.get(opt_name.replace('_', '-'))
                if raw is not None:
                    opts[opt_name] = raw if not isinstance(raw, bool) else raw

    return opts


def _handle_check_mode(adapter, renderer_class: type[Any], args: 'Namespace',
                       scheme: Optional[str] = None, resource: str = '') -> None:
    """Run check mode, print it and exit.

    Args:
        adapter: Initialized adapter with check() method
        renderer_class: Renderer for check results
        args: CLI arguments with check flags
        scheme: URI scheme, for the error result if check() raises
        resource: Resource part of the URI, likewise
    """
    _answer(lambda: _check_answer(adapter, renderer_class, args, scheme, resource),
            scheme or 'unknown', args).emit()


def _check_answer(adapter, renderer_class: type[Any], args: 'Namespace',
                  scheme: Optional[str] = None, resource: str = '') -> Answer:
    check_kwargs = _build_check_kwargs(adapter, args)
    result = _call_adapter(lambda: adapter.check(**check_kwargs),
                           scheme or 'unknown', resource, type(adapter),
                           classify_validation=True)
    return Answer(result, 'check', lambda _answer: _emit_check(result, adapter, renderer_class, args))


def _emit_check(result: Any, adapter, renderer_class: type[Any], args: 'Namespace') -> NoReturn:
    """Print a check result and exit with its own exit_code (exit-code contract); 3 when a requested sink failed."""
    output_format = args.format
    result = attach_provenance(result)
    failure = write_requested_artifact(lambda: write_also_json(result, args), result)

    # Render check results
    if hasattr(renderer_class, 'render_check'):
        adapter_qp = getattr(adapter, 'query_params', {})
        render_opts = _build_render_opts(renderer_class, args, query_params=adapter_qp)
        renderer_class.render_check(result, output_format, **render_opts)
    else:
        # Fallback to generic JSON rendering
        if output_format == 'json':
            print_json_result(result)
        else:
            print(result)

    if not isinstance(result, dict):
        logger.warning("check() returned non-dict result; treating as pass (exit 0)")
    complete(args)
    sys.exit(3 if failure is not None else legacy_exit_code(result, 'check'))


def _view_answer(adapter, renderer_class: type[Any], scheme: str,
                 resource: str, element: Optional[str], args: 'Namespace', *,
                 facts_of=None, default_fail_on=None) -> Answer:
    """Answer with an element or the structure, as the adapter supports.

    Args:
        adapter: Initialized adapter
        renderer_class: Renderer class for output
        scheme: URI scheme
        resource: Resource part of URI
        element: Optional element to extract
        args: CLI arguments
    """
    # Get element or structure based on adapter capabilities
    # Adapters with render_element (env, python, help) support element-based access
    # Others (ast, json, stats) always use get_structure() unless element explicitly provided
    supports_elements = hasattr(renderer_class, 'render_element')

    # Adapters where resource is part of element namespace (not initialization path)
    # For these, `scheme://RESOURCE` means "get element RESOURCE"
    # For others, `scheme://RESOURCE` means "analyze path RESOURCE"
    resource_is_element = getattr(adapter.__class__, 'ELEMENT_NAMESPACE_ADAPTER', False)

    if supports_elements and (element or (resource and resource_is_element)):
        return _element_answer(adapter, renderer_class, element, resource, args, scheme)
    return _structure_answer(adapter, renderer_class, args, scheme, resource,
                             facts_of=facts_of, default_fail_on=default_fail_on,
                             expected_type=_uri_result_type(type(adapter), resource) if facts_of is not None else None)


def _handle_outline_mode(result: dict, args: 'Namespace', text_field: Optional[str], label: Any) -> bool:
    """--outline: render heading hierarchy in place of normal output (BACK-356)."""
    if not (getattr(args, 'outline', False) and text_field):
        return False
    from pathlib import Path as _Path
    from reveal.display.outline import build_heading_hierarchy, render_outline
    hierarchy = build_heading_hierarchy(_parse_text_headings(result[text_field]))
    if hierarchy:
        render_outline(hierarchy, _Path(str(label)))
    else:
        print(f"No headings found in {label}", file=sys.stderr)
    return True


def _handle_links_mode(result: dict, args: 'Namespace', text_field: Optional[str], label: Any) -> bool:
    """--links: render extracted links in place of normal output (BACK-357)."""
    if not (getattr(args, 'links', False) and text_field):
        return False
    from pathlib import Path as _Path
    from reveal.display.formatting import _format_links
    links = _parse_text_links(result[text_field])
    link_type = getattr(args, 'link_type', None)
    if link_type:
        links = [lnk for lnk in links if lnk['type'] == link_type]
    domain = getattr(args, 'domain', None)
    if domain:
        links = [lnk for lnk in links if domain.lower() in lnk.get('url', '').lower()]
    if links:
        _format_links(links, _Path(str(label)), getattr(args, 'format', 'text'))
    else:
        print(f"No links found in {label}", file=sys.stderr)
    return True


def _handle_frontmatter_mode(result: dict, args: 'Namespace', text_field: Optional[str], label: Any) -> bool:
    """--frontmatter: render parsed YAML frontmatter in place of normal output (BACK-357)."""
    if not (getattr(args, 'frontmatter', False) and text_field):
        return False
    from reveal.display.formatting import _format_frontmatter
    try:
        fm = _parse_text_frontmatter(result[text_field])
    except ValueError as e:
        print(f"Error: {label} has a frontmatter block that failed to parse: {e}", file=sys.stderr)
        return True
    if fm is not None:
        _format_frontmatter(fm)
    else:
        print(f"No YAML frontmatter found in {label}", file=sys.stderr)
    return True


# Registry of alternate element-rendering modes (BACK-360). Each handler inspects
# its own args flag and returns True if it rendered output (caller should stop),
# False to fall through to the next handler / normal rendering. Order matters only
# in that the flags are mutually exclusive in the CLI parser, so at most one fires.
_ELEMENT_RENDER_MODES = [
    _handle_outline_mode,
    _handle_links_mode,
    _handle_frontmatter_mode,
]


def _print_help_not_found_hints(adapter, element_name: str, section: Optional[str]) -> None:
    """Route a lost agent back into discovery on an unknown help:// topic.

    Two distinct cases, distinguished so the hint is never misleading:

    * **Section-extraction attempt** (`help://<known-topic>/<heading>`): the base
      topic exists but positional `/section` syntax isn't supported — point at the
      real `--section` flag with the intended heading (BACK-654).
    * **Mistyped / unknown topic** (everything else): suggest the closest known
      topics and the two discovery entry points, instead of a nonsensical
      `--section` retry of the same bogus string (BACK-692). Dead-ending here — the
      one moment an agent is most lost — is the worst place to offer no way back.
    """
    help_topics = getattr(adapter, 'help_topics', {})
    base = element_name.split('/', 1)[0]

    if '/' in element_name and base in help_topics and not section:
        heading = element_name.split('/', 1)[1]
        print(
            f"Hint: help:// needs an explicit flag for section extraction — try "
            f"reveal 'help://{base}' --section {heading!r}",
            file=sys.stderr,
        )
        return

    if hasattr(adapter, 'suggest_topics'):
        matches = adapter.suggest_topics(element_name)
        if matches:
            print(
                f"Hint: did you mean {' or '.join(repr(m) for m in matches)}?",
                file=sys.stderr,
            )
    print(
        "Lost? reveal 'help://quick' for orientation, or reveal 'help://' for the full index.",
        file=sys.stderr,
    )


def _fail_unread_element(adapter_class: Any, scheme: str, resource: str, element: str) -> NoReturn:
    """Refuse a positional element on an adapter with no element view.

    ``reveal sqlite://x.db users`` printed the whole database, exit 0, even for a table that exists:
    the element was never read (BACK-2522). Declared nouns refuse one with the same answer."""
    _fail(scheme, resource, unread_element_message(adapter_class, scheme, element),
          adapter_class=adapter_class, code='invalid_request', failure_cause=FailureCause.INVALID_REQUEST)


def _fail_element_not_found(adapter, element_name: str, section: Optional[str], resource: str,
                            scheme: Optional[str], *, request_error: Optional[RequestValidationError] = None) -> NoReturn:
    """Fail an element lookup that found nothing. The adapter's element names go in the
    result (``available_elements``) and, in text, on stderr after the error; help:// adds its
    way back into discovery. This exit used to print on stderr only, so ``--format json``
    got 0 bytes on stdout and --also-json was never written (BACK-1553).

    A name that matches nothing is an invalid request (D6 exit 2, plan rule 9), here for
    every URI adapter as for a bare-path element (BACK-2492); it exited 1, the findings
    code (BACK-2521)."""
    elements = list(adapter.list_elements()) if hasattr(adapter, 'list_elements') else []

    def detail() -> None:
        if elements:
            print(f"Available elements: {', '.join(elements)}", file=sys.stderr)
        if scheme == 'help':
            _print_help_not_found_hints(adapter, element_name, section)

    extra: dict[str, Any] = {'available_elements': elements} if elements else {}
    _fail(scheme or 'unknown', resource, f"Element '{element_name}' not found",
          adapter_class=type(adapter), code='element_not_found', detail=detail,
          request_error=request_error or ElementNotFoundError(element_name, f"Element '{element_name}' not found"),
          failure_cause=FailureCause.INVALID_REQUEST, **extra)


def _render_element(adapter, renderer_class: type[Any], element: Optional[str],
                    resource: str, args: 'Namespace', scheme: Optional[str] = None) -> None:
    """Answer with a specific element from adapter and print it.

    Args:
        adapter: Adapter with get_element() method
        renderer_class: Renderer for element output
        element: Element name (or None to use resource)
        resource: Fallback element name if element is None
        args: CLI arguments
        scheme: URI scheme (used to tailor the not-found hint, e.g. help://)
    """
    _answer(lambda: _element_answer(adapter, renderer_class, element, resource, args, scheme),
            scheme or 'unknown', args).emit()


def _element_envelope(adapter: Any, result: Any, scheme: str, resource: str) -> Any:
    """An element result in the Output Contract envelope, as every structure result is.

    `env://HOME` and other element answers were bare data: no `type`, no
    `contract_version` (BACK-1591). The adapter's own fields win; the type defaults to
    its ELEMENT_RESULT_TYPE, else `<scheme>_element`.
    """
    if not isinstance(result, dict) or 'contract_version' in result:
        return result
    declared = getattr(type(adapter), 'ELEMENT_RESULT_TYPE', None)
    envelope = {
        'contract_version': CONTRACT_VERSION,
        'type': declared if isinstance(declared, str) else f'{scheme}_element',
        'source': f'{scheme}://{resource}',
        'source_type': 'runtime',
    }
    return {**envelope, **result}


def _element_answer(adapter, renderer_class: type[Any], element: Optional[str],
                    resource: str, args: 'Namespace', scheme: Optional[str] = None) -> Answer:
    element_name = element if element else resource
    element_kwargs = {}
    section = getattr(args, 'section', None)
    if section:
        element_kwargs['section'] = section
    result = _call_adapter(lambda: adapter.get_element(element_name, **element_kwargs),
                           scheme or 'unknown', resource or '', type(adapter))
    if result is None:
        _fail_element_not_found(adapter, element_name, section, resource or '', scheme)
    result = _element_envelope(adapter, result, scheme or 'unknown', resource or '')

    # Apply --head/--tail to text-body content (BACK-355).
    # Probe canonical field names; first match wins.
    head = peek(args, 'head')
    tail = peek(args, 'tail')
    if (head or tail) and isinstance(result, dict):
        for field in ('content', 'body'):
            if field in result and isinstance(result[field], str):
                mark(args, 'head', 'tail')
                lines = split_lines(result[field])
                if head:
                    lines = lines[:head]
                else:
                    lines = lines[-tail:]
                result = {**result, field: '\n'.join(lines)}
                break

    return Answer(result, 'element', lambda _answer: _emit_element(result, renderer_class, args, scheme))


def _emit_element(result: Any, renderer_class: type[Any], args: 'Namespace',
                  scheme: Optional[str]) -> None:
    # --outline / --links / --frontmatter: alternate rendering modes on text-body
    # content (BACK-356, BACK-357), dispatched via the _ELEMENT_RENDER_MODES
    # registry (BACK-360). At most one fires since the CLI flags are mutually
    # exclusive.
    if isinstance(result, dict):
        _text_field = next(
            (f for f in ('content', 'body') if f in result and isinstance(result[f], str)),
            None,
        )
        _label = result.get('topic') or result.get('source') or result.get('name') or _text_field

        for _mode in _ELEMENT_RENDER_MODES:
            if _mode(result, args, _text_field, _label):
                return

    _emit_result(result, args, scheme, renderer_class.render_element,
                 exit_code=getattr(renderer_class, 'exit_code', None))


def _build_adapter_kwargs(adapter, args: 'Namespace', scheme: Optional[str] = None, resource: Optional[str] = None) -> dict:
    """Build kwargs for adapter.get_structure() by inspecting signature.

    Args:
        adapter: Adapter instance
        args: CLI arguments
        scheme: Optional URI scheme
        resource: Optional resource string

    Returns:
        Dict of kwargs to pass to get_structure()
    """
    import inspect

    if not hasattr(adapter, 'get_structure'):
        return {}

    sig = inspect.signature(adapter.get_structure)
    kwargs = {}

    # URI parameter - reconstruct full URI for adapters that need it
    if 'uri' in sig.parameters and scheme and resource is not None:
        kwargs['uri'] = f"{scheme}://{resource}"

    # Any get_structure() param whose name matches an args attribute is filled from it
    # (BACK-354); nothing to hand-maintain when a CLI flag is added.
    _skip = {'uri', 'self'}
    for param_name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if param_name in _skip or param_name in kwargs:
            continue
        value = getattr(args, param_name, None)
        if value is not None:
            kwargs[param_name] = value

    return kwargs


def _apply_field_selection(result: dict, args: 'Namespace', scheme: Optional[str] = None) -> dict:
    """Apply --fields: one rule for every adapter (display.formatting.select_fields).

    A name that matches nothing is disclosed, in the result (a ``fields_unmatched`` meta
    warning) and on stderr with the names that do exist, instead of leaving an empty
    object or list of empty objects in silence (BACK-1607). It selects from the JSON
    result: a text renderer is written for the whole result, and given a selection it
    rendered nothing (stats://), zeros (ast://) or crashed (git:// file history), so in
    any other format the flag is left unapplied and a note says so. A failed or
    not-applicable result is left whole: its ``error``/``applicable`` is the answer.
    """
    if not (getattr(args, 'fields', None) and isinstance(result, dict)):
        return result
    if outcome_of(result) in ('failed', 'not_applicable'):
        return result
    if getattr(args, 'format', 'text') != 'json':
        print("Note: --fields selects fields of the JSON result -- add --format json.",
              file=sys.stderr)
        return result
    from reveal.display.formatting import available_fields, select_fields
    fields = [f.strip() for f in args.fields.split(',') if f.strip()]
    selected, unmatched = select_fields(result, fields)
    if unmatched:
        names = ', '.join(unmatched)
        message = (f"--fields: {names} matched no field of this {scheme or 'adapter'}:// result. "
                   f"Fields: {available_fields(result)}")
        meta = selected['meta'] if isinstance(selected.get('meta'), dict) else selected.setdefault('meta', {})
        if not isinstance(meta.get('warnings'), list):
            meta['warnings'] = []
        meta['warnings'].append({'type': 'fields_unmatched', 'fields': unmatched, 'message': message})
        print(f"Note: {message}", file=sys.stderr)
    return selected


def _budget_list_fields(result: dict, adapter=None) -> list[str]:
    """The sliceable list fields present on a structure result.

    Adapter declares them via BUDGET_LIST_FIELD (one name, or a tuple for a result
    with several lists, e.g. hotspots://); falls back to probing for adapters that
    predate it (transition period only). A declared field missing from this result
    (another mode's shape) yields nothing -- never a guess at other lists (BACK-1497).
    A dotted name reaches a nested list (git's repository view, ``commits.recent``; BACK-2667).
    """
    declared = getattr(adapter, 'BUDGET_LIST_FIELD', None) if adapter is not None else None
    if declared:
        names = ((declared,) if isinstance(declared, str)
                 else tuple(declared) if isinstance(declared, (tuple, list)) else ())
        return [name for name in names if isinstance(_list_at(result, name), list)]
    for field_name in ['items', 'results', 'checks', 'commits', 'files']:
        if isinstance(result.get(field_name), list):
            return [field_name]
    return []


def _list_at(result: dict, field: str) -> Any:
    """The value at a budget field's (possibly dotted) name, or None."""
    holder, key = dotted_holder(result, field)
    return holder.get(key) if holder is not None else None


def _put_list(result: dict, field: str, items: list) -> None:
    holder, key = dotted_holder(result, field)
    if holder is not None:
        holder[key] = items


def _apply_budget_constraints(result: dict, args: 'Namespace', adapter=None,
                              scheme: Optional[str] = None) -> dict:
    """Apply --max-items/--max-snippet-chars to a URI result's lists.

    Each list the adapter declares is cut and disclosed on its own, as --head's are
    (BACK-1497). A result with several lists (hotspots:// file and function hotspots,
    reveal:// analyzers/adapters/rules) was left whole, and the ledger said the flag had
    no effect where --head cut every list (BACK-1498). ``meta.budget`` and its cursor
    belong to a one-list result: a cursor is an offset into one list.
    """
    if not isinstance(result, dict):
        return result

    fields = _budget_list_fields(result, adapter)
    max_items = peek(args, 'max_items')
    if not fields or (max_items is None and peek(args, 'max_snippet_chars') is None):
        return result

    from reveal.utils.query import apply_budget_limits

    mark(args, 'max_items', 'max_snippet_chars')
    offset = _page_start(adapter) if len(fields) == 1 else 0
    for field in fields:
        groups, row_keys = _list_at(result, field), getattr(adapter, 'BUDGET_ROW_KEYS', {}).get(field)
        rows = grouped_rows(groups, row_keys) if row_keys else groups
        budget_result = apply_budget_limits(
            rows, max_items=max_items,
            truncate_strings=peek(args, 'max_snippet_chars'), offset=offset)
        items = budget_result['items']
        _put_list(result, field, regroup_rows(groups, row_keys, items) if row_keys else items)
        if budget_result['meta']['truncated']:
            named = _row_key(groups, row_keys) or field
            _record_cut(result, named, len(rows), 'max_items', sole=len(fields) == 1, adapter=adapter, shown=len(items))
            if len(fields) == 1:
                result['meta']['budget'] = _budget_meta_of_cut(
                    budget_result['meta'], result, named)
    if len(fields) > 1 and max_items is not None:
        print(f"Note: --max-items applied to each of {', '.join(fields)} -- "
              f"{scheme or 'this'}:// returns several lists.", file=sys.stderr)
    return result


def _page_start(adapter) -> int:
    """Where the adapter's page starts in its whole answer: its ``?offset=`` (BACK-2276).

    The adapters that apply ``?offset=`` (ast, markdown, json, git, stats/metrics) keep the
    parsed ``ResultControl`` as ``result_control``. The list ``--max-items`` cuts already
    starts at that offset, so the next page is ``offset + returned``; the cursor said
    ``returned`` and a loop that followed it re-read the same page. An adapter with no
    ``result_control`` does not shift its list, and its cursor stays ``returned``.
    """
    from reveal.utils.query import ResultControl
    control = getattr(adapter, 'result_control', None)
    return control.page_start() if isinstance(control, ResultControl) else 0


def _budget_meta_of_cut(budget: dict, result: dict, field: str) -> dict:
    """``meta.budget`` states the total the cut disclosure states (BACK-1645).

    ``apply_budget_limits`` counts the list it was handed, which is already the adapter's
    own page when ast:// capped it at 200 of 247 or git:// stopped one commit past
    ``?limit``. The disclosure merged both cuts into the real total, so the budget block
    takes it from there instead of counting a second time; a lower bound says so.
    """
    entry = next((w for w in truncations_of(result) if w['field'] == field), None)
    if entry is not None:
        budget['total_available'] = entry['total']
        if not entry.get('exact', True):
            budget['total_available_exact'] = False
    return budget


def _row_key(groups: list, row_keys: Optional[Sequence[str]]) -> Optional[str]:
    """The key a list of row groups holds its rows under, which names a cut of them; None for a plain list."""
    return next((key for key in row_keys or () for group in groups if key in group), None)


def _record_cut(result: dict, field: str, total: int, cause: str, sole: bool, adapter=None,
                shown: Optional[int] = None) -> None:
    """Disclose a cut the router made to ``result[field]`` (BACK-1059).

    ``--max-items`` and ``--head/--tail/--range`` slice a list after the adapter built its
    counts, so the result said "45 results" while holding 3, and text renderers showed
    the 3 as complete. The cut becomes a ``note_truncation`` entry, which the router
    prints; a sole list's ``displayed_results`` and every count the adapter declares for
    the list in ``BUDGET_COUNT_FIELDS`` are corrected to what is left (BACK-2653). *shown* is
    given for the rows of a list of row groups, which no one list at *field* holds.
    """
    shown = len(_list_at(result, field)) if shown is None else shown
    note_truncation(result, field, shown, total, cause)
    if shown >= total:
        return
    if sole and isinstance(result.get('displayed_results'), int):
        result['displayed_results'] = shown
    restate_shown_counts(result, getattr(adapter, 'BUDGET_COUNT_FIELDS', {}).get(field, ()), shown)


def _apply_head_tail_range(result: dict, args: 'Namespace', adapter=None,
                           scheme: Optional[str] = None) -> dict:
    """Apply --head/--tail/--range to a directory-shaped URI structure result.

    BACK-1204: these flags already worked on bare-file structural listings
    (display/structure.py cuts the analyzer's result, BACK-1548) and
    on element/text-body retrieval (BACK-355, uri.py's _render_element), but
    were a silent no-op specifically on a URI adapter's structure()-level
    list results (e.g. ast://<dir>'s 'results' field) -- confirmed live:
    'reveal ast://. --head 1 --format json' returned len(results)=200
    unchanged with or without --head 1. Mirrors _apply_budget_constraints's
    field-discovery (BUDGET_LIST_FIELD / probe fallback) since it's the same
    "which field is the sliceable list" question.

    BACK-1497: an adapter whose result holds several lists (hotspots:// file +
    function hotspots, reveal:// analyzers/adapters/rules) declares them all in
    BUDGET_LIST_FIELD and each is sliced. An adapter that declares nothing and has no
    probe-able list says the flag had no effect instead of returning unchanged in
    silence; one that declares a field this result lacks stays silent, since it may
    apply the flag itself (claude:// does, in post_process).
    """
    if not isinstance(result, dict):
        return result

    head = peek(args, 'head')
    tail = peek(args, 'tail')
    range_ = peek(args, 'range')
    if not (head or tail or range_):
        return result

    fields = _budget_list_fields(result, adapter)
    flag = '--head' if head else '--tail' if tail else '--range'
    if not fields:
        # A declared field this result lacks: the adapter may apply the flag itself (claude://
        # reads args.head in post_process); if nothing does, the ledger's note says so.
        if getattr(adapter, 'BUDGET_LIST_FIELD', None) is None:
            mark(args, 'head', 'tail', 'range')
            print(f"Note: {flag} has no effect on {scheme or 'this'}:// -- its result has no "
                  f"list to slice.", file=sys.stderr)
        return result
    mark(args, 'head', 'tail', 'range')
    cause = flag.lstrip('-')
    for field in fields:
        items = _list_at(result, field)
        _put_list(result, field, slice_items(items, head, tail, range_))
        total = len(items)
        _record_cut(result, field, total, cause, sole=len(fields) == 1, adapter=adapter)
    if len(fields) > 1:
        print(f"Note: {flag} applied to each of {', '.join(fields)} -- {scheme or 'this'}:// "
              f"returns several lists.", file=sys.stderr)
    return result


def _render_structure(adapter, renderer_class: type[Any], args: 'Namespace',
                      scheme: Optional[str] = None, resource: Optional[str] = None) -> None:
    """Answer with the full structure from adapter and print it.

    Args:
        adapter: Adapter with get_structure() method
        renderer_class: Renderer for structure output
        args: CLI arguments with optional filter parameters
        scheme: Optional URI scheme (for adapters that need full URI)
        resource: Optional resource string (for adapters that need full URI)
    """
    _answer(lambda: _structure_answer(adapter, renderer_class, args, scheme, resource),
            scheme or 'unknown', args).emit()


def _answer_diagnostic(result: dict, previous: Optional[str] = None) -> Optional[str]:
    """Retain distinct server-only diagnostics before presentation drops fields: the answer's error, else the messages
    of its errors, else of its warnings (each entry's ``message``, never the repr of the list, BACK-2786)."""
    meta = result.get('meta', {})
    message = result.get('error') or _entry_messages(meta.get('errors')) or _entry_messages(meta.get('warnings'))
    if not message:
        return previous
    diagnostic = str(message)
    if previous and previous != diagnostic:
        return f'{previous}\n{diagnostic}'
    return diagnostic


def _entry_messages(entries: Any) -> str:
    """The ``message`` of each ``meta.errors``/``meta.warnings`` entry (its ``type`` when it has none), joined."""
    texts = [str(entry.get('message') or entry.get('type') or '') if isinstance(entry, dict) else str(entry)
             for entry in entries or ()]
    return '; '.join(text for text in texts if text)


def _public_answer_diagnostic(adapter, result: dict, facts) -> Optional[str]:
    """A qualified owner may provide an authored diagnostic for a usage failure, or for an answer that fails
    (``execution_failed``, BACK-2878). Only a usage failure's sentence also becomes the answer's ``error``."""
    from ...utils.results import FailureCause, execution_failed
    if facts is None or not isinstance(result, dict):
        return None
    invalid = FailureCause.INVALID_REQUEST in facts.failures
    if not (invalid or execution_failed(facts)):
        return None
    if not callable(getattr(type(adapter), 'public_diagnostic', None)):
        return None
    diagnostic = adapter.public_diagnostic(result)
    if diagnostic is None:
        return None
    if not isinstance(diagnostic, str):
        raise TypeError('Public answer diagnostic must be a string or None')
    if invalid:
        result['error'] = diagnostic
    return diagnostic


def _bound_text_view(render: Callable, adapter: Any, args: 'Namespace') -> Callable:
    """*render* carrying the text view its adapter declares (``text_row_caps``), unless the request names its own cap."""
    from ...adapters.base import ResourceAdapter
    from ...utils.query_parser import peek_query_items
    caps_of = getattr(type(adapter), 'text_row_caps', None)
    if caps_of is None or caps_of is ResourceAdapter.text_row_caps:
        return render
    max_items = peek(args, 'max_items')
    if max_items is None:
        if 'limit' in dict(peek_query_items(getattr(adapter, 'query_params', None) or {})):
            return render
        if peek(args, 'all', False):  # every row, on a noun with no cap for --all to bind too
            return render

    def view(result: dict) -> Any:
        caps = adapter.text_row_caps(result)  # a None cap: a list with no default cut, which --max-items still reaches
        if max_items is not None and caps:
            # --max-items N cuts each list the text view prints to N rows (BACK-2689): it was noted unused and
            # lifted the default cap instead, so --max-items 1 printed every row.
            mark(args, 'max_items')
            return text_view(result, {key: max_items for key in caps}, type(adapter).BUDGET_ROW_KEYS, 'max_items')
        return text_view(result, {key: cap for key, cap in caps.items() if cap is not None}, type(adapter).BUDGET_ROW_KEYS)

    bound = partial(render)  # a partial takes an attribute, and emit_body looks through it for the renderer's class
    setattr(bound, 'text_view', view)
    return bound


def _structure_answer(adapter, renderer_class: type[Any], args: 'Namespace',
                      scheme: Optional[str] = None, resource: Optional[str] = None, *,
                      source_path: Optional[str] = None, facts_of: Optional[Callable] = None,
                      expected_type: Optional[str] = None, default_fail_on=None) -> Answer:
    from ...adapters.factory import uses_bound_query_call
    structure_kwargs = {} if uses_bound_query_call(type(adapter)) else _build_adapter_kwargs(
        adapter, args, scheme, resource)

    # Get structure from adapter
    scheme_name, source = scheme or 'unknown', resource or ''
    # A failure keeps the identity the owner predicts for this answer (reveal:// unknown section, BACK-2761).
    predict = getattr(type(adapter), 'uri_result_type', None)
    failure_type = expected_type or (predict(source) if predict is not None else None)
    # A qualified owner may reject the request only once it reads (sqlite: no such table, BACK-2521).
    result = _call_adapter(lambda: adapter.get_structure(**structure_kwargs),
                           scheme_name, source, type(adapter), classify_validation=facts_of is not None,
                           adapter=adapter, result_type=failure_type)

    if facts_of is not None:
        from .declared import qualify_declared_answer
        result = qualify_declared_answer(result, adapter, source, expected_type)
    facts = facts_of(result) if facts_of is not None else None
    private_diagnostic = _answer_diagnostic(result) if facts is not None else None

    # Apply post-processing
    result = _apply_head_tail_range(result, args, adapter, scheme)
    result = _apply_budget_constraints(result, args, adapter, scheme)
    post_process = getattr(type(adapter), 'post_process', None)
    if post_process is not None:
        processed = result
        result = _call_adapter(lambda: adapter.post_process(processed, args),
                               scheme_name, source, type(adapter), classify_validation=facts_of is not None,
                               result_type=failure_type)
        if facts_of is not None:
            from ...utils.results import merge_execution_facts
            result = qualify_declared_answer(result, adapter, source, expected_type, prior_facts=facts)
            facts = merge_execution_facts(facts, facts_of(result))
            private_diagnostic = _answer_diagnostic(result, private_diagnostic)

    if source_path is None:
        _echo_source(result, type(adapter), resource)
    else:
        echo_source(result, source_path)

    # Add available elements if adapter supports discovery
    if hasattr(adapter, 'get_available_elements'):
        available_elements = adapter.get_available_elements()
        if available_elements:
            result['available_elements'] = available_elements

    public_diagnostic = _public_answer_diagnostic(adapter, result, facts)

    # Last, so it selects from the result the user would otherwise see (BACK-1607).
    result = _apply_field_selection(result, args, scheme)
    render = _bound_text_view(renderer_class.render_structure, adapter, args)
    return Answer(result, 'structure',
                    lambda answer, *, announce_error=True: _emit_result(result, args, scheme, render,
                                         exit_code=getattr(renderer_class, 'exit_code', None),
                                         execution_facts=facts, execution_answer=answer, announce_error=announce_error,
                                         default_fail_on=default_fail_on,
                                         json_document=getattr(renderer_class, 'json_document', None),
                                         **_render_structure_top_kwargs(renderer_class, args, adapter),
                                         **_render_structure_display_kwargs(renderer_class, args)),
                    execution_facts=facts, private_diagnostic=private_diagnostic, public_diagnostic=public_diagnostic)


def _echo_source(result: Any, adapter_class: type, resource: Optional[str]) -> None:
    """Report ``source`` as the user named the target, for every adapter (BACK-1366)."""
    spelled = (resource or '').partition('?')[0]
    resource_path = getattr(adapter_class, 'resource_path', None)  # calls:// path:name
    echo_source(result, resource_path(spelled) if resource_path and spelled else spelled)


def _emit_result(result: Any, args: 'Namespace', scheme: Optional[str], render,
                 exit_code: Optional[Callable[[Any, str], int]] = None,
                 execution_facts=None, execution_answer=None, announce_error=True,
                 default_fail_on=None, json_document=None, **render_kwargs) -> None:
    """Render a URI result and turn its outcome into the exit code (BACK-1059).

    Every printed URI result, for the CLI and MCP alike, ends here (the emit of a
    structure, element or router-built Answer), so this is the one place a result's outcome
    becomes the exit code and the one place its error is reported; the --stdin document reads the
    same outcome from the unprinted Answer (BACK-1554). Before it, each adapter or renderer decided
    for itself: an error result from calls://, codex://, claude:// or json:// rendered and
    exited 0, which reads as success to a script or agent, and some text renderers dropped
    the error entirely (codex:// with no DB rendered "Codex Sessions: 0 total").

    The error line comes before the render, so renderers add only detail (an example, the
    valid names) and never print the error themselves. The exit comes after it, so
    --format json still prints the whole error envelope. A truncated result exits 0; what
    it left out is printed after the render (print_result_control_notes). A renderer that
    reports findings (a fleet audit with gaps) says so through `exit_code`, acted on here
    after the render instead of by a sys.exit inside the renderer.
    """
    if execution_facts is not None:
        from .declared import emit_declared_result
        emit_declared_result(result, args, scheme, render, execution_facts,
                             execution_answer=execution_answer, announce_error=announce_error,
                             default_fail_on=default_fail_on, json_document=json_document, **render_kwargs)
        return
    output_format = args.format
    if json_document is None:  # else the document built from it carries the block (BACK-2976)
        result = attach_provenance(result)
    outcome = announce_outcome(result, f"{scheme or 'unknown'}://")
    failure = write_requested_artifact(lambda: write_also_json(result, args, render, json_document=json_document, **render_kwargs), result)
    emit_rendered(render, result, output_format, **render_kwargs)
    if failure is not None:
        # Preserve result-control disclosures, then let the requested write failure outrank source failure.
        print_result_control_notes(result, output_format)
        sys.exit(3)
    conclude_outcome(result, outcome, output_format)
    code = legacy_exit_code(result, 'structure', exit_code, output_format)
    if code:
        sys.exit(code)


def legacy_exit_code(result: Any, kind: str, exit_code: Optional[Callable[[Any, str], int]] = None,
                     output_format: str = 'text') -> int:
    """The exit an answer without execution facts has alone. A check (*kind* ``'check'``) exits with its own
    ``exit_code``, its verdict (failure 2, warning 1: BACK-1557); a failed answer 1 (conclude_outcome); any other answer
    its renderer's findings code (*exit_code*: a fleet audit with gaps exits 2, BACK-1758), else 0. The emitters exit
    with it, and a ``--stdin`` document entry carries the same exit (COMMAND_MODEL "Transports", BACK-2660)."""
    if kind == 'check':
        return cast(int, result.get('exit_code', 0)) if isinstance(result, dict) else 0
    if outcome_of(result) == 'failed':
        return 1
    return exit_code(result, output_format) if exit_code else 0


def announce_outcome(result: Any, label: str) -> Outcome:
    """A result's outcome; a failed one's error goes to stderr here, once (BACK-1059).

    `label` names what failed: `<scheme>://` for a URI, the path for a file view."""
    outcome = outcome_of(result)
    if outcome == 'failed':
        print(f"Error ({label}): {result['error']}", file=sys.stderr)
    return outcome


def conclude_outcome(result: Any, outcome: Outcome, output_format: str) -> None:
    """After the render: print what a cut list left out and a sort field that sorted nothing;
    exit 1 on a failed result."""
    print_result_control_notes(result, output_format)
    if outcome == 'failed':
        sys.exit(1)


def _render_structure_detail_kwargs(renderer_class: type, adapter: Any) -> dict:
    """Opted-in renderers receive the bound detail value, even when there are no rows."""
    if getattr(renderer_class, 'ACCEPTS_DETAIL', False) is True:
        for spec in getattr(type(adapter), 'PARAM_SPECS', ()):
            if spec.name == 'detail':
                return {'detail': spec.read(adapter.query_params)}
    return {}


def _render_structure_display_kwargs(renderer_class: type, args: 'Namespace') -> dict:
    """The request's display settings for a renderer that declares ``ACCEPTS_DISPLAY`` (Claude's snippet width and
    message range, BACK-2996): the renderer's own ``display_of(args)`` reads them from the request, so the answer's JSON
    never carries them. A renderer that declares none is handed none."""
    if getattr(renderer_class, 'ACCEPTS_DISPLAY', False) is not True:
        return {}
    return {'display': renderer_class.display_of(args)}  # type: ignore[attr-defined]


def _render_structure_top_kwargs(renderer_class: type, args: 'Namespace', adapter: Any = None) -> dict:
    """Forward --all, or the adapter's own ``?top=N``, to render_structure() (BACK-1226, BACK-1606). A noun's legacy
    --verbose reaches it as that top (BACK-2654 note #17).

    render_structure(result, args.format) never passed args.top/all/verbose through
    for ANY URI-invoked renderer, so overview://'s per-section caps (Components,
    Entry points, Language, Hotspots) were unreachable via --all/--verbose and even
    via a working ?top=N query string (the resolved top never left get_structure()).
    The same held for deps:// and architecture://: their help documents ``?top=N``
    ("items per section") and the text view still cut every section at the
    renderer's default (BACK-1606).

    Scoped to renderers that declare ACCEPTS_TOP (overview, deps, architecture) rather than fixed generically:
    sibling renderers declare differently-typed/shaped 'top' params or none at all
    (contracts.py) that were never designed to receive a value
    from here, and forwarding blind would either crash them or silently change
    behavior nobody asked this ticket to touch.
    """
    detail_kwargs = _render_structure_detail_kwargs(renderer_class, adapter)
    if getattr(renderer_class, 'ACCEPTS_TOP', False) is True and peek(args, 'all', False):
        mark(args, 'all')
        from ...defaults import UNLIMITED_TOP
        return {'top': UNLIMITED_TOP, **detail_kwargs}
    declarations = getattr(type(adapter), 'PARAM_SPECS', ())
    if isinstance(declarations, tuple):
        for spec in declarations:
            if spec.name == 'top' and spec.role == 'presentation':
                top = spec.read(adapter.query_params)
                # Caps row: a top whose declared zero is 'all' reaches the renderer as None, uncapped (BACK-2654)
                return {'top': None if top == 0 and spec.zero_policy == 'all' else top, **detail_kwargs}
    if getattr(renderer_class, 'ACCEPTS_TOP', False) is not True:
        return detail_kwargs
    params = getattr(adapter, 'query_params', None)
    if isinstance(params, dict) and params.get('top') is not None:
        return {'top': adapter.int_param('top', 0), **detail_kwargs}
    return detail_kwargs

def handle_adapter(adapter_class: type, scheme: str, resource: str,
                   element: Optional[str], args: 'Namespace', *, answer_consumer=None) -> None:
    """Handle adapter-specific logic for different URI schemes.

    All adapters now use the renderer-based system with generic handler.

    Args:
        adapter_class: The adapter class to instantiate
        scheme: URI scheme (env, ast, etc.)
        resource: Resource part of URI
        element: Optional element to extract
        args: CLI arguments
    """
    generic_adapter_handler(adapter_class, _renderer_class_of(scheme), scheme, resource,
                            element, args, **({'answer_consumer': answer_consumer} if answer_consumer is not None else {}))


def _renderer_class_of(scheme: str) -> type[Any]:
    from ...adapters.base import get_renderer_class
    renderer_class = get_renderer_class(scheme)
    if not renderer_class:
        # This shouldn't happen if adapter is properly registered
        print(f"Error: No renderer registered for scheme '{scheme}'", file=sys.stderr)
        print("This is a bug - adapter is registered but renderer is not.", file=sys.stderr)
        sys.exit(1)
    return renderer_class
