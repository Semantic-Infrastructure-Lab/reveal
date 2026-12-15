"""A bound request rendered as the canonical request of each transport (BACK-2716 step 2).

One request, three spellings that answer with equal JSON and exit: the CLI and ``--stdin`` line
(``reveal calls src --callers main``), MCP (``reveal_run(["calls", "src", "--callers", "main"])``) and Python
(``api.query("calls", "src", callers="main")``). The words come from the noun's declarations, never a hand table:
the controls the request gave, in declaration order, each as the first long flag its parser reads, with the value
spelled as ``typed_words`` spells it, so the Python form is the inverse of what ``api.query`` accepts and the CLI
form is what the noun parser parses.
"""
import json
import shlex
import argparse
from typing import Any, Dict, List, Mapping, Optional, Tuple, cast

from ...utils.query_binding import switch_value


FORMS = ('cli', 'mcp', 'python')

# The walk's request controls every walking noun's parser carries beside its declared ones.
_WALK_CONTROLS = ('all', 'exclude', 'respect_gitignore')


def _request_dests(adapter: Any) -> set:
    from ...utils.query_binding import legacy_flag_dests
    dests = set(_WALK_CONTROLS) | set(getattr(adapter, 'CLI_PRESENTATION_FLAGS', ()))
    if callable(getattr(adapter, 'reconfigure_base_path', None)):
        dests.add('base_path')
    for spec in adapter.PARAM_SPECS:
        if spec.cli is not None:
            dests.add(spec.cli.dest or spec.name)
        dests.update(legacy_flag_dests(spec))
    # The global --verbose binds where verbose_binding takes it (the noun's legacy word, else detail=full), so the
    # keyword answers as the flag does (BACK-2622: api.query('overview', P, verbose=True) was an unsupported control).
    if any('verbose' in spec.spellings or spec.name == 'detail' for spec in adapter.PARAM_SPECS):
        dests.add('verbose')
    return dests


def typed_options(parser: argparse.ArgumentParser, adapter: Any) -> Dict[str, Tuple[str, argparse.Action]]:
    """keyword -> (the long flag it writes, its action), for every request control the noun's *parser* reads."""
    dests = _request_dests(adapter)
    options: Dict[str, Tuple[str, argparse.Action]] = {}
    for action in parser._actions:
        if action.dest not in dests:
            continue
        for flag in action.option_strings:
            if flag.startswith('--'):
                options.setdefault(flag[2:].replace('-', '_'), (flag, action))
    return options


def _value_word(keyword: str, flag: str, action: argparse.Action, item: Any) -> str:
    """One value after *flag*: ``--flag=VALUE`` (a value that starts with '-' stays a value), a bare ``--flag`` for
    True on a flag whose value is optional, ``true``/``false`` for any other boolean."""
    from ...errors import RequestValidationError
    if isinstance(item, bool):
        if item and action.nargs == '?':
            return flag
        item = 'true' if item else 'false'
    elif not isinstance(item, (str, int, float)):
        raise RequestValidationError(f'{keyword} takes a string or number, got {type(item).__name__}')
    return f'{flag}={item}'


def _flag_words(keyword: str, flag: str, action: argparse.Action, value: Any) -> List[str]:
    """The words *value* is spelled as after *flag*; None, and False on a flag that takes no value, select nothing
    (the declared default)."""
    from ...errors import RequestValidationError
    if value is None:
        return []
    if action.nargs == 0:
        if not isinstance(value, bool):
            raise RequestValidationError(f'{keyword} takes True or False, got {value!r}')
        return [flag] if value else []
    values = list(value) if isinstance(value, (list, tuple)) else [value]
    if action.nargs == '+':  # one flag, then its words: --tests a b
        return [flag, *(_value_word(keyword, flag, action, item).partition('=')[2] for item in values)]
    if len(values) > 1 and not isinstance(action, argparse._AppendAction):
        # Equal values are one setting, as a flag given twice alike is (COMMAND_MODEL "Conflicting values", BACK-2975).
        if any(type(item) is not type(values[0]) or item != values[0] for item in values):
            raise RequestValidationError(f'{keyword} takes one value, got {len(values)}')
        values = values[:1]
    return [_value_word(keyword, flag, action, item) for item in values]


def typed_words(parser: argparse.ArgumentParser, adapter: Any, controls: Mapping[str, Any]) -> List[str]:
    """The noun's flags for *controls*; a keyword that names no request control is the unsupported-control error
    (``UnsupportedOverrideError``, rule 3's message), raised before anything runs."""
    options = typed_options(parser, adapter)
    unknown = [keyword for keyword in controls if keyword not in options]
    if unknown:
        from ...errors import UnsupportedOverrideError
        from ...utils.query_binding import unsupported_controls_message
        raise UnsupportedOverrideError(unsupported_controls_message(adapter.PARAM_SPECS, unknown))
    words: List[str] = []
    for keyword, value in controls.items():
        flag, action = options[keyword]
        words.extend(_flag_words(keyword, flag, action, value))
    return words


class UnrenderableRequest(ValueError):
    """A request that gives a control no flag of its noun spells: it has no canonical form to recommend, so it says no
    request note (a standalone legacy word keeps its own row's note)."""


def spec_flag(spec: Any, parser: argparse.ArgumentParser, adapter: Any) -> Optional[str]:
    """The long flag that spells *spec*: its own first one, never a legacy flag that shares its dest (calls: --target also
    writes callers); a spec with no CLI binding of its own is read by the parser's flag whose dest is its name (the walk's
    ``--all`` and ``--respect-gitignore``, the global ``--format``), unless another declaration binds that flag: Claude's
    ``--tail`` is the flag-only row slice (``tail_rows``), not the legacy ``?tail`` turn slice."""
    if spec.cli is not None:
        return next((flag for flag in spec.cli.flags if flag.startswith('--')), None)
    bound = {flag for other in adapter.PARAM_SPECS if other.cli is not None for flag in other.cli.flags}
    for action in parser._actions:
        if action.dest == spec.name:
            flag = next((flag for flag in action.option_strings if flag.startswith('--')), None)
            return None if flag in bound else flag
    return None


def _given_flags(parser: Any, adapter: Any, params: Mapping[str, Any]) -> List[Tuple[Any, str]]:
    """(spec, flag) for every declared control *params* gave, in declaration order; a given control no flag spells raises
    ``UnrenderableRequest`` (recommending the request without it would recommend a different request)."""
    from ...utils.query_binding import given_controls
    given = given_controls(params)
    flags = []
    for spec in adapter.PARAM_SPECS:
        if spec.name not in given:
            continue
        flag = spec_flag(spec, parser, adapter)
        if flag is None:
            raise UnrenderableRequest(f'{spec.name} has no flag on this noun')
        flags.append((spec, flag))
    return flags


def canonical_where_terms(spec: Any, terms: List[Any]) -> List[Any]:
    """*terms* of a where control on their canonical fields: a retired field that answers as another field is spelled as
    that field (``type!=x`` is ``kind!=x``); a retired field without one has no canonical form (``UnrenderableRequest``)."""
    from ...utils.query_binding import where_fields
    from ...utils.query_parser import QueryParams
    words = dict(spec.field_words)
    canonical = []
    for term in terms:
        field = next(iter(where_fields(QueryParams({spec.name: [term]}), spec)), '')
        if field in spec.retired_fields:
            if field not in words:
                raise UnrenderableRequest(f'where field {field!r} retired with no canonical field')
            text = str(term)
            start = text.index(field)
            term = text[:start] + words[field] + text[start + len(field):]
        canonical.append(term)
    return canonical


# A standalone legacy word (``Retirement.standalone``: calls ``root``, overview ``top``) answers differently from its
# replacement's canonical control, so the request that spells it is not the request to recommend: a note never names a
# spelling that itself retires (COMMAND_MODEL "Retirement notes", BACK-2751). Where the row's replacement IS a flag of the
# same noun that answers the same, the request is recommended in that flag: ``(noun, word)`` -> ``value -> (keyword,
# value)``, or ``None`` to leave the word out (a default). Every other standalone word (another noun, another tool, an
# answer no flag spells: metrics ``hotspots`` lists every file where ``--view hotspots`` lists those with findings) has
# no canonical form: ``UnrenderableRequest``, so the request says no note and each retired
# spelling says its own row.
def _no_form(word: str) -> UnrenderableRequest:
    return UnrenderableRequest(f'{word} is a retiring spelling with no canonical form')


def _overview_top(value: Any) -> Optional[Tuple[str, Any]]:
    if not value:  # top=0 shows no graph rows; no limit value spells that
        raise _no_form('top=0')
    return 'limit', value


_LEGACY_REQUEST: Dict[Tuple[str, str], Any] = {
    ('overview', 'top'): _overview_top,
    # No equivalent flag: None. tests/test_request_note_names_no_retiring_flag_back2751.py requires this table to list
    # exactly the standalone rows a flag spells, so a new standalone word is decided here.
    ('calls', 'root'): None,          # --callees answers the same walk in another result type (conformance rule 24)
    ('calls', 'modules'): None,       # another noun
    ('calls', 'external'): None,      # another noun
    ('metrics', 'hotspots'): None,
    ('metrics', 'top'): None,
    ('surface', 'top'): None,         # text entries only; limit also caps the JSON
}


def _legacy_translation(noun: Optional[str], spec: Any, keyword: str, value: Any) -> Optional[Tuple[str, Any]]:
    """(keyword, value) a control is recommended as, None to leave it out. A standalone legacy word (listed in
    ``_LEGACY_REQUEST``) is its replacement flag's equivalent or has no canonical form (``UnrenderableRequest``); any other
    control is recommended as typed, under *keyword*. *noun* None (a caller without one) recommends every control as typed."""
    key = (noun or '', spec.name)
    if key not in _LEGACY_REQUEST:
        return keyword, value
    translate = _LEGACY_REQUEST[key]
    if translate is None:
        raise _no_form(spec.name)
    return cast(Optional[Tuple[str, Any]], translate(value))


def canonical_controls(parser: Any, adapter: Any, params: Mapping[str, Any],
                       walk_policy: Optional[bool] = None, noun: Optional[str] = None) -> Dict[str, Any]:
    """keyword -> value for every request control *params* gave, in declaration order.

    *params* is a bound ``QueryParams`` (after ``prepare_declared_params`` and ``join_uri_and_flags``: legacy words are
    already translated, ``top=5`` is ``limit``). *walk_policy* is a URI's ``respect_gitignore`` value, which every URI
    entry point splits off before binding (``split_respect_gitignore``): ``--respect-gitignore on|off``. A presentation
    flag the request gave (``--format``) is no request control: ``presentation_words`` spells it for the CLI and MCP
    forms, and a Python answer is the JSON document."""
    options = typed_options(parser, adapter)
    controls: Dict[str, Any] = {}
    if walk_policy is not None and 'respect_gitignore' in options:
        controls['respect_gitignore'] = 'on' if walk_policy else 'off'
    for spec, flag in _given_flags(parser, adapter, params):
        keyword = flag[2:].replace('-', '_')
        if keyword in options:
            value = _flag_value(spec, _unread(params, spec.name))
            if spec.retired_values and value in spec.retired_values:
                raise UnrenderableRequest(f'{spec.name}={value} is a retired value with no canonical form')
            if spec.retired_fields and isinstance(value, (list, tuple)):
                value = canonical_where_terms(spec, list(value))
            if spec.convert is switch_value and isinstance(value, bool):
                value = 'on' if value else 'off'  # a switch is spelled on|off (COMMAND_MODEL "Switches", BACK-2622)
            translated = _legacy_translation(noun, spec, keyword, value)
            if translated is not None:
                controls[translated[0]] = translated[1]
    return controls


def presentation_words(parser: Any, adapter: Any, params: Mapping[str, Any], noun: Optional[str] = None) -> List[str]:
    """The words of the presentation flags *params* gave (a URI's ``?format=dot`` is ``--format=dot``)."""
    options = typed_options(parser, adapter)
    words: List[str] = []
    for spec, flag in _given_flags(parser, adapter, params):
        if flag[2:].replace('-', '_') not in options:
            action, value = parser._option_string_actions[flag], _flag_value(spec, _unread(params, spec.name))
            _legacy_translation(noun, spec, flag[2:].replace('-', '_'), value)  # a retiring presentation word has no form to recommend
            if action.choices is not None and value not in action.choices:  # calls ?format=dot: --format has no dot
                raise UnrenderableRequest(f'{flag} does not offer {value!r}')
            words.extend(_flag_words(spec.name, flag, action, value))
    return words


def _unread(params: Mapping[str, Any], name: str) -> Any:
    """A bound value without recording that the answer read it: ``QueryParams`` marks every ``[]`` and ``get`` as a read,
    and the answer's own unread-control checks must see exactly what the request gave."""
    return dict.__getitem__(params, name)  # type: ignore[index]


def _flag_value(spec: Any, raw: Any) -> Any:
    """One bound control as its flag takes it: a URI-spelled value decoded as the binder decodes it, and a comma-separated
    list (``?columns=a,b``) as the one comma-joined value its flag reads (``--columns a,b``), unless the flag repeats or takes
    several words."""
    from ...utils.query_binding import _decode_value
    value = spec.validate(_decode_value(spec, raw))
    one_word = spec.cli_action != 'append' and getattr(spec.cli, 'nargs', None) != '+'
    if isinstance(value, (list, tuple)) and one_word:
        return ','.join(str(item) for item in value)
    return value


def _cli_words(words: List[str]) -> List[str]:
    """``--flag=VALUE`` as the two words ``--flag VALUE``, except a value that starts with '-' (it stays one word, so
    the parser cannot read it as an option)."""
    spelled: List[str] = []
    for word in words:
        flag, equals, value = word.partition('=')
        if equals and flag.startswith('--') and value and not value.startswith('-'):
            spelled.extend((flag, value))
        else:
            spelled.append(word)
    return spelled


def _target_words(target: Optional[str], words: List[str]) -> List[str]:
    """The target first, after '--' when it would read as an option."""
    if target is None:
        return words
    if target.startswith('-'):
        return [*words, '--', target]
    return [target, *words]


def cli_argv(noun: str, target: Optional[str], words: List[str]) -> List[str]:
    """The argv after ``reveal`` that runs the request (what MCP's ``reveal_run`` takes)."""
    return [noun, *_target_words(target, _cli_words(words))]


def _python_value(value: Any) -> str:
    return repr(value)


def python_call(noun: str, target: Optional[str], controls: Mapping[str, Any]) -> str:
    """``api.query("calls", "src", callers="main")``; a keyword that is a Python keyword goes in ``**{...}``."""
    import keyword as pykeyword
    args = [json.dumps(noun)]
    if target is not None:
        args.append(json.dumps(target))
    plain = [f'{key}={_python_value(value)}' for key, value in controls.items() if not pykeyword.iskeyword(key)]
    reserved = {key: value for key, value in controls.items() if pykeyword.iskeyword(key)}
    args.extend(plain)
    if reserved:
        args.append('**{' + ', '.join(f'{json.dumps(key)}: {_python_value(value)}' for key, value in reserved.items()) + '}')
    return f'api.query({", ".join(args)})'


def render_request(form: str, noun: str, target: Optional[str], params: Mapping[str, Any], *,
                   parser: argparse.ArgumentParser, adapter: Any, walk_policy: Optional[bool] = None,
                   presentation: bool = True) -> str:
    """The canonical request for a bound request, in the *form* of one transport (``FORMS``). *parser* and *adapter* are
    the noun's declared parser and adapter class, given by the caller: this module reads declarations and imports no
    router (the router imports it). *walk_policy*: ``canonical_controls``. *presentation* False leaves out the request's
    presentation flags: the invocation typed its own ``--format``/``--output``, which the URI's lost to."""
    if form not in FORMS:
        raise ValueError(f'form is one of {FORMS}, not {form!r}')
    controls = canonical_controls(parser, adapter, params, walk_policy, noun)
    if form == 'python':
        return python_call(noun, target, controls)
    shown = presentation_words(parser, adapter, params, noun) if presentation else []
    argv = cli_argv(noun, target, [*typed_words(parser, adapter, controls), *shown])
    if form == 'mcp':
        return f'reveal_run({json.dumps(argv)})'
    return 'reveal ' + shlex.join(argv)


def plain_path(adapter: Any, resource: str) -> bool:
    """Whether a URI's *resource* is a plain path, from the noun's declarations (no per-noun table): its subcommand's
    positional is a path (``RESOURCE_SPEC.name``; Claude's and Codex's is a ``resource``: sessions, a session id, a named
    resource), the resource holds none of the address marks the noun declares (``RESOURCE_SPEC.address``: git's
    ``app.py@main``), and the declared ``resource_path`` hook, the part a path preflight resolves, is the whole resource
    (a JSON key path ``data.json/users``, Calls' ``path:name``). A noun need not walk the filesystem: git's paths name
    files in a repository (``filesystem=False``) and are plain paths all the same (BACK-2726 form ruling, BACK-2734)."""
    import os
    from pathlib import Path
    spec = getattr(adapter, 'RESOURCE_SPEC', None)
    if spec is None or spec.name != 'path' or any(mark in resource for mark in spec.address):
        return False
    resolve = getattr(adapter, 'resource_path', None)
    if not callable(resolve) or not resource:
        return True
    return Path(os.path.expanduser(resolve(resource))) == Path(os.path.expanduser(resource))


def _subcommand_reads_back(parser: argparse.ArgumentParser, adapter: Any, resource: str, line: str) -> bool:
    """Whether the noun parser reads the subcommand *line* back with *resource* as its target (the round trip a
    subcommand recommendation must pass; argparse's own refusal text is not the caller's to see)."""
    import contextlib
    import io
    from ...errors import RequestValidationError
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            args = parser.parse_args(shlex.split(line)[2:])
    except (RequestValidationError, SystemExit, ValueError):
        return False
    return getattr(args, adapter.RESOURCE_SPEC.name, None) == (resource or None)


def _named_resource(adapter: Any, resource: str) -> str:
    """The resource a URI names, as a command types it: decoded as the answer's own binding decodes it (an existing
    literal ``%20`` path stays). The note is rendered after that binding; a refusal at the cut is rendered before it, and
    named ``project%20x``, which no command finds (BACK-2973). One that does not bind is named as typed."""
    from ...utils.query_binding import bind_resource_path, expand_resource_user
    if not resource:
        return resource
    try:
        return bind_resource_path(adapter.RESOURCE_SPEC, expand_resource_user(resource), transport='uri',
                                  resolve=getattr(adapter, 'resource_path', None), validate_kind=False)
    except (ValueError, OSError):
        return resource


def render_uri_request(form: str, scheme: str, resource: str, params: Mapping[str, Any], *,
                       parser: argparse.ArgumentParser, adapter: Any, walk_policy: Optional[bool] = None,
                       presentation: bool = True) -> str:
    """What a URI request is a retiring spelling of, in one transport's form (BACK-2716 step 3). An analysis-only
    scheme names a path and selects an analysis: ``reveal NOUN TARGET --flags``. So does a resource scheme whose
    resource is a plain path (``plain_path``) when the subcommand reads it back: ``json://data.json?schema`` is
    ``reveal json data.json --view schema`` (D1, BACK-2734). A resource that names an address keeps it and takes the
    flags: ``reveal git://app.py@main --limit 5``; on MCP that is ``reveal_run(["git://app.py@main", ...])`` and in
    Python ``api.query("git://app.py@main", limit=5)``. *walk_policy*, *presentation*: ``render_request``."""
    keywords = dict(parser=parser, adapter=adapter, walk_policy=walk_policy, presentation=presentation)
    resource = _named_resource(adapter, resource)
    if getattr(adapter, 'ANALYSIS_ONLY', False):
        return render_request(form, scheme, resource or None, params, **keywords)
    if plain_path(adapter, resource) and _subcommand_reads_back(
            parser, adapter, resource, render_request('cli', scheme, resource or None, params, **keywords)):
        return render_request(form, scheme, resource or None, params, **keywords)
    controls = canonical_controls(parser, adapter, params, walk_policy, scheme)
    uri = f'{scheme}://{resource}'
    if form == 'python':
        call = python_call(scheme, None, controls)
        return call.replace(f'api.query({json.dumps(scheme)}', f'api.query({json.dumps(uri)}', 1)
    words = [*typed_words(parser, adapter, controls), *(presentation_words(parser, adapter, params, scheme) if presentation else [])]
    argv = [*_target_words(uri, _cli_words(words))]
    if form == 'mcp':
        return f'reveal_run({json.dumps(argv)})'
    return 'reveal ' + shlex.join(argv)
