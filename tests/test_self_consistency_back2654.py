"""Reveal's own spellings follow its rules (BACK-2654 Step 5, COMMAND_MODEL "Cross-noun rules and conformance").

Every URI or command reveal itself prints or builds must run under the cross-noun rules without an invalid-request
exit 2 and without a retirement note: a hint that teaches a retired spelling, or one the rules reject, sends the reader
to a note or an error, and a spelling reveal builds for itself breaks at the cut. Everything is collected from its
producers, never from a hand list:

- printed: next-step hints, breadcrumbs and every other line of each declared noun's answers (text and JSON, the
  default request, each canonical view or mode, and requests that make a noun print its cut hints), the file route's
  breadcrumbs, the help pages (``--agent-help``, ``help://``, ``help://quick``, ``help://examples/<task>``,
  ``help://<noun>`` and ``help://schemas/<noun>`` in text and JSON, each subcommand's ``--help``), each declared
  control's ``examples`` and the MCP tool descriptions. Each command found is mapped onto the recipe harness's fixture
  (placeholders and paths, as the recipe gate maps them), run with ``--format json`` and judged by the answer itself:
  ``meta.errors`` naming ``invalid_request`` with exit 2, or a ``retired_spelling`` entry in ``meta.warnings``. "Not
  found" answers are not judged: they say the fixture lacks the name, not that the spelling is wrong. A bare flag in a
  hint or help line ("use --verbose for the full text") is checked against the noun's retired CLI spellings.
- built: the query fragment each global flag injects into a declared noun's URI, and the queries and typed parameters
  a noun builds for the nouns it composes in-process. No note is printed for those (notes come from the spelling the
  caller typed), so they are judged at the one binder every declared noun goes through: a request typed canonically
  must bind no legacy spelling.

Requests are built from the declarations' current forms (the conformance file's ``FORMS`` and ``_requests``: the
subcommand for every noun that has one, ``NOUN://T --flags`` for a resource), never as ``NOUN://TARGET?query``, and
nothing that retires is collected: a retired noun, a legacy control and a retiring flag leave the surfaces at the cut. A
request the cut refuses is never a source: a collected surface that is refused fails by name, a judged command counts only
when it answers (exit 0, 1 or 3), and a retirement refusal is a fault that no exemption excuses. What a refusal teaches
is judged apart (``test_a_refusal_teaches_a_command_that_answers``).

A retired scheme's own help and answers may name that scheme, and a legacy control's own example may spell it (each is
that row's note); the other exemptions are written below with their reasons. The generated row family for bare
shared-control keys on the open-field nouns (``param:NOUN.NAME``: ``markdown://docs?kind=guide`` now notes
``where=kind=guide``) is not in RETIREMENTS; the binder check and the retired-names doc ratchet both read it
(``invocation.generated_retirements``).
"""
import asyncio
import io
import json
import re
import shlex
import socket
from pathlib import Path

import pytest

from conftest import is_request_note, said_row
from test_example_recipes_run import PLACEHOLDERS, harness  # noqa: F401  (the module-scoped fixture)
from test_vocabulary_conformance_back2654 import FORMS, TARGETS, _answers, _requests, at_the_cut  # noqa: F401
from claude_session_fixture import SESSION_NAMES
from reveal.adapters.base import get_adapter_class, list_supported_schemes
from reveal.adapters.factory import uses_bound_query_call
from reveal.adapters.help import _EXAMPLE_RECIPES
from reveal.cli.invocation import COMMANDS, RETIREMENTS, SWITCHES, refused_noun_row
from reveal.cli.routing.declared import declared_adapter_class

pytestmark = pytest.mark.contract


def _declared_nouns():
    subcommands = {name for name, spec in COMMANDS.items() if spec.declared_adapter}
    bound = {scheme for scheme in list_supported_schemes() if uses_bound_query_call(get_adapter_class(scheme))}
    return sorted(subcommands | bound)


NOUNS = _declared_nouns()
SUBCOMMANDS = [noun for noun in NOUNS if noun in COMMANDS]
_RETIRED_SCHEMES = {noun for noun in NOUNS if f'scheme:{noun}' in RETIREMENTS}
_SCHEMES = '|'.join(sorted(NOUNS, key=len, reverse=True))
URI = re.compile(rf"(?<![\w/.-])(?:{_SCHEMES})://[^\s'\"`|]*")
COMMAND = re.compile(rf"(?<![\w/.-])reveal\s+(?:{_SCHEMES})(?=\s|$)[^\n`|#\\]*")
# A resource URI printed with its flags (``reveal help://search --match TEXT``, or a schema example's ``help://search
# --match callers``, alone or as a JSON string: COMMAND_MODEL rule 1, a URI takes the noun's flags): one request, judged
# with its flags, not the bare URI it starts with (BACK-2773).
URI_COMMAND = re.compile(rf"(?:(?<![\w/.-])reveal\s+'?|^|(?<=\"))((?:{_SCHEMES})://[^\s'\"`|]*)'?(?=\s+--?\w)"
                         rf"[^\n`|#\\\"]*")
# Prose that ends a command quoted in a sentence: "reveal calls <path> --callers NAME - CLI subcommand form". A shell
# redirection ends a command as a pipe does (``reveal metrics src --format=json > stats.json``; BACK-2726).
_PROSE_END = re.compile(r'\s(?:[-\u2014]|or|and|instead|then|for)(?:\s|$)|\s\(|\s{2,}\S|[,;](?:\s|$)|\.\s|\.$|\s>>?\s')
# A sentence that shows a request in order to say it is refused: its exit 2 is the point, not a fault.
_REFUSED = re.compile(r'\bexits? 2\b')

_ANSWER_TARGETS = {'claude': 'sessions', 'codex': '', 'env': '', 'git': 'proj/app.py', 'json': 'proj/data.json',
                   'sqlite': 'proj/app.db',
                   'xlsx': 'proj/sheets.xlsx'}
_DEFAULT_ARGS = {'calls': ('--callers', 'main')}
# Requests that make a noun print its cut hints ("... 45 more chars, use ... for the full text"): a low snippet budget,
# and every session view of a session whose texts outgrow each fixed display cut (``long_session``): (resource, flags).
_LONG_VIEWS = tuple((view, ()) for view in ('', '/messages', '/message/0', '/message/1', '/message/2', '/exchanges',
                                            '/prompts', '/thinking', '/tools', '/errors', '/workflow', '/timeline',
                                            '/digest', '/message')) + (
    ('', ('--tools', 'Bash')), ('/messages', ('--detail', 'raw')), ('/prompts', ('--detail', 'raw')))
_CUT_SURFACES = (('claude://session/infernal-earth-0118/messages', '--max-snippet-chars', '10'),
                 ('claude://session/infernal-earth-0118', '--tools', 'Bash', '--max-snippet-chars', '10'),
                 *((f'claude://session/long-session{view}', *flags) for view, flags in _LONG_VIEWS))
# ``reveal check FILE`` is the file route's lint (``FILE --check`` retires, row ``flag:--check``).
_FILE_ROUTE = (('proj/app.py',), ('proj/app.py', 'main'), ('proj/README.md',), ('proj/data.json',), ('proj',),
               ('check', 'proj/app.py'))
# A refusal of a retired spelling (its row's text), as against an invalid request: the first is never a source of hints
# and never excused (the same pattern as cut_vacuous_probe).
REFUSAL = re.compile(r'(?:request|query string) is deprecated|:// is deprecated|is deprecated; use|was removed; use')

@pytest.fixture(scope='module', autouse=True)
def sheets_workbook(harness):
    """A workbook holding the sheet names xlsx's help and guide examples use (Sales, Data, ...), the target every
    xlsx example runs on (BACK-2626): a sheet a fixture lacks is a not-found answer, not a spelling fault."""
    openpyxl = pytest.importorskip('openpyxl')
    wb = openpyxl.Workbook()
    wb.active.title = 'Sales'
    wb.active.append(['region', 'revenue', 'total'])
    wb.active.append(['west', 100, '=B2*2'])
    for name in ('Data', 'Summary', 'Sheet1', 'Budget'):
        wb.create_sheet(name).append(['error', 'pattern'])
    wb.save(str(harness.root / 'proj' / 'sheets.xlsx'))
    from doc_command_fixture import _add_power_queries
    _add_power_queries(harness.root / 'proj' / 'sheets.xlsx', ('SalesData', 'Sales Data'))
    return harness


@pytest.fixture(scope='module')
def long_session(harness):
    """A recorded session in the harness's Claude home whose prompt, answer, thinking, tool output and Bash command
    each outgrow the display cuts, so the session views print their "N more chars" hints."""
    from claude_session_fixture import PROJECT_DIR, _record, _tool_result, _tool_use, _write_jsonl
    text = 'a long line of session text ' * 40
    turns = [
        ('user', {'role': 'user', 'content': text}),
        ('assistant', {'role': 'assistant', 'model': 'claude-opus-4-7', 'content': [
            {'type': 'thinking', 'thinking': text}, {'type': 'text', 'text': text},
            _tool_use('t1', 'Bash', command='echo ' + 'x' * 400)], 'usage': {'input_tokens': 1, 'output_tokens': 1}}),
        ('user', {'role': 'user', 'content': [_tool_result('t1', text, is_error=True)]}),
        ('assistant', {'role': 'assistant', 'model': 'claude-opus-4-7', 'content': [{'type': 'text', 'text': text}],
                       'usage': {'input_tokens': 1, 'output_tokens': 1}}),
    ]
    _write_jsonl(harness.home / '.claude' / 'projects' / PROJECT_DIR / 'long-session.jsonl',
                 [_record(kind, 'long-session', i, message) for i, (kind, message) in enumerate(turns)])
    return harness


# --- collecting ---------------------------------------------------------------------------------------------

def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _texts(out, err):
    """The answer's text: stdout and stderr, and each string of a JSON answer (so a quoted next step is whole)."""
    texts = [out, err]
    try:
        texts.extend(_strings(json.loads(out)))
    except ValueError:
        pass
    return texts


def _found_in(text):
    """Each declared-noun URI, ``reveal URI --flag ...`` and ``reveal NOUN ...`` command in *text*, as printed."""
    with_flags = list(URI_COMMAND.finditer(text))
    found = [_PROSE_END.split(match.group(0) if match.group(0).startswith('reveal') else f'reveal {match.group(0)}',
                              maxsplit=1)[0] for match in with_flags]
    found += [match.group(0) for match in URI.finditer(text) if match.span() not in {m.span(1) for m in with_flags}]
    for match in COMMAND.finditer(text):
        found.append(_PROSE_END.split(match.group(0), maxsplit=1)[0])
    return found


def _add(found, text, surface):
    for line in text.split('\n'):
        for command in _found_in(line):
            sources = found.setdefault(command.rstrip('.:;,)'), [])
            if (surface, line) not in sources:
                sources.append((surface, line))


def _collect(harness, surfaces):
    """{printed command: [(a surface that printed it, its line), ...]} for each argv in *surfaces*."""
    found, refused = {}, []
    for argv in surfaces:
        code, out, err, _ = harness.run_subcommand(argv[0], *argv[1:])
        if code == 2 and REFUSAL.search(out + err):
            refused.append(f"{' '.join(argv)}: {(err or out).strip()[:120]}")
            continue  # the refusal's text teaches the replacement, which is judged by its own test
        for text in _texts(out, err):
            _add(found, text, ' '.join(argv))
    assert not refused, 'a surface the cut refuses is no source of hints:\n' + '\n'.join(refused)
    return found


def _answer_requests():
    """[(noun, label, form, argv)] for each current form of each declared noun's default answer and each operation
    selection, as the conformance file builds them (``_answers`` and ``_requests``: ``reveal NOUN T --flags`` and
    ``NOUN://T --flags``). A noun with no current form (retired) has none; an answer only a retiring flag spells
    (calls ``root``, claude ``tail``) has none either."""
    found = []
    for noun in NOUNS:
        if not FORMS[noun]:
            continue
        target = _ANSWER_TARGETS.get(noun, TARGETS.get(noun, 'proj'))
        for label, parts in _answers(noun):
            parts = [part.replace('=serve', '=main') for part in parts]  # the recipe fixture's function is main
            for form, argv in _requests(noun, target=target, selection=parts).items():
                found.append((noun, label, form, argv))
    return found


def _typo_surfaces():
    """The teaching of a refused current request: an unknown flag, field and view value print the noun's supported
    controls and a "did you mean" hint (exit 2, by design: not a retirement refusal)."""
    surfaces = []
    for noun in SUBCOMMANDS:
        if not FORMS[noun]:
            continue
        head = (noun, *_cli_target(noun, _ANSWER_TARGETS.get(noun, TARGETS.get(noun, 'proj'))), *_DEFAULT_ARGS.get(noun, ()))
        names = {spec.name for spec in declared_adapter_class(noun).PARAM_SPECS}
        surfaces.append((*head, '--nosuchflag'))
        if 'where' in names:
            surfaces.append((*head, '--where', 'nosuchfield=1'))
        if 'view' in names:
            surfaces.append((*head, '--view', 'nosuchview'))
    return surfaces


def _answer_surfaces():
    surfaces = []
    for _noun, _label, _form, argv in _answer_requests():
        surfaces += [tuple(argv), (*argv, '--format', 'json')]
    return surfaces + _typo_surfaces() + list(_CUT_SURFACES) + list(_FILE_ROUTE)


def _help_surfaces():
    surfaces = [('--help',), ('help://flags',), ('--agent-help',), ('help://',), ('help://quick',), ('help://examples',)]
    surfaces += [(f'help://examples/{task}',) for task in sorted(_EXAMPLE_RECIPES)]
    for noun in NOUNS:
        if FORMS[noun]:  # a retired noun's page is refused at the cut
            surfaces += [(f'help://{noun}',), (f'help://{noun}', '--format', 'json'),
                         (f'help://schemas/{noun}', '--format', 'json')]
    return surfaces + [(noun, '--help') for noun in SUBCOMMANDS if FORMS[noun]]


# Where a control example's flags or fragment run: Codex's examples are a session's controls; Claude's carry their own
# resource (``/messages --detail raw``) or none (``--tools Bash``: each Claude resource is tried, see _candidates).
_EXAMPLE_TARGETS = {'codex': '019e5cc5', 'claude': '', 'help': 'search'}  # help's two controls are help://search's


def _example_request(noun, example):
    """The request a control's example stands for: a whole request as printed (a URI, a ``reveal`` command); flags
    (``--depth 2``) on the noun's subcommand; a Claude resource (``/messages --detail raw``) on the fixture's session.
    A bare query fragment (``depth=2``, the spelling D20 retires) is no current example: it fails here, so a control that
    teaches one is found."""
    if example.startswith('reveal '):
        return example
    if '://' in example.split()[0]:  # a URI, or a resource URI with its flags
        return f'reveal {example}' if ' ' in example.strip() else example
    target = _EXAMPLE_TARGETS.get(noun, 'src')
    if example.startswith('/'):
        resource, _, flags = example.partition(' ')
        session = f'session/infernal-earth-0118{resource}'
        return f'reveal {noun} {session} {flags}' if flags.startswith('-') else f'{noun}://{session}'
    if example.startswith('-'):
        return ' '.join(filter(None, ('reveal', noun, target, example)))
    raise AssertionError(f'{noun}: the control example {example!r} is a query fragment, which no surface teaches')


def _spec_examples():
    """Each declared control's ``examples`` (shown in help://schemas), as the request each stands for."""
    found = {}
    for noun in NOUNS:
        if not FORMS[noun]:
            continue  # a retired noun's controls go with it
        adapter = declared_adapter_class(noun) if noun in COMMANDS else get_adapter_class(noun)
        if noun not in COMMANDS and any(declared_adapter_class(name).PARAM_SPECS is adapter.PARAM_SPECS
                                        for name in SUBCOMMANDS):
            continue  # a retired twin with no subcommand (stats): its controls are its successor's, judged there
        for spec in adapter.PARAM_SPECS:
            if f'param:{noun}.{spec.name}' in RETIREMENTS:
                continue  # a legacy control: its example is its own row's, deleted with it
            for example in spec.examples:
                found.setdefault(_example_request(noun, example), []).append(
                    (f'help://schemas/{noun} {spec.name}', example))
    return found


def _mcp_descriptions():
    import reveal.mcp_server as mcp_server
    tools = asyncio.run(mcp_server.mcp.list_tools())
    found = {}
    for tool in tools:
        _add(found, tool.description or '', f'MCP {tool.name}')
    return found


# --- mapping onto the fixture -------------------------------------------------------------------------------

# Values that name something in the printed example's project (a function, a file) -> the fixture's own name.
# Every other value is kept as printed, so a value outside a control's choices still fails.
_NAMED_VALUES = {'callers': 'main', 'callees': 'main', 'root': 'main', 'target': 'main', 'from': 'main',
                 'element': 'main', 'importers': 'app.py', 'backlinks': 'README.md', 'tests': 'proj/tests',
                 'test-paths': 'proj/tests'}
# A placeholder value (``N``, ``<fn>``, ``EXPR``, an empty ``?match=``) by the control's declared type.
_PLACEHOLDER = re.compile(r'^(?:<[^>]*>|[A-Z][A-Z_-]*|\.\.\.|\u2026|)$')
_PLACEHOLDER_VALUES = {'where': 'name=main', 'since': '2026-01-01', 'until': '2030-01-01', 'against': 'HEAD',
                       'match': 'hello', 'search': 'hello', 'contains': 'hello', 'kind': 'function',
                       **{name: '2' for name in ('depth', 'limit', 'offset', 'top', 'min', 'lines', 'complexity')}}


def _spec(noun, key):
    adapter = declared_adapter_class(noun) if noun in COMMANDS else get_adapter_class(noun)
    key = key.replace('_', '-')
    return next((spec for spec in getattr(adapter, 'PARAM_SPECS', ())
                 if key in {s.replace('_', '-') for s in (spec.name, *spec.aliases)}
                 or key in {(f.lstrip('-')) for f in (spec.cli.flags if spec.cli else ())}), None)


def _value(noun, key, value):
    """A runnable value: a placeholder becomes one of the control's own values, a project name the fixture's."""
    spec = _spec(noun, key)
    name = spec.name if spec else key
    if name in _NAMED_VALUES and noun not in ('claude', 'codex') and not (spec and spec.choices):
        return _NAMED_VALUES[name]
    if not _PLACEHOLDER.match(value):
        return value
    if spec is not None and spec.choices:
        return str(spec.choices[0])
    if spec is not None and spec.type in ('integer', 'number'):
        return '2'
    if spec is not None and spec.type == 'boolean':
        return 'true'
    if name == 'where' and spec is not None and spec.fields:
        return f'{spec.fields[0]}~=main'
    return _PLACEHOLDER_VALUES.get(name, 'main')


def _target(noun, path):
    """The fixture resource a printed path stands for: the resource kind is kept (a session's sub-resource, a file
    versus a directory, an element), the names are the fixture's."""
    path = path.strip().rstrip('/')
    if noun == 'claude':
        parts = path.split('/')  # noqa: win-path (a claude:// URI path, never a filesystem path)
        if parts[0] == 'session' and len(parts) > 1:
            name = parts[1] if parts[1] in SESSION_NAMES else 'infernal-earth-0118'
            rest = ['1' if part.isdigit() else part for part in parts[2:]]
            return '/'.join(['session', name, *rest])
        return path or 'sessions'
    if noun == 'codex':
        return re.sub(r'^(?:<[^>]*>|SESSION-ID)', '019e5cc5', path)
    if noun == 'json':
        return 'proj/data.json'
    if noun == 'xlsx':  # the workbook with the examples' sheet names (sheets_workbook, BACK-2626)
        return 'proj/sheets.xlsx'
    if noun == 'env':  # the listing, or one variable: PATH, which every host sets (never HOME or USER, V042)
        return 'PATH' if path else ''
    if noun == 'help':  # the topic as printed; a placeholder (help://[topic], help://<adapter>) is the index
        for name, topic in (('LANG', 'python'), ('CODE', 'B001'), ('PATH', 'proj/app.py')):  # a page of its own each
            path = re.sub(rf'(?<=/){name}$', topic, path)
        return '' if re.search(r'[<\[A-Z]', path) else path
    if noun == 'reveal':  # a section as printed; a placeholder (reveal://FILE, reveal://[path]) is the overview
        return path if path.split('/')[0] in ('config', 'analyzers', 'rules', 'adapters') else ''  # noqa: win-path (a URI)
    if noun == 'sqlite':  # DB[/TABLE]: the harness database, and its one table where the example names a table
        table = re.split(r'\.(?:db|sqlite3?)/', path, maxsplit=1)
        return 'proj/app.db/users' if len(table) == 2 and table[1] else 'proj/app.db'
    name, colon, element = path.partition(':')
    if re.search(r'\.md$', name):
        resource = 'proj/README.md'
    elif re.search(r'\.\w{1,4}$', name) and not name.startswith('<'):
        resource = 'proj/app.py'
    else:
        resource = '.' if noun == 'git' else 'proj'
    return resource + (':main' if colon and element else '')


def _query(noun, query):
    """The printed query with placeholder keys (``<query>``, ``params``) dropped and values made runnable."""
    pairs = []
    for part in filter(None, query.split('&')):
        match = re.match(r'^(!?[\w.-]+)(!=|~=|>=|<=|=|>|<)?(.*)$', part)
        if not match or (match.group(1) in ('query', 'params') and not match.group(2)):
            continue  # a template's placeholder (``?<query>``, ``[?params]``)
        key, op, value = match.groups()
        pairs.append(key + (op + _value(noun, key, value) if op else ''))
    return '&'.join(pairs)


_DIFF_ELEMENT = re.compile(r'^(.*\.\w{1,4}|<[^>]*>|[A-Z][A-Z_-]*)/([\w.<>-]+)$')


def _diff_side(side):
    """A printed diff side as the fixture's: a file (proj/app.py, or git://proj/app.py@v1 for a git side) or a directory
    (proj); a placeholder (LEFT, <left-uri>, <file>) is a file. The kind is kept; the names are the fixture's."""
    git = side.startswith('git://')
    path = side.removeprefix('git://').partition('@')[0]
    name = path.split('/')[-1]  # noqa: win-path (a side as a doc prints it, never a filesystem path)
    directory = path.endswith(('/', '.')) or not re.search(r'\.\w{1,4}$|^<[^>]*>$|^[A-Z][A-Z_-]*$', name)
    if directory:
        return 'proj'
    return 'git://proj/app.py@v1' if git else 'proj/app.py'


def _diff_sides(left, right):
    """(left, right) on the fixture, the element after the right side kept as the fixture's function (BACK-2214)."""
    left, right = (side.replace('[', '').replace(']', '') for side in (left, right))
    element = _DIFF_ELEMENT.match(right.removeprefix('git://').partition('@')[0]) if not right.startswith('git://') \
        else None
    if element:
        right = element.group(1)
    return _diff_side(left), _diff_side(right) + ('/main' if element else '')


def _uri_argv(printed):
    scheme, _, rest = printed.partition('://')
    rest = re.sub(r'^\[[^\]]*\]', '', rest)  # an optional path (help://[topic]) left out: the request without it
    rest = rest.replace('[', '').replace(']', '').rstrip('\\')
    if rest.startswith((')', '*', '?*')) or '\\' in rest:  # a syntax pattern quoted in prose, not a request
        return None
    if scheme == 'diff':  # a pair of sides, each a path or a URI with its own '://', ':' and '@' (BACK-2214)
        from reveal.adapters.diff.parsing import parse_diff_uris
        pair, _, query = rest.partition('?')
        try:
            left, right = parse_diff_uris(pair)
        except ValueError:
            return None  # a pattern quoted in prose (diff://LEFT), not a request
        return ['diff://' + ':'.join(_diff_sides(left, right)) + (f'?{_query(scheme, query)}' if query else '')]
    path, _, query = rest.partition('?')
    path, _, ref = path.partition('@')
    if scheme in ('claude', 'codex') and re.search(r'[<{]', path):
        return None  # a resource template (``claude://<resource>``): the kinds are listed beside it
    target = _target(scheme, path)
    if scheme == 'git' and ref:
        target += '@v1'
    query = _query(scheme, query)
    return [f'{scheme}://{target}' + (f'?{query}' if query else '')]


def _cli_target(noun, target):
    """The subcommand's positional for a fixture target: '.' when none is printed, except on env and help, whose empty
    resource is the listing or the index (a '.' would name a variable that is not set, or a topic)."""
    return [target] if target else ([] if noun in ('env', 'help') else ['.'])


def _command_argv(printed):
    try:
        tokens = shlex.split(printed)[1:]
    except ValueError:
        return None
    noun, rest = tokens[0], tokens[1:]
    if not rest or rest[0].startswith('[') or rest[0] in ('is', 'was'):
        return None  # the noun named in a sentence or a usage line, not a request
    if noun == 'diff':  # reveal diff LEFT RIGHT: two positionals, the pair (BACK-2214)
        sides = [token for token in rest[:2] if not token.startswith('-')]
        if len(sides) < 2:
            return None  # a sentence or a usage line naming the noun, not a request
        rest = [*rest[2:]]
        return [noun, *_diff_sides(*sides), *_command_flags(noun, rest)]
    path = '' if rest[0].startswith('-') else rest.pop(0)
    path, _, ref = path.partition('@') if noun == 'git' else (path, '', '')
    return [noun, *(target + ('@v1' if ref else '') for target in _cli_target(noun, _target(noun, path))),
            *_command_flags(noun, rest)]


def _command_flags(noun, rest):
    """The printed flags after the positionals, with runnable values."""
    argv, flag = [], None
    for token in rest:
        if token.startswith('['):
            break
        if token.startswith('-'):
            flag, eq, value = token.lstrip('-').partition('=')
            argv.append(f'--{flag}={_value(noun, flag, value)}' if eq else token)
            flag = None if eq else flag
        else:
            argv.append(_value(noun, flag or '', token))
            # A flag that takes several words keeps reading values (``--tests tests integration_tests``; BACK-2726).
            spec = _spec(noun, flag) if flag else None
            flag = flag if spec is not None and getattr(spec.cli, 'nargs', None) == '+' else None
    return argv


def _argv(printed):
    """The printed command as runnable argv on the fixture, or None for a template that names no request."""
    for placeholder, path in PLACEHOLDERS:
        printed = printed.replace(placeholder, path)
    if '://' in printed.split()[0]:
        return _uri_argv(printed) if printed.partition('://')[2].strip() else None
    return _command_argv(printed)


def _json_argv(argv):
    """*argv* with ``--format json`` as its only format and no file output."""
    kept, skip = [], False
    for token in argv:
        if skip:
            skip = False
        elif token in ('--format', '--output'):
            skip = True
        elif not token.startswith(('--format=', '--output=')):
            kept.append(token)
    return [*kept, '--format', 'json']


# --- judging ------------------------------------------------------------------------------------------------

def _own_scheme_note(field, surface):
    """A retired scheme's own help and answers name it, and a legacy control's own schema example spells it: the
    note is that scheme's or that control's row."""
    kind, _, name = field.partition(':')
    if kind == 'param':
        noun, _, param = name.partition('.')
        return surface == f'help://schemas/{noun} {param}' or _read_only_under(noun, surface, param)
    return kind in ('scheme', 'subcommand') and name in _RETIRED_SCHEMES and re.search(
        rf'(?:help://(?:schemas/)?{name}\b|^{name}(?:://|\s))', surface)


def _read_only_under(noun, surface, operation):
    """Whether the control whose schema example *surface* is, is read only by the answer the legacy *operation*
    selects (calls ``kind`` by ``uncalled``, ``external`` by ``modules``; BACK-2656): its example can only run there, and
    that operation's own note is the honest answer."""
    prefix = f'help://schemas/{noun} '
    control = _spec(noun, surface[len(prefix):]) if surface.startswith(prefix) else None
    adapter = declared_adapter_class(noun) if noun in COMMANDS else get_adapter_class(noun)
    selected = getattr(adapter, 'result_type_for', None)
    return bool(control and control.answers and selected and set(control.answers) == {selected({operation: True})})


def _faults(code, out):
    """(kind, field, message) for each fault of an answer with exit *code* and stdout *out*: a refusal of a retired
    spelling (its row's text), an invalid request, a retirement note."""
    try:
        doc = json.loads(out)
    except ValueError:
        doc = {}
    meta = doc.get('meta') or {} if isinstance(doc, dict) else {}
    problems = []
    errors = [e for e in meta.get('errors') or [] if isinstance(e, dict)]
    if code == 2 and any(e.get('code') == 'invalid_request' for e in errors):
        message = str(doc.get('error'))
        problems.append(('refused' if REFUSAL.search(message) else 'invalid request', '', message))
    for warning in meta.get('warnings') or []:
        if isinstance(warning, dict) and warning.get('code') == 'retired_spelling':
            kind = 'request note' if is_request_note(warning) else 'note'
            problems.append((kind, warning.get('field', ''), str(warning.get('message'))))
    return problems


def _answer(harness, argv):
    """(exit code, faults) of the answer to *argv*."""
    code, out, _, _ = harness.run_subcommand(*_json_argv(argv))
    return code, _faults(code, out)


def _raw_problems(harness, argv):
    """(kind, field, message) for each fault of the answer to *argv*."""
    return _answer(harness, argv)[1]


# Every surface reveal prints teaches one spelling (BACK-2713): the first screens, every answer's hints, the help pages
# and each control's schema example. On them the URI request's own note is a fault as well, except on a retired noun's
# own pages (below).
_RETIRED_NOUNS = sorted(_RETIRED_SCHEMES | {name.partition(':')[2] for name in RETIREMENTS
                                             if name.startswith('subcommand:')})
# A retired noun's own help page (``help://hotspots``, ``help://schemas/trace``, ``testability --help``) is deleted
# with its noun at the cut, and until then it describes that noun's own requests, URI forms included: rewriting a page
# that goes away teaches nothing, and the noun's own scheme/subcommand note already tells its reader the replacement.
def _retired_page(nouns):
    """The pattern of the surfaces that are a retired noun's own pages: it matches nothing when there are no such nouns
    (an empty alternation would match every ``help://`` page and excuse them all once the rows are deleted)."""
    if not nouns:
        return re.compile(r'(?!)')
    names = '|'.join(map(re.escape, nouns))
    return re.compile(rf"^(?:help://(?:schemas/)?(?:{names})\b|(?:{names}) --help$)")


_RETIRED_PAGE = _retired_page(_RETIRED_NOUNS)


def _excused(problem, surface):
    kind, field, _ = problem
    if kind == 'request note':
        return bool(_RETIRED_PAGE.match(surface))
    return kind == 'note' and _own_scheme_note(field, surface)


def _problems(harness, argv, surface):
    """The faults of *argv*'s answer as printed by *surface*, one line each."""
    return [f'{kind}: {message}' for kind, field, message in _raw_problems(harness, argv)
            if not _excused((kind, field, message), surface)]


# A Claude query printed without its resource (``claude://?tools=Bash``) answers on one of these.
_CLAUDE_RESOURCES = ('session/infernal-earth-0118', 'sessions', 'search', 'history', 'settings', 'config',
                     'session/infernal-earth-0118/files')
# A control example of a noun that needs an operation runs beside one of its operations (calls ``detail`` reads
# callees only, ``limit`` the ranking).
# Every current calls mode: a control example runs on the first answer that reads it (BACK-2656 refuses it elsewhere).
_OPERATIONS = {'calls': ('callers=main', 'callees=main', 'sort=-callers')}


def _operation_flags(operation):
    """An ``_OPERATIONS`` fragment as the subcommand's flags: ``callers=main`` is ``--callers main``."""
    key, _, value = operation.partition('=')
    if not value:
        return [f'--{key}']
    return [f'--{key}={value}'] if value.startswith('-') else [f'--{key}', value]


def _command_candidates(printed, examples):
    """``_candidates`` for a printed ``reveal NOUN ...`` command."""
    if printed.startswith('reveal claude -'):  # flags without a resource: each Claude resource is tried
        return [a for a in (_argv(f'reveal claude {resource}{printed[13:]}') for resource in _CLAUDE_RESOURCES) if a]
    try:
        tokens = shlex.split(printed)
    except ValueError:  # an unbalanced quote: prose, not a request (_command_argv says the same)
        return []
    if len(tokens) > 1 and '://' in tokens[1]:  # a resource URI with its flags
        uri = _argv(tokens[1])
        return [[*uri, *_command_flags(tokens[1].partition('://')[0], tokens[2:])]] if uri else []
    argv = _argv(printed)
    if not argv:
        return []
    noun, flags = argv[0], [token.lstrip('-').partition('=')[0] for token in argv[2:] if token.startswith('--')]
    if examples and noun in _OPERATIONS and not any(
            getattr(_spec(noun, flag), 'role', None) == 'operation' for flag in flags):
        return [[*argv[:2], *_operation_flags(op), *argv[2:]] for op in _OPERATIONS[noun]]
    return [argv]


def _candidates(printed, examples=False):
    """The runnable argv for *printed*: one; one per Claude resource for a resource-less Claude query; one per
    operation for a calls or trace control example (*examples*) printed without its operation."""
    if printed.startswith('claude://?'):
        return [a for a in (_argv(f'claude://{resource}{printed[9:]}') for resource in _CLAUDE_RESOURCES) if a]
    if printed.startswith('reveal '):
        return _command_candidates(printed, examples)
    scheme, _, rest = printed.partition('://')
    path, _, query = rest.partition('?')
    keys = [re.split(r'[=<>~!]', part)[0] for part in query.split('&') if part]
    if examples and scheme in _OPERATIONS and keys and not any(
            getattr(_spec(scheme, key), 'role', None) == 'operation' for key in keys):
        return [a for a in (_argv(f'{scheme}://{path}?{op}&{query}') for op in _OPERATIONS[scheme]) if a]
    argv = _argv(printed)
    return [argv] if argv else []


def _judge(harness, found, examples=False):
    """The problems of every printed command in *found*, one line each, and how many ran AND answered (exit 0, 1 or 3):
    a command that exits 2 is a fault, never a pass, and never counts toward a test's floor. A resource-less query is
    judged on the first resource that takes it."""
    failures, ran, answered = [], {}, set()
    for printed, sources in sorted(found.items()):
        candidates = _candidates(printed, examples)
        for argv in candidates:  # each request runs once; every printed spelling of it is judged
            if tuple(argv) not in ran:
                code, ran[tuple(argv)] = _answer(harness, argv)
                if code in (0, 1, 3):
                    answered.add(tuple(argv))
        for surface, line in sources if candidates else ():
            failures.extend(_verdict(printed, surface, line, candidates, ran))
    return failures, len(answered)


def _verdict(printed, surface, line, candidates, ran):
    """The failure lines of one printed command on one surface."""
    judged = [(argv, [f'{p[0]}: {p[2]}' for p in ran[tuple(argv)] if not _excused(p, surface)])
              for argv in candidates]
    argv, problems = next(((a, p) for a, p in judged if not any(x.startswith(('invalid', 'refused')) for x in p)),
                          judged[0])
    return [f'{surface} prints {printed!r} (ran {" ".join(argv)}): {problem}' for problem in problems
            if not (problem.startswith('invalid request') and _REFUSED.search(line))]


# --- the tests ----------------------------------------------------------------------------------------------

def test_hints_and_lines_in_every_declared_answer_follow_the_rules(long_session):
    """Next steps, breadcrumbs and every other command a declared noun's answer prints (and the file route's)."""
    failures, ran = _judge(long_session, _collect(long_session, _answer_surfaces()))
    assert ran >= 18, f'the inventory went vacuous: {ran} commands answered'
    assert not failures, '\n'.join(failures)


def test_help_examples_follow_the_rules(harness):
    """Every command a help page prints: --agent-help, help://, help://<noun> and its schema, each --help."""
    failures, ran = _judge(harness, _collect(harness, _help_surfaces()))
    assert ran >= 200, f'the inventory went vacuous: {ran} commands answered'
    assert not failures, '\n'.join(failures)


def test_control_examples_follow_the_rules(harness):
    """Each declared control's examples (help://schemas shows them under query_params)."""
    failures, ran = _judge(harness, _spec_examples(), examples=True)
    assert ran >= 100, f'the inventory went vacuous: {ran} commands answered'
    assert not failures, '\n'.join(failures)


def test_every_current_noun_answers_its_default_request(long_session):
    """Positive control for the collection: each current form of each declared noun's default request answers (exit 0, 1
    or 3), so the surfaces above are answers, not refusals, and a noun cannot drop out of them unseen."""
    seen, failing = set(), []
    for noun, label, form, argv in _answer_requests():
        if label != 'default':
            continue
        code, _, err, _ = long_session.run_subcommand(argv[0], *argv[1:])
        seen.add(noun)
        if code not in (0, 1, 3):
            failing.append(f'{" ".join(argv)} exits {code}: {err.strip()[:100]}')
    assert seen == {noun for noun in NOUNS if FORMS[noun]}
    assert not failing, '\n'.join(failing)


def test_mcp_descriptions_follow_the_rules(harness):
    failures, ran = _judge(harness, _mcp_descriptions())
    assert ran >= 4, f'the inventory went vacuous: {ran} commands answered'
    assert not failures, '\n'.join(failures)


# A sentence that names an old spelling to say it is old (the retired-names ratchet's REPLACED_BY_CONTEXT, plus
# "legacy", the word the schemas use for a declared legacy entry; ``note:`` opens a retirement note, "Note:" a hint).
_RETIREMENT_CONTEXT = re.compile(r'retired|retiring|deprecated|\b(?:was|were) removed\b|replaced|replaces|renamed|legacy|no longer|\(was\b|\bwas:|'
                                 r'formerly|instead of|(?-i:\bnote:)', re.IGNORECASE)


def _retired_spellings(noun):
    """{pattern: spelling} for the noun's note-stage RETIREMENTS rows: each CLI flag, each bare query key in a hint
    ("add ?full"), the global ``--verbose`` (rule 4), and each switch's legacy flag (rule 15: a hint teaches
    ``--group off``, never ``--no-group``; the rows are generated from SWITCHES)."""
    spellings = {'--verbose', *(switch.legacy_flag for switch in SWITCHES.values())}
    for key, row in RETIREMENTS.items():
        if key.startswith(f'param:{noun}.') and row.stage in ('note', 'error'):
            spellings.update(re.findall(r'(?<![\w-])--[\w-]+', row.old))
            spellings.add('?' + key.partition('.')[2])
    return {(rf'(?<![\w-]){re.escape(s)}(?![\w-])' if s.startswith('--') else rf'[?&]{re.escape(s[1:])}(?![\w-])'): s
            for s in spellings}


def _owner(surface, line):
    """The declared noun a printed line speaks for: the noun of a ``reveal NOUN`` command it prints (testability's page
    teaches ``reveal patches ... --top``, Patches' own pressure cap, BACK-2673), else its surface's noun, else the noun
    the line names as a URI."""
    command = re.search(rf"reveal\s+({_SCHEMES})\b(?!://)", line)
    if command:
        return command.group(1)
    head = surface.split()[0]
    for noun in NOUNS:
        if head in (noun, f'help://{noun}', f'help://schemas/{noun}') or head.startswith(f'{noun}://'):
            return noun
    named = re.search(rf"\b({_SCHEMES})://", line)
    return named.group(1) if named else None


def _retired_flag_lines(harness, surfaces):
    failures = []
    for argv in surfaces:
        surface = ' '.join(argv)
        _, out, err, _ = harness.run_subcommand(argv[0], *argv[1:])
        for text in _texts(out, err):
            for line in text.split('\n'):
                noun = _owner(surface, line)
                if noun is None or _RETIREMENT_CONTEXT.search(line):
                    continue
                for pattern, spelling in sorted(_retired_spellings(noun).items()):
                    if re.search(pattern, line) and not URI.search(line):  # a URI is the judge's to run
                        failures.append(f'{surface} names {spelling} for {noun}: {line.strip()[:160]}')
    return sorted(set(failures))


def test_no_hint_or_help_page_names_a_retired_flag_of_its_noun(long_session):
    """A bare flag in a hint or a help line ("use --verbose for the full text") is not a command the judge can run:
    each declared noun's answers and help page, and the shared pages' lines that name a noun, must not name a retired
    CLI spelling of that noun outside a sentence that says it is retired. Declarations are not teaching: each
    subcommand's ``--help`` option list, ``help://flags`` and the schemas' ``cli_flags`` list every flag the parser
    still accepts. A noun's retired spellings are every row of RETIREMENTS (note or error stage): the set must not
    shrink to nothing when the rows move to the error stage."""
    pages = [argv for argv in _help_surfaces() if argv[-1] != '--help' and not argv[0].startswith('help://schemas/')
             and argv[-1] != 'json' and argv != ('help://flags',)]  # help://flags lists every flag the parser accepts
    failures = _retired_flag_lines(long_session, _answer_surfaces() + pages + [
        ('proj/README.md', '--frontmatter')])  # its note teaches reveal markdown
    assert not failures, '\n'.join(failures)


def _flag_values(retiring=False):
    """Each global flag that injects a query fragment, with a value it takes (FLAG_SPECS is the producer). A flag with
    a RETIREMENTS row (``--verbose``, ``--hotspots``, ``--no-gitignore``) is a retired spelling noted as typed: it is
    left out unless *retiring* asks for them."""
    from reveal.cli.routing.flag_specs import FLAG_SPECS
    samples = {'since': '2020-01-01', 'until': '2030-01-01', 'sort': 'name', 'limit': '2'}
    for spec in FLAG_SPECS:
        retired = f'flag:{spec.option}' in RETIREMENTS or spec.option in ('--verbose', '--hotspots')
        if retired != retiring or (retiring and spec.option in ('--verbose', '--hotspots')):
            continue
        value = samples.get(spec.dest)
        yield (spec.option, value) if value else (spec.option,)


def _retiring_for(noun, flag):
    """Whether *noun* retires the global flag as its own word (pack's ``--since``, row ``param:pack.since``)."""
    return any(key.startswith(f'param:{noun}.') and key.endswith(f'.{flag[0][2:].replace("-", "_")}')
               for key in RETIREMENTS)


def _legacy_key(declarations, key, scheme):
    """The retired row *key* spells on a noun with *declarations*, or None: a declared legacy entry, a standalone
    legacy control with its RETIREMENTS row, or the generated bare shared-name family."""
    from reveal.cli.invocation import generated_retirements
    # A value-keyed entry (git view=log) retires a value, not its key: binding view itself is canonical.
    if any(entry.name == key and entry.value is None for spec in declarations for entry in getattr(spec, 'legacy', ())):
        return f'param:{scheme}.{key}'
    row = f'param:{scheme}.{key}'
    return row if row in RETIREMENTS or row in generated_retirements() else None


@pytest.fixture
def bindings(monkeypatch):
    """Every request binding the next runs make, as (scheme, keys spelled): the one binder every declared noun and
    every composed child goes through (``query_binding.prepare_declared_params``)."""
    from reveal.utils import query_binding
    owners = {}
    for scheme in list_supported_schemes():
        specs = getattr(get_adapter_class(scheme), 'PARAM_SPECS', None)
        if isinstance(specs, tuple):
            owners.setdefault(id(specs), scheme)
    recorded = []
    real = query_binding.prepare_declared_params

    def recording(declarations, source, transport, **kwargs):
        declarations = tuple(declarations)
        if isinstance(source, str):
            keys = [re.split(r'!=|~=|>=|<=|=|>|<', part)[0] for part in source.split('&') if part]
        else:  # a typed source: each key as the flag that carried it spelled it (Calls keeps --limit in dest top)
            spelled = kwargs.get('spelled') or {}
            keys = [spelled[key][2:].replace('-', '_') if str(spelled.get(key, '')).startswith('--') else key
                    for key in source]
        recorded.append((declarations, owners.get(id(declarations)), keys))
        return real(declarations, source, transport, **kwargs)

    monkeypatch.setattr(query_binding, 'prepare_declared_params', recording)
    return recorded


def _fresh_run(harness, *argv):
    """``reveal *argv`` through main, uncached: the binder runs again even when an earlier test ran this argv."""
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    from reveal.main import main
    with harness._hermetic(), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        try:
            main(['reveal', *argv])
        except SystemExit:
            pass


# Built legacy spellings kept until a ruling or the cut, (noun typed, noun bound, legacy key) -> reason.
# CUT_READINESS: empty at the cut.
_RETIRED_COMPOSITIONS = {
    # pack's --since is its own retired word for --against (BACK-2871): the spelling bound is the one the user typed.
    ('pack', 'pack', 'since'): '--since is typed by the caller; pack answers it with its note until the cut',
}


def _built_legacy(bindings, harness, requests):
    """Each legacy spelling bound while *requests* (canonical as typed) ran: reveal built it."""
    failures, seen = [], len(bindings)
    for argv in requests:
        start = len(bindings)
        _fresh_run(harness, *argv)
        parent = argv[0].partition('://')[0]
        for declarations, scheme, keys in bindings[start:]:
            for key in keys:
                row = _legacy_key(declarations, key, scheme or '?')
                if row and (parent, scheme, key) not in _RETIRED_COMPOSITIONS:
                    failures.append(f'reveal {" ".join(argv)} binds {key!r} ({row}) on {scheme or "a sub-declaration"}')
    assert len(bindings) > seen, 'nothing bound: the binder moved'
    return sorted(set(failures))


def test_the_binding_recorder_sees_a_canonical_spelling_and_the_judge_of_keys_bites(bindings, harness):
    """The recorder sees the keys a current request binds (so a zero above means no legacy key, not no binding), and
    ``_legacy_key`` calls a declared legacy entry, a row and a bare shared name legacy and a canonical key not."""
    from types import SimpleNamespace
    start = len(bindings)
    assert _built_legacy(bindings, harness, [('ast', 'proj', '--kind', 'function', '--format', 'json')]) == []
    assert 'kind' in [key for _, scheme, keys in bindings[start:] for key in keys if scheme == 'ast']
    declared = (SimpleNamespace(legacy=(SimpleNamespace(name='old', value=None), SimpleNamespace(name='mode', value='x'))),)
    assert _legacy_key(declared, 'old', 'zz') == 'param:zz.old'
    assert _legacy_key(declared, 'mode', 'zz') is None  # a value-keyed entry retires a value, not its key
    assert _legacy_key(declared, 'new', 'zz') is None


def _injection_requests(retiring):
    """Each current form of each declared noun's default request, with each global flag that injects a fragment.
    *retiring*: the retiring global flags on every noun, and the current ones on the noun that retires that word."""
    requests = []
    for noun in NOUNS:
        if not FORMS[noun]:
            continue
        target = _ANSWER_TARGETS.get(noun, TARGETS.get(noun, 'proj'))
        for form in FORMS[noun]:
            head = [noun, *_cli_target(noun, target), *_DEFAULT_ARGS.get(noun, ())] if form == 'subcommand' \
                else [f'{noun}://{target}']
            flags = [*(_flag_values(True) if retiring else ()),
                     *(flag for flag in _flag_values() if _retiring_for(noun, flag) == retiring)]
            requests += [(*head, *flag, '--format', 'json') for flag in flags]
    return requests


def test_injected_flag_fragments_are_canonical(bindings, harness):
    """A global flag reaching a declared noun's request is injected as the control's canonical spelling: the request
    answers, or is refused for the flag the user typed, and never binds a legacy spelling reveal built."""
    requests = _injection_requests(retiring=False)
    assert len(requests) >= 5 * len([noun for noun in NOUNS if FORMS[noun]])
    failures = _built_legacy(bindings, harness, requests)
    assert not failures, '\n'.join(failures)


def test_composed_queries_are_canonical(bindings, harness):
    """The queries and typed parameters a noun builds for the nouns it runs in-process (its compositions) spell each
    control canonically: no note is printed for them today, and each legacy spelling is deleted at the cut, so a
    composed one would break the parent then."""
    failures = _built_legacy(bindings, harness, _answer_surfaces())
    assert not failures, '\n'.join(failures)


def test_the_collector_reads_hints_and_maps_placeholders():
    """The collector's controls: a quoted URI, a command cut at its prose, a template mapped onto the fixture."""
    text = ("Next: reveal 'ast://src/?kind=function&sort=-complexity'\n"
            "  reveal calls <path> --callers NAME - CLI subcommand form\n"
            "reveal hotspots is deprecated; use reveal metrics <path> --view hotspots (files)\n")
    found = _found_in(text)
    assert 'ast://src/?kind=function&sort=-complexity' in found
    assert 'reveal calls <path> --callers NAME' in found
    assert _argv('reveal calls <path> --callers NAME') == ['calls', 'proj', '--callers', 'main']
    assert _argv('reveal hotspots is deprecated') is None
    # prose after a git hint ("... --detail full for line-by-line view") is not part of the command
    assert 'reveal git://f.py --view blame --detail full' in _found_in(
        'Next: reveal git://f.py --view blame --detail full for line-by-line view')
    assert _argv('ast://src/?depth>N') == ['ast://proj?depth>2']
    assert _argv('claude://session/NAME/messages?limit=3') == ['claude://session/infernal-earth-0118/messages?limit=3']
    # a control example in flags runs on the subcommand; a query fragment, the spelling D20 retires, is no example
    assert _example_request('metrics', '--view hotspots --limit 25') == 'reveal metrics src --view hotspots --limit 25'
    with pytest.raises(AssertionError, match='query fragment'):
        _example_request('metrics', 'view=hotspots&limit=25')
    assert _example_request('claude', '/messages --detail raw') == \
        'reveal claude session/infernal-earth-0118/messages --detail raw'
    assert _example_request('imports', 'reveal imports src --unused') == 'reveal imports src --unused'
    assert _candidates('reveal codex://sessions/ --matches 2', examples=True) == [['codex://sessions', '--matches', '2']]
    assert _candidates('reveal calls src --depth 2', examples=True)[:2] == [
        ['calls', 'proj', '--callers', 'main', '--depth', '2'], ['calls', 'proj', '--callees', 'main', '--depth', '2']]
    assert _candidates('reveal calls src --callees x --depth 2', examples=True) == [
        ['calls', 'proj', '--callees', 'main', '--depth', '2']]
    assert [argv[1] for argv in _candidates('reveal claude --tools Bash')] == [
        'session/infernal-earth-0118', 'sessions', 'search', 'history', 'settings', 'config', 'session/infernal-earth-0118/files']


def _doc(*, errors=(), warnings=()):
    return json.dumps({'meta': {'errors': list(errors), 'warnings': list(warnings)}, 'error': (errors or [{}])[0].get('message')})


_REQUEST_NOTE = {'code': 'retired_spelling', 'field': 'scheme:ast',
                 'message': 'an ast:// request is deprecated and works until 1.0; use reveal ast proj --kind function.'}
_NOTE = {'code': 'retired_spelling', 'field': 'param:ast.type', 'message': 'ast ?type= is deprecated; use --kind.'}


def test_the_classifier_bites():
    """Positive controls on the answer's faults, from hand-made answers (so they hold at both stages): a retirement
    refusal, an invalid request, a request note and a note are faults; a clean answer is none."""
    invalid = {'code': 'invalid_request', 'message': "unsupported control '--bogus'; supported controls: --view"}
    refusal = {'code': 'invalid_request', 'message': 'ast:// is deprecated; use reveal ast <path>.'}
    assert [kind for kind, _, _ in _faults(2, _doc(errors=[invalid]))] == ['invalid request']
    assert [kind for kind, _, _ in _faults(2, _doc(errors=[refusal]))] == ['refused']
    assert [kind for kind, _, _ in _faults(0, _doc(warnings=[_REQUEST_NOTE]))] == ['request note']
    assert [kind for kind, _, _ in _faults(0, _doc(warnings=[_NOTE]))] == ['note']
    assert _faults(0, _doc()) == [] and _faults(0, 'not json') == []
    # a refusal is never excused, whatever page prints it; a request note is excused only on a retired noun's page
    assert not _excused(('refused', '', ''), 'help://trace')
    assert _excused(('request note', '', ''), 'help://trace') == bool(_RETIRED_PAGE.match('help://trace'))


def test_the_judge_bites_on_a_current_invalid_request(harness):
    """A real exit 2 on a current spelling is a fault, a clean answer is not, on every surface (BACK-2713)."""
    assert any(p.startswith('invalid request') for p in _problems(harness, ['metrics', 'proj', '--bogus', '1'], 'test'))
    for surface in ('test', '--agent-help', 'help://quick', 'MCP reveal_run', 'help://schemas/ast --format json',
                    'help://examples/quality', 'help://schemas/metrics view', 'calls --help'):
        assert _problems(harness, ['ast', 'proj', '--kind', 'function'], surface) == []
    assert _problems(harness, ['imports', 'proj'], 'help://schemas/imports --format json') == []


def test_the_retired_page_pattern_matches_nothing_without_nouns():
    """An empty noun list (the rows deleted) must excuse no page: an empty alternation would match every ``help://``."""
    assert _retired_page(()).match('help://quick') is None and _retired_page(()).match('calls --help') is None
    pattern = _retired_page(['zzz'])
    assert pattern.match('help://zzz') and pattern.match('zzz --help') and pattern.match('help://schemas/zzz')
    assert not pattern.match('help://quick') and not pattern.match('ast --help')
    rows = [key for key in RETIREMENTS if key.startswith(('scheme:', 'subcommand:'))]
    assert _RETIRED_NOUNS or not rows, 'rows exist but no retired noun was read from them'


# --- what a refusal teaches --------------------------------------------------------------------------------------

def _refusal_rows():
    """{row key: Retirement} of each removed or retired noun's own row: a ``scheme:`` or ``subcommand:`` row."""
    return {key: row for key, row in RETIREMENTS.items() if key.startswith(('scheme:', 'subcommand:'))}


def _refusal_requests(key):
    """The requests whose refusal carries the row's text: its help topic, and the noun itself."""
    kind, _, word = key.partition(':')
    requests = [[f'help://{word}']]
    requests.append([f'{word}://proj'] if kind == 'scheme' else [word, 'proj'])
    return requests


@pytest.mark.expects_refusal
def test_a_refusal_teaches_a_command_that_answers(harness, at_the_cut):
    """A retired noun's refusal is teaching text (the cut: every ``scheme:`` and ``subcommand:`` row at the error stage,
    and the request note too): each such noun's help topic and request exits 2 with the row's text, and each ``reveal ...``
    command that text names runs on the fixture and answers with no note and no refusal. The conformance file's
    ``test_at_the_cut_a_retiring_request_teaches_the_flag_request`` keeps the other half: the flag-only replacements of
    the param and flag rows, per (noun, answer, control). A replacement that names no reveal command (``python -m site``)
    has nothing to run."""
    taught, failures = {}, []
    for key, row in sorted(_refusal_rows().items()):
        for argv in _refusal_requests(key):
            # help://NOUN answers with the noun's scheme row first, then its subcommand row (refused_noun_row)
            wanted = RETIREMENTS[refused_noun_row(key.partition(':')[2])] if argv[0].startswith('help://') else row
            code, out, err, _ = harness.run_subcommand(*argv)
            if code != 2 or not said_row(wanted, err + out):  # naming the target, not <path> (BACK-2971)
                failures.append(f'{key}: {" ".join(argv)} exits {code} (wants exit 2 with the row text {wanted.text[:60]!r})')
        for command in _found_in(row.text):
            taught.setdefault(command.rstrip('.:;,)'), []).append((f'refusal of {key}', row.text))
    problems, answered = _judge(harness, taught)
    failures += problems
    assert answered >= 8, f'the refusals taught {answered} commands that answer: the inventory went vacuous'
    assert not failures, '\n'.join(failures)


# --- commands about no declared noun: a path read, check and health, an operations URI, a bare NOUN:// (BACK-3194) --------

# What the patterns above leave: ``reveal FILE --flags``, ``reveal check ...``, ``reveal ssl://...``, and ``reveal ast://``
# with nothing after it. Each runs as printed, its placeholders and paths mapped onto the fixture, and is at fault when it
# exits 2 with no answer. The word after ``reveal`` tells a command from a sentence that says "reveal finds ...".
_PATH_WORD = rf"""(?:'?(?:{'|'.join(list_supported_schemes())})://|<[\w-]+>|(?:PATH|FILE|DIR|TARGET)\b|@\w|[\w./<>-]*[\w>]/|[\w./<>*-]*\.[a-z]\w*\b|\.(?=[\s)]|$))"""
OTHER_COMMAND = re.compile(rf"(?<![\w/.-])reveal\s+(?=-{{1,2}}[a-z]|{_PATH_WORD}|(?:check|health)\s+(?:-|proj\b|{_PATH_WORD}))[^\n`|#\\]*")
_BARE_NOUN = re.compile(rf"reveal\s+'?(?:{_SCHEMES})://'?(?=$|\s(?!\s*--))")
_KINDS = {'.md': 'proj/README.md', '.json': 'proj/data.json', '.xlsx': 'proj/sheets.xlsx', '.conf': 'proj/site.conf',
          '.jsonl': 'proj/log.jsonl', '.html': 'proj/page.html', '.txt': 'proj/hosts.txt', '.ipynb': 'proj/nb.ipynb'}
# What a printed value that names something of the example's own project stands for, by the option it goes with.
_PATH_VALUES = {'--name': 'main', '--grep': 'main', '--section': 'Proj', '--changed': 'v1..HEAD', '--domain': 'example.com',
                '--language': 'python', '--varflow': 'helper', '--validate-schema': 'session', '--select': 'B', '--ignore': 'B',
                '--severity': 'low'}
_PLACEHOLDERS = {'--view': 'boundary', '--format': 'json', '--ext': 'py', '--type': 'function', '--sort': 'name'}  # else a number
# Where a printed command stops being one: a pipe or a second command, "PATH: what it does", "a.xlsx is the ...".
_COMMAND_END = re.compile(r'\s(?:&&|\||>)\s|;|:\s|\s(?:is|to|does)\s|\son\sthat\s')
_TEMPLATE = re.compile(r'\[|\{|\$|\.\.\.(?!HEAD)|\*\*|\bFLAGS?\b')  # it stands for several commands


def _value_flags():
    """The spellings of the path options, check's and health's that take a value."""
    from reveal.cli.parser import create_argument_parser
    parsers = [create_argument_parser('0', full_help=True), *(COMMANDS[name].load()[0] for name in ('check', 'health'))]
    return {flag for parser in parsers for action in parser._actions if action.nargs != 0 for flag in action.option_strings}


def _fixture_path(word):
    """(a printed path as the fixture's file of its kind or its directory, whether it was mapped). A hint of an answer about
    the fixture names a path that is there, and is run as printed."""
    if word not in ('.', './') and Path(re.sub(r':\d+(?:-\d+)?$', '', word)).exists():
        return word, False
    if word.startswith('@'):
        return '@proj/hosts.txt', True
    if word == 'TARGET':  # health's word for what it checks
        return 'sqlite://proj/app.db', True
    kind = re.search(r'\.[a-z]\w*(?=>?$)', word)
    if kind:
        return _KINDS.get(kind.group(0), 'proj/app.py'), True
    return ('proj/app.py' if re.search(r'(?:<[\w-]*(?:file|path)[\w-]*>|PATH|FILE)$', word) else 'proj'), True


def _fixture_element(word, path, mapped):
    """The element a printed one stands for in *path*, or None when it is a placeholder for one the fixture does not hold."""
    if not mapped and not _PLACEHOLDER.match(word) or path.endswith('.jsonl') and word.isdigit():
        return word
    if path.endswith(('.md', '.jsonl')):
        return 'Proj' if path.endswith('.md') else '1'
    if path != 'proj/app.py':
        return None
    return ':4' if word.startswith((':', '@')) else 'main'


def _other_argv(printed, root, value_flags):
    """A printed command of this kind as argv on the fixture at *root* (the working directory), or None for a template."""
    text = re.sub(r'(?<=\s)\.(?=\s|$)', './', printed)  # the path, not a sentence's full stop
    text = _PROSE_END.split(_COMMAND_END.split(text, maxsplit=1)[0], maxsplit=1)[0].rstrip(':,)')
    text = re.sub(r'(?<=\S)\.+$', '', text)  # the sentence's full stop, not the path '.'
    try:
        words = shlex.split(text)[1:]
    except ValueError:
        return None  # a quote that the sentence around it closes
    if _TEMPLATE.search(text) or not words:
        return None
    argv = [words.pop(0)] if words[0] in ('check', 'health') else []
    option, path, mapped = None, None, True
    for word in words:
        if option in value_flags:
            word, option = _PATH_VALUES.get(option, _PLACEHOLDERS.get(option, '2') if _PLACEHOLDER.match(word) else word), None
        elif word.startswith('-'):
            option, eq, value = word.partition('=')
            word, option = (f'{option}={_PATH_VALUES.get(option, value)}', None) if eq else (word, option)
        elif '://' in word:
            path = word = re.sub(r'/etc/nginx(?:/conf\.d)?', (root / 'proj').as_posix(), word)
        elif path is None:
            word, mapped = _fixture_path(word)
            path = word
        else:
            word = _fixture_element(word, path, mapped)
            if word is None:
                return None
        argv.append(word)
    return argv


def _others_in(text):
    """Each command of this kind in *text*, as printed; one that names a declared noun is the patterns' above."""
    found = []
    for line in text.split('\n'):
        spans = [match.span() for match in COMMAND.finditer(line)]
        for match in OTHER_COMMAND.finditer(line):
            inside = any(start < match.start() < end for start, end in spans)  # reveal imports reveal --unused
            declared = re.match(rf"reveal\s+'?(?:{_SCHEMES})://", match.group(0))
            if not inside and (not declared or _BARE_NOUN.match(match.group(0))):
                found.append(match.group(0).strip())
    return found


def _printed(out, err):
    """The answer's text, and only the strings of a JSON answer, whose raw text escapes the quotes of a command."""
    texts = _texts(out, err)
    return texts if len(texts) == 2 else texts[1:]


def _taught(value):
    """The strings of a help page's data, without what it shows as the wrong way (``anti_patterns``' ``bad``)."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ('uri', 'see_also'):  # a request, with or without its ``reveal``
                yield from (re.sub(r'^(?=[a-z]+://)', 'reveal ', text) for text in _strings(item))
            elif key != 'bad':
                yield from _taught(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _taught(item)
    elif isinstance(value, str):
        yield value


def _adapter_help():
    """[(surface, text)] of each registered scheme's own help: ``get_help()``, which reads ``help_data`` and holds
    ``see_also``. ``help://NOUN`` may open the guide of that name instead, so the page does not prove it."""
    return [(f'get_help() of {scheme}', text) for scheme in list_supported_schemes() if f'scheme:{scheme}' not in RETIREMENTS
            for text in _taught(get_adapter_class(scheme).get_help() or {})]


def _reader_texts():
    """[(surface, text)] of what the reader tables tell a caller to run instead, for each option and each kind of target."""
    from reveal.cli.routing import command_reads, path_reads
    targets = [(path_reads.PathTarget(view='file', suffix='.py'), 'proj/app.py'), (path_reads.PathTarget(view='tree', is_dir=True), 'proj'),
               (path_reads.PathTarget(view='grep'), 'proj/app.py')]
    tables = {'a path read': path_reads.PATH_READERS, **command_reads.COMMAND_READERS}
    return [(f'the refusal of {dest} by {name}', reader.instead(target, word))
            for name, table in tables.items() for dest, reader in table.items() for target, word in targets]


def _path_surfaces():
    """Requests about each kind of file and a directory whose answers print next steps, a miss and a wrong option included."""
    files = ['proj/app.py', 'proj/claims.py', *_KINDS.values()]
    views = [(), ('--outline',), ('--meta',), ('--grep', 'e'), ('no_such_element',), ('--typed',), ('--frontmatter',), ('--links',), ('--check',)]
    return [(path, *view) for path in files for view in views] + [('proj', *view) for view in views] + [
        ('proj', '--files'), ('proj', '--ext', 'zzz'), ('proj', '--depth', '1'), ('proj/app.py', 'main'), ('proj/app.py:4',),
        ('proj/app.py', 'main', '--view', 'effects'), ('proj/app.py', '--name', 'main'), ('proj', '--type', 'function'),
        ('proj/no_such_file.py',), ('nosuch://x',), ('check', 'proj'), ('check', 'proj/app.py'), ('check', 'proj/claims.py'),
        ('check', 'proj/app.py', '--exclude', 'x'), ('check',), ('health',), ('health', 'proj'), ('health', 'proj/site.conf')]


@pytest.fixture
def path_harness(harness, monkeypatch):
    """The recipe fixture with a file of each kind a printed path stands for. No host answers, so an operations command is
    judged by what refuses it before it connects; and a hint shown once ever is shown each time."""
    proj = harness.root / 'proj'
    for name, text in {'site.conf': 'server {\n  listen 443 ssl;\n  server_name example.com;\n}\n', 'hosts.txt': 'ssl://example.com\n',
                       'log.jsonl': '{"type": "user", "n": 1}\n' * 160, 'page.html': '<html><head><title>t</title></head><body>'
                       '<nav><a href="/a">a</a></nav><main>x</main></body></html>\n',
                       'nb.ipynb': '{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}\n'}.items():
        (proj / name).write_text(text, encoding='utf-8')

    def refused(*args, **kwargs):
        raise ConnectionRefusedError('no network in this test')
    for name in ('getaddrinfo', 'create_connection', 'gethostbyname'):
        monkeypatch.setattr(socket, name, refused)
    for name in ('connect', 'sendto'):
        monkeypatch.setattr(socket.socket, name, refused)
    from reveal.utils import breadcrumbs
    monkeypatch.setattr(breadcrumbs, '_show_hint_once', lambda hint, lines: [breadcrumbs._emit(line) for line in lines] or True)
    monkeypatch.setattr(breadcrumbs, '_show_breadcrumb_hint_once', lambda: None)
    monkeypatch.chdir(harness.root)
    return harness


def _refused_others(harness, monkeypatch, printed):
    """(the problems of the commands in *printed*, [(surface, text)], how many ran): one exits 2 and prints no answer."""
    sources = {}
    for surface, text in printed:
        for command in _others_in(text):
            sources.setdefault(command, []).append(surface)
    problems, ran, value_flags = [], 0, _value_flags()
    for command, surfaces in sorted(sources.items()):
        argv = _other_argv(command, harness.root, value_flags)
        if argv is None:
            continue
        monkeypatch.setattr('sys.stdin', io.StringIO('ssl://example.com\n' if argv[0] == 'health' else 'proj/app.py\n'))
        code, out, err, _ = harness.run_subcommand(*argv, cache='--stdin' not in argv)
        ran += 1
        if any('://' in word and ' -' in word for word in argv):
            problems.append(f'{surfaces[0]} prints {command!r}: it quotes the flags into the URI')
        elif code == 2 and (not out.strip() or '"code": "invalid_request"' in out):  # a verdict exits 2 with its answer
            problems.append(f'{surfaces[0]} prints {command!r} (ran {" ".join(argv)}): {err.strip().splitlines()[-1][:200]}')
    return problems, ran


@pytest.mark.expects_refusal
def test_commands_about_no_noun_run_as_a_help_page_prints_them(path_harness, monkeypatch):
    """Every scheme's own help data and every help page: ``reveal FILE --check`` and ``reveal ast://`` were still taught."""
    pages = [(' '.join(argv), text) for argv in _help_surfaces() for text in _printed(*path_harness.run_subcommand(*argv)[1:3])]
    problems, ran = _refused_others(path_harness, monkeypatch, _adapter_help() + pages)
    assert ran >= 100, f'the inventory went vacuous: {ran} commands ran'
    assert not problems, '\n'.join(problems)


@pytest.mark.expects_refusal
def test_commands_about_no_noun_run_as_an_answer_prints_them(path_harness, monkeypatch):
    """Next steps, notes and refusals of path reads, check and health, of each noun's answers, and of the reader tables."""
    answers = [(' '.join(argv), text) for argv in [*_path_surfaces(), *_answer_surfaces()]
               for text in _printed(*path_harness.run_subcommand(*argv, *(('--breadcrumbs', 'on') if '--breadcrumbs' not in argv else ()))[1:3])]
    problems, ran = _refused_others(path_harness, monkeypatch, answers + _reader_texts())
    assert ran >= 30, f'the inventory went vacuous: {ran} commands ran'
    assert not problems, '\n'.join(problems)



# --- what each RETIREMENTS row says to use instead ---------------------------------------------------------------------

# The rows that name no reveal command and open with no flag: what each says is a sentence, not a request.
_PROSE_ROWS = {
    'mcp:reveal_trace': 'an MCP call (tests/test_mcp_docstring_examples.py runs those the tools show)',
    'flag:check.--config': 'a command after an environment variable', 'subcommand:scaffold': 'reveal dev writes files',
    'param:claude.filter': "a resource and its flag, without their 'reveal claude'", 'scheme:python': 'python commands',
}
_ROW_FLAGS = re.compile(r"^(?:a descending )?(--[a-z].*?)(?=[,;(:]|\s(?:for|on|with|in|or|selects)\s|$)")
_ROW_NUMBERS = ((r'\bEND-START\+1\b', '2'), (r'\b(?:START-1|TOTAL-N)\b', '1'), (r'\bOP N\b', '> 2'), (r'(?<=[=<>])N\b', '2'),
                (r'\b(?:FUNC|NAME)\b', 'main'), (r'\bREF\b', 'v1'), (r'\bRANGE\b', 'A1:B2'), (r'(?<= )N\b', '2'), (r'\bjson=PATH\b', 'json=row.json'), (r' > PATH\b', ''))


def _row_flags(key, row):
    """The flags a row's replacement opens with, their placeholders made values, as argv; [] when it opens with none."""
    opening = _ROW_FLAGS.match(row.replacement)
    if not opening:
        return []
    text = opening.group(1)
    for pattern, value in _ROW_NUMBERS:
        text = re.sub(pattern, value, text)
    words, noun = shlex.split(text), _row_noun(key)
    if text == '--sort':  # "a descending --sort with --limit N": by a field of the noun's own examples
        fields = re.findall(r'--sort[= ]-?([\w-]+)', ' '.join(_spec(noun, 'sort').examples)) if _spec(noun, 'sort') else []
        words = [f'--sort=-{(fields or ["name"])[0]}', '--limit', '2']
    if noun in NOUNS and noun != 'reveal':
        words = _command_flags(noun, words)
    return [_PLACEHOLDER.sub('main', word) for word in words]


def _row_noun(key):
    noun, dot, _ = key.partition(':')[2].partition('.')
    return noun if dot and key.startswith(('flag:', 'param:', 'value:')) else ''


# Answers of a noun that its default and its selections do not reach: a resource of its own, or a list to act on.
_MORE_ANSWERS = {
    'claude': [f'claude://{resource}' for resource in (*_CLAUDE_RESOURCES, 'session/infernal-earth-0118/messages', 'session/infernal-earth-0118/workflow')],
    'codex': ['codex://019e5cc5', 'codex://019e5cc5/exchanges', 'codex sessions/ --match a'], 'reveal': ['reveal://'],
    'help': ['help://search', 'help://search --match grep'], 'git': ['git://proj/app.py@v1 --detail raw'],
    'xlsx': ['xlsx proj/sheets.xlsx --sheet Sales'],
}


def _row_requests(key):
    """The requests whose flag a row replaces: its noun's own answers, or a path read's and check's."""
    noun = _row_noun(key)
    if not noun:
        return [['proj/app.py'], ['proj/app.py', 'main'], ['proj'], ['check', 'proj'], ['calls', 'proj', '--callees', 'main']]
    return [argv for name, _, _, argv in _answer_requests() if name == noun] + [shlex.split(more) for more in _MORE_ANSWERS.get(noun, ())]


def test_what_a_retired_spelling_is_replaced_by_answers(path_harness, monkeypatch):
    """Every row of the table: each command its replacement names runs, and the flags it opens with are taken by an
    answer that had the old spelling. ``--output typed=PATH`` named ``--typed --output json=PATH``, which exits 2."""
    commands, problems, unread = {}, [], set()
    for key, row in RETIREMENTS.items():
        text = row.replacement
        named, others = _found_in(text), _others_in(text)
        for command in named:
            commands.setdefault(command.rstrip('.:;,)'), []).append((f'row {key}', text))
        flags = _row_flags(key, row)
        if not (named or others or flags):
            unread.add(key)
        if flags and not any(path_harness.run_subcommand(*argv, *flags)[0] in (0, 1, 3) for argv in _row_requests(key)):
            problems.append(f'row {key} says to use {text!r}: every answer refuses {" ".join(flags)}: '
                            + path_harness.run_subcommand(*_row_requests(key)[0], *flags)[2].strip()[-160:])
    judged, answered = _judge(path_harness, commands)
    refused, ran = _refused_others(path_harness, monkeypatch, [(f'row {key}', row.replacement) for key, row in RETIREMENTS.items()])
    assert answered >= 25 and ran >= 5, f'the inventory went vacuous: {answered} and {ran} commands ran'
    assert unread == set(_PROSE_ROWS)
    assert not problems + judged + refused, '\n'.join(problems + judged + refused)


def test_a_recipe_describes_no_retired_spelling_of_its_noun():
    """``help://examples/data`` described ``reveal json config.json --view flatten`` as "also: ?schema ... ?gron"."""
    named = []
    for recipe in (recipe for group in _EXAMPLE_RECIPES.values() for recipe in group['recipes']):
        noun = _owner(recipe['query'], recipe['query'])
        named += [f'{recipe["query"]}: {spelling}' for pattern, spelling in sorted(_retired_spellings(noun).items() if noun else ())
                  if re.search(pattern, recipe['description'] + ' ' + recipe['goal'])
                  or re.search(rf'(?<!\w){re.escape(spelling)}\b', recipe['description'])]
    assert named == []
