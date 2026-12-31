#!/usr/bin/env python3
"""Ratchet: the first screen teaches no retired spelling (BACK-2196).

Retired spellings still run and print a "replaced by" note, so the executable-docs gate cannot see a
README that teaches them. This reads the one ``RETIREMENTS`` table (reveal/cli/retirements.py) and fails
when a teaching surface names a retired spelling outside a sentence that says it is retired:

- ``README.md`` and ``ROADMAP.md`` (minus its release history),
- the first section of ``reveal/docs/AGENT_HELP.md`` (everything before "Common Tasks") and the generated
  ``--agent-help`` screen,
- ``help://quick`` and every ``help://examples/<task>`` recipe.

A new ``RETIREMENTS`` row is covered the day it lands: the patterns are derived from the key's kind
(``subcommand:``, ``scheme:``, ``param:``, ``value:``, ``flag:``, ``target:``); the hotspots rows joined that
way (BACK-2149). The generated ``param:NOUN.NAME`` family (a bare shared-control key on an open-field noun,
BACK-2654 rule 8) is scanned too, though RETIREMENTS does not hold it (``invocation.generated_retirements``). tests/test_retired_names_ratchet_back2196.py holds the positive controls.

Code-element outline examples are classified with the real argument parser. The
static check covers explicit element positionals; inline ``file.py:2`` binding
depends on filesystem evidence at runtime and is not inferred from teaching text.

Every other shipped Markdown doc (top-level and ``reveal/docs/``; CHANGELOG and tests excluded) is held
to a per-file count in ``.github/retired_names_docs_baseline.json`` that may only fall (BACK-2546): the
first-screen check missed adapter and dev guides that still taught ``--sideeffects``, ``stats://`` and
``depends://``. A doc not in the baseline must name none; ``--write-baseline`` lowers the counts after a
doc is fixed (it refuses to raise one).

The same per-file count holds the string literals of ``reveal/**/*.py`` (docstrings excluded): a hint a command
prints at runtime is a teaching surface too (BACK-3060: ``--explain-file`` and ``--language-info`` hints outlived
their retirement). The modules that define or parse the retired spellings themselves are exempt (``CODE_EXEMPT``).

Run:
    python scripts/check_retired_names.py        # exits 1 and names each line that teaches one
    python scripts/check_retired_names.py --write-baseline   # record lower per-doc counts
"""
import ast
import functools
import json
import re
import shlex
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reveal.adapters.help import HelpAdapter  # noqa: E402
from reveal.cli.invocation import RETIREMENTS  # noqa: E402

# A unit that says the spelling is retired, replaced or renamed may name it. A table row counts with its
# header row, so a "Replaces" column may list old names.
REPLACED_BY_CONTEXT = re.compile(r'retired|retiring|deprecated|\(removed\)|\bexits? 2\b|\b(?:was|were) removed\b|replaced|replaces|renamed|\(was\b|\bwas:|formerly|instead of|\bnote:',
                                 re.IGNORECASE)

LIST_ITEM = re.compile(r'\s*(?:[-*+]|\d+\.)\s')

# `--check` / `--lint` are retired for the file route only: `reveal ssl://host --check`,
# `reveal @hosts.txt --check`, `reveal --stdin --batch --check` and `reveal <uri> --check` are the live spellings.
FILE_ROUTE_CHECK = re.compile(r"reveal\s+(?!@|-|<uri>|\S*://)[^\s|'\"]+\s[^|\n]*--(?:check|lint)(?![\w-])")
# `--verbose` is retired on the declared nouns only (it is `--detail full` there, or the noun's legacy word verbose;
# COMMAND_MODEL "Detail", BACK-2654): the file route, nginx and review keep the live flag.
# JSON's view words, retired as the first bare word of a query (BACK-2615): `?type=book` filters a data field.
FIRST_BARE_SELECTORS = {('json', word) for word in ('schema', 'flatten', 'gron', 'type', 'keys', 'length')}


def _declared_verbose():
    from reveal.adapters.base import get_adapter_class, list_supported_schemes
    nouns = sorted(s for s in list_supported_schemes() if getattr(get_adapter_class(s), 'PARAM_SPECS', None))
    names = '|'.join(re.escape(noun) for noun in nouns)
    return re.compile(rf"(?:(?<![\w/.-])reveal\s+(?:{names})\b|(?<![\w-])(?:{names})://)[^|\n#]*--verbose(?![\w-])")


# `reveal health` takes ops targets; a plain path (code) is `reveal check`'s. `.conf` stays an ops target.
HEALTH_ARG = re.compile(r"reveal\s+health\b([^`|\n#;&—]*)")
_HEALTH_VALUE_FLAGS = frozenset({'--format', '-f', '--timeout', '--config', '--select', '--ignore'})
def _outline_names_a_code_element(line):
    from reveal.cli.invocation import Invocation
    from reveal.cli.parser import create_argument_parser
    from reveal.registry import get_markdown_extensions

    if '--outline' not in line:
        return False
    for match in re.finditer(r'\breveal\s+([^`\n]+)', line):
        lexer = shlex.shlex(match[1], posix=True, punctuation_chars='|;')
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:
            continue  # Prose with an unmatched quote is not a command example.
        end = next((i for i, token in enumerate(tokens) if token in {'|', ';'}), len(tokens))
        invocation = Invocation.parse(['reveal', *tokens[:end]])
        if invocation.command is not None:
            continue
        parser = create_argument_parser('', full_help=False)
        with redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            try:
                args = parser.parse_args(invocation.argv)
            except SystemExit:
                continue  # Only accepted path-form invocations establish this context.
        if (args.outline and args.path and args.element
                and Path(args.path).suffix.lower() not in get_markdown_extensions()):
            return True
    return False


def _health_names_a_code_path(line):
    match = HEALTH_ARG.search(line)
    if not match:
        return False
    # Generated help aligns a prose description after the usage with two or
    # more spaces. Its words are not positional health targets.
    arguments = re.split(r'\s{2,}', match.group(1).strip(), maxsplit=1)[0]
    skip_next = False
    for raw in arguments.split():
        # A token ending a clause (``--stdin):``, ``ssl://example.com,``) ends the command; prose follows (BACK-3060).
        token = raw.rstrip('),;:')
        ends_clause = token != raw
        if skip_next:
            skip_next = False
        elif token in _HEALTH_VALUE_FLAGS:
            skip_next = True
        elif not (token.startswith(('-', '[', '<')) or token.endswith(']') or '://' in token
                  or token.endswith('.conf') or token.isupper()):  # flag, placeholder, ops target, or ALL-CAPS metavariable (TARGET)
            return True
        if ends_clause:
            return False
    return False


# Discovery flags other commands spell too (``reveal check --rules``, ``reveal offline --languages``, prose about a
# ``--schema``): only the main command's form of these is retired.
SHARED_FLAG_WORDS = ('--discover', '--languages', '--rules', '--explain', '--profiles', '--schema', '--capabilities')


def _main_form(*flags):
    """Whether a line runs ``reveal`` itself, not a subcommand, with every one of *flags*."""
    def teaches(line):
        from reveal.cli.invocation import COMMANDS
        for match in re.finditer(r'(?<![\w/.-])reveal[ \t]+([^`|\n#]*)', line):
            words = [word.strip("'\"(),.:;") for word in match[1].split()]
            first = next((word for word in words if not word.startswith('-')), None)
            if first not in COMMANDS and all(any(w == f or w.startswith(f + '=') for w in words) for f in flags):
                return True
        return False
    return teaches


@functools.lru_cache(maxsize=None)
def _patterns(key):
    """Regexes (or predicates) that find the retired spelling *key* in a line of teaching text.

    Cached: the answer depends on *key* alone, and scan() asks for every key on every line of every shipped
    doc. Uncached, building these regexes was about 95 of the ratchet's 128 s (11.6M calls, profiled)."""
    return tuple(_build_patterns(key))


def _build_patterns(key):
    kind, _, rest = key.partition(':')
    if kind == 'subcommand':
        # `reveal review`, and the bare backticked name a prose list uses (`review` 0 pass, 1 findings)
        return [re.compile(rf'(?<![\w/.-])reveal\s+{re.escape(rest)}\b(?!://)'),
                re.compile(rf'(?<![\w`]){{1}}`{re.escape(rest)}`(?![\w`:/])')]
    if kind == 'scheme':
        return [re.compile(rf'(?<![\w-]){re.escape(rest)}://')]
    if kind == 'param':
        scheme, _, param = rest.partition('.')
        if (scheme, param) in FIRST_BARE_SELECTORS:  # only the first bare word selects; ?type=x is a data field
            return [re.compile(rf"{re.escape(scheme)}://[^\s'\"`]*\?{re.escape(param)}(?![\w=-])")]
        return [re.compile(rf"{re.escape(scheme)}://[^\s'\"`]*[?&]{re.escape(param)}(?![\w-])"),
                re.compile(rf'reveal\s+{re.escape(scheme)}\b[^\n`|]*\s--{re.escape(param)}(?![\w-])')]
    if kind == 'value':
        scheme, _, pair = rest.partition('.')
        param, _, value = pair.partition('=')
        patterns = [re.compile(rf"{re.escape(scheme)}://[^\s'\"`]*[?&]{re.escape(param)}={re.escape(value)}\b"),
                    re.compile(rf"reveal\s+{re.escape(scheme)}\b[^\n`|]*\s--{re.escape(param)}(?:=|[ \t]+){re.escape(value)}(?![\w-])")]
        if value == 'true':  # a bare key binds true, a bare optional-value flag carries it (Calls ?detail, --detail; BACK-2774)
            patterns += [re.compile(rf"{re.escape(scheme)}://[^\s'\"`]*[?&]{re.escape(param)}(?![\w=-])"),
                         re.compile(rf"reveal\s+{re.escape(scheme)}\b[^\n`|]*\s--{re.escape(param)}(?![\w=-])"
                                    rf"(?![ \t]+[^\s`|'\")\]#-])")]
        return patterns
    if kind == 'flag' and not rest.startswith('--'):  # flag:<noun>.<--flag>, after the noun's URI or its subcommand
        noun, _, flag = rest.partition('.')
        return [re.compile(rf"(?<![\w-]){re.escape(noun)}://[^\n`|]*\s{re.escape(flag)}(?![\w-])"),
                re.compile(rf'reveal\s+{re.escape(noun)}(?=\s)[^\n`|]*\s{re.escape(flag)}(?![\w-])')]
    if kind == 'flag':
        if key == 'flag:--check':
            return [FILE_ROUTE_CHECK]
        if key == 'flag:--verbose':
            return [_declared_verbose()]
        if key == 'flag:--format=typed':
            return [re.compile(r'--format(?:=|[ \t]+)typed(?![\w-])')]
        if rest in SHARED_FLAG_WORDS:
            return [_main_form(rest)]
        return [re.compile(rf'(?<![\w-]){re.escape(rest)}(?![\w-])')]
    if kind == 'mcp':  # an MCP tool taught as a call; a list that only names it (the tool catalog) teaches nothing
        return [re.compile(rf'(?<![\w]){re.escape(rest)}\(')]
    if kind == 'python':  # a keyword of a reveal.api function: element(..., element_type=...)
        function, _, keyword = rest.partition('.')
        return [re.compile(rf'(?<![\w]){re.escape(function)}\([^)\n]*\b{re.escape(keyword)}\s*=')]
    if kind == 'target' and key == 'target:health.code':
        return [_health_names_a_code_path]
    if kind == 'target' and key == 'target:nav.outline':
        return [_outline_names_a_code_element]
    if kind == 'target' and rest.endswith('.all'):  # a discovery flag with --all (DISCOVERY_FLAGS)
        return [_main_form('--' + rest[:-len('.all')], '--all')]
    if kind == 'target' and key == 'target:help.search-term':  # the term in the path (BACK-2773 ruling S7)
        return [re.compile(r"help://search/[^\s'\"`)]")]
    if kind == 'target' and rest.endswith('.element'):  # SCHEME:// ELEMENT, the positional after a resource URI
        scheme = rest[:-len('.element')]
        # The element word ends the command (end of line, a comment, a flag, a pipe or the closing backtick); a prose
        # word after a URI (``reveal help://agent/full for all``) is not one.
        return [re.compile(rf"reveal[ \t]+['\"]?{re.escape(scheme)}://[^\s'\"`]*['\"]?[ \t]+"
                           rf"(?![-|#&>(<\\]|\S*://|(?:or|and|for|to|with|then|in)\b)[\w\"'.][^\s`]*[ \t]*(?:$|#|--|`|\|)",
                           re.MULTILINE)]
    return []


def _sample(key):
    """One line that spells *key* the way a README would, for the positive control."""
    kind, _, rest = key.partition(':')
    if kind == 'subcommand':
        return f'reveal {rest} src/'
    if kind == 'scheme':
        return f'reveal {rest}://src/'
    if kind == 'param':
        scheme, _, param = rest.partition('.')
        if (scheme, param) in FIRST_BARE_SELECTORS:
            return f"reveal '{scheme}://src/?{param}'"
        return f"reveal '{scheme}://src/?{param}=x'"
    if kind == 'value':
        scheme, _, pair = rest.partition('.')
        param, _, value = pair.partition('=')
        return f"reveal '{scheme}://src/?{param}={value}'"
    if key == 'flag:--verbose':
        return 'reveal surface src/ --verbose'
    if kind == 'flag' and not rest.startswith('--'):
        noun, _, flag = rest.partition('.')
        return f'reveal {noun}://src/ {flag} 3'
    if kind == 'flag':
        return f'reveal src/app.py {rest}'
    if kind == 'mcp':
        return f"{rest}('help://quick')"
    if kind == 'python':
        function, _, keyword = rest.partition('.')
        return f"api.{function}('app.py', 'NAME', {keyword}='x')"
    if kind == 'target' and rest.endswith('.all'):
        return f"reveal --{rest[:-len('.all')]} --all"
    if key == 'target:health.code':
        return 'reveal health ./src'
    if key == 'target:nav.outline':
        return 'reveal app.py work --outline'
    if key == 'target:help.search-term':
        return 'reveal help://search/callers'
    if kind == 'target' and rest.endswith('.element'):
        return {'help': 'reveal help:// quick', 'reveal': 'reveal reveal://adapters/env.py EnvAdapter',
                'diff': 'reveal diff://app.py:old.py handle_request'}.get(
            rest[:-len('.element')], f"reveal {rest[:-len('.element')]}://x NAME")
    raise AssertionError(f'no sample for {key}')


def _matches(pattern, line):
    return pattern(line) if callable(pattern) else bool(pattern.search(line))


def _units(text):
    """(line number, the unit it sits in, the line): a fenced line or a table row stands alone, prose is
    judged by its whole paragraph, because a "replaced by" sentence wraps across lines."""
    lines = text.split('\n')
    out, fence, i, header = [], False, 0, ''
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith('```'):
            fence = not fence
            i += 1
        elif not fence and line.lstrip().startswith('|'):
            header = header if i and lines[i - 1].lstrip().startswith('|') else line
            out.append((i + 1, f'{header}\n{line}', line))
            i += 1
        elif fence or not line.strip():
            out.append((i + 1, line, line))
            i += 1
        else:
            j = i
            while j < len(lines) and lines[j].strip() and not lines[j].lstrip().startswith(('```', '|')):
                j += 1
            # a list item is its own unit: its neighbours' "retired" says nothing about it
            starts = [k for k in range(i, j) if k == i or LIST_ITEM.match(lines[k])] + [j]
            for a, b in zip(starts, starts[1:]):
                block = '\n'.join(lines[a:b])
                out.extend((k + 1, block, lines[k]) for k in range(a, b))
            i = j
    return out


def generated_rows():
    """The generated row family (BACK-2654 rule 8): ``param:NOUN.NAME`` for a bare key named like a shared control on
    an open-field noun that does not declare it (``markdown://docs?kind=guide`` notes ``?where=kind=guide``). The rows
    are not in RETIREMENTS (``invocation.retirement_note`` builds them from the noun's declarations), so a table scan
    would never see a doc teaching one."""
    from reveal.cli.invocation import generated_retirements
    return generated_retirements()


@functools.lru_cache(maxsize=None)
def _prefilter_tokens(key):
    """Required literal substring(s) for *key*: at least one must appear in ``line`` before running
    ``_patterns(key)`` (BACK-2906). Empty tuple means no prefilter (always run the regexes)."""
    kind, _, rest = key.partition(':')
    if kind == 'subcommand':
        return (rest,)
    if kind == 'scheme':
        return (f'{rest}://',)
    if kind == 'param':
        _, _, param = rest.partition('.')
        return (param,)
    if kind == 'value':
        _, _, pair = rest.partition('.')
        param, _, _ = pair.partition('=')
        return (param,)
    if kind == 'flag' and not rest.startswith('--'):
        _, _, flag = rest.partition('.')
        return (flag,)
    if kind == 'flag':
        if key == 'flag:--check':
            return ('--check', '--lint')
        if key == 'flag:--format=typed':
            return ('--format',)
        return (rest,)
    if kind == 'mcp':
        return (f'{rest}(',)
    if kind == 'python':
        function, _, _ = rest.partition('.')
        return (f'{function}(',)
    if kind == 'target':
        if key == 'target:health.code':
            return ('health',)
        if key == 'target:nav.outline':
            return ('--outline',)
        if rest.endswith('.all'):
            return ('--all',)
        if key == 'target:help.search-term':
            return ('help://search/',)
        if rest.endswith('.element'):
            return (f"{rest[:-len('.element')]}://",)
    return ()


@functools.lru_cache(maxsize=1)
def teaching_table():
    """Every retired spelling a teaching surface must not name: the RETIREMENTS rows and the generated family."""
    return {**RETIREMENTS, **generated_rows()}


def scan(text, table=None):
    """Every (line number, key, line) where *text* teaches a retired spelling."""
    table = teaching_table() if table is None else table
    compiled = [(key, _prefilter_tokens(key), _patterns(key)) for key in table]
    hits = []
    for number, unit, line in _units(text):
        # Every pattern in _build_patterns requires at least one of these markers on the line.
        if ('reveal' not in line and '://' not in line and '--' not in line
                and '`' not in line and '(' not in line):
            continue
        if REPLACED_BY_CONTEXT.search(unit):
            continue
        for key, tokens, patterns in compiled:
            if tokens and not any(tok in line for tok in tokens):
                continue
            if any(_matches(p, line) for p in patterns):
                hits.append((number, key, line.strip()[:140]))
    return hits


# --- the surfaces --------------------------------------------------------------------------

def _read(name):
    return (ROOT / name).read_text(encoding='utf-8')


def _agent_help_first_section():
    head, sep, _ = _read('reveal/docs/AGENT_HELP.md').partition('\n## Common Tasks')
    assert sep, 'AGENT_HELP.md lost its "Common Tasks" heading, the first section has no end'
    return head


def _roadmap_without_release_history():
    """The ROADMAP minus "What We've Shipped": a release entry names what shipped at the time."""
    head, sep, rest = _read('ROADMAP.md').partition("\n## What We've Shipped")
    assert sep, "ROADMAP.md lost its \"What We've Shipped\" section (release prep and V011 need it)"
    return head + '\n## ' + rest.partition('\n## ')[2]


def _help_quick():
    out = subprocess.run([sys.executable, '-m', 'reveal', 'help://quick'], capture_output=True, text=True,
                         encoding='utf-8', cwd=ROOT, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _agent_help():
    """The `--agent-help` screen, generated from COMMANDS (BACK-1055)."""
    out = subprocess.run([sys.executable, '-m', 'reveal', '--agent-help'], capture_output=True, text=True,
                         encoding='utf-8', cwd=ROOT, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _cli_help():
    out = subprocess.run([sys.executable, '-m', 'reveal', '--help'], capture_output=True,
                         text=True, encoding='utf-8', cwd=ROOT, check=False)
    assert out.returncode == 0, out.stderr
    # Argparse's usage inventory includes accepted compatibility flags; the
    # descriptions below it disclose their replacement. Scan the teaching text.
    return out.stdout.partition('\n\n')[2]


def _bare_keys_as(scheme, text):
    """*text* with each bare ``?key`` spelled ``SCHEME://?key``, the spelling the patterns know: on a noun's own page
    (its schema descriptions, its adapter guide) a bare key is that noun's."""
    return re.sub(r'(?<![\w:/?&])\?(?=[a-z_])', f'{scheme}://?', text)


def _guide_scheme(name):
    """The noun whose adapter guide *name* is (``reveal/docs/adapters/CLAUDE_ADAPTER_GUIDE.md``: claude), or None."""
    from reveal.adapters.base import get_adapter_class
    path = Path(name)
    if path.parent.as_posix() != 'reveal/docs/adapters' or not path.name.endswith('_ADAPTER_GUIDE.md'):
        return None
    scheme = path.name[:-len('_ADAPTER_GUIDE.md')].lower()
    return scheme if get_adapter_class(scheme) is not None else None


def _schema_descriptions():
    """Every description and note on every adapter's ``help://schemas`` page: what an agent reads to learn an answer's
    fields and how to ask for it (BACK-2995). One line each; a bare ``?key`` is the page's own noun's, so it is scanned
    as ``SCHEME://?key``, the spelling the patterns know."""
    from reveal.adapters.base import get_adapter_class, list_supported_schemes
    lines = []

    def walk(node, scheme):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ('description', 'note', 'notes') and isinstance(value, str):
                    lines.extend(_bare_keys_as(scheme, line) for line in value.splitlines() if line.strip())
                else:
                    walk(value, scheme)
        elif isinstance(node, list):
            for value in node:
                walk(value, scheme)

    for scheme in list_supported_schemes():
        schema = getattr(get_adapter_class(scheme), 'get_schema', None)
        if schema is not None:
            walk(schema(), scheme)
    return '\n\n'.join(lines)  # each its own unit: a 'retired' in one description excuses no other


def _example_recipes():
    adapter = HelpAdapter()
    lines = []
    for task in adapter.get_element('examples')['available_tasks']:
        for recipe in adapter.get_element(f'examples/{task}')['recipes']:
            lines.append(f"{recipe['query']}  # {recipe.get('description', '')}")
    return '\n'.join(lines)


SURFACES = {
    'README.md': lambda: _read('README.md'),
    'ROADMAP.md (without release history)': _roadmap_without_release_history,
    'AGENT_HELP.md (first section)': _agent_help_first_section,
    '--agent-help': _agent_help,
    'help://quick': _help_quick,
    '--help': _cli_help,
    'help://examples': _example_recipes,
    'help://schemas descriptions': _schema_descriptions,
}


# --- every other shipped doc, held to a falling per-file count (BACK-2546) -------------------

DOCS_BASELINE = ROOT / '.github' / 'retired_names_docs_baseline.json'
_SKIP_PARTS = {'.git', 'tests', 'node_modules', '.venv', 'venv', 'build', 'dist', '.tox'}
# Already held to zero above, whole or in part; the per-doc count would double-count them.
_FIRST_SCREEN_DOCS = {'README.md', 'ROADMAP.md', 'reveal/docs/AGENT_HELP.md'}


def shipped_docs():
    """Top-level and reveal/docs/ Markdown, minus the CHANGELOG (a record of what each release did) and the 1.0 migration
    table (generated from RETIREMENTS: every line names a retired spelling on purpose, BACK-2718)."""
    docs = [*ROOT.glob('*.md'), *(ROOT / 'reveal' / 'docs').rglob('*.md')]
    return sorted(
        path.relative_to(ROOT).as_posix() for path in docs
        if not _SKIP_PARTS & set(path.relative_to(ROOT).parts) and 'CHANGELOG' not in path.name
        and path.name != 'MIGRATING_TO_1.0.md'
    )


# The modules whose literals ARE the retired spellings: the RETIREMENTS table and the parser and routing that still
# accept each one so it can exit 2 naming its replacement.
CODE_EXEMPT = ('reveal/cli/invocation.py', 'reveal/cli/retirements.py', 'reveal/cli/parser.py', 'reveal/cli/routing/', 'reveal/main.py',
               'reveal/nav_params.py')


def shipped_code():
    """Package modules whose string literals reach users, minus CODE_EXEMPT."""
    return sorted(
        name for name in (path.relative_to(ROOT).as_posix() for path in (ROOT / 'reveal').rglob('*.py'))
        if not any(name == ex or (ex.endswith('/') and name.startswith(ex)) for ex in CODE_EXEMPT)
    )


def code_literals(name):
    """The non-docstring prose literals of one module, one per paragraph so ``scan`` judges each alone. A literal with
    no whitespace (``'--search'`` in a CliBinding or LegacySpelling) is a definition, not a hint."""
    tree = ast.parse(_read(name))
    docstrings = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
        and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
    }
    return '\n\n'.join(
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
        and any(ch.isspace() for ch in node.value.strip())
    )


def _baselined_hits(name):
    if name.endswith('.py'):
        return scan(code_literals(name))
    text, scheme = _read(name), _guide_scheme(name)
    # A noun's own guide spells its options as bare keys (``?raw``, ``?schema``): read them as that noun's
    # (BACK-2213), as its schema page is.
    return scan(_bare_keys_as(scheme, text) if scheme else text)


def doc_counts():
    counts = {}
    for name in [*shipped_docs(), *shipped_code()]:
        if name in _FIRST_SCREEN_DOCS:
            continue
        hits = _baselined_hits(name)
        if hits:
            counts[name] = len(hits)
    return counts


def docs_over_baseline(counts=None, baseline=None):
    """(doc, count, allowed) for every shipped doc that teaches more retired spellings than recorded."""
    counts = doc_counts() if counts is None else counts
    if baseline is None:
        baseline = json.loads(DOCS_BASELINE.read_text(encoding='utf-8')) if DOCS_BASELINE.exists() else {}
    return [(name, count, baseline.get(name, 0)) for name, count in sorted(counts.items())
            if count > baseline.get(name, 0)]


def write_docs_baseline():
    counts = doc_counts()
    over = docs_over_baseline(counts)
    if over and DOCS_BASELINE.exists():
        for name, count, allowed in over:
            print(f'{name}: {count} > {allowed}: fix the doc, the baseline only falls')
        return 1
    DOCS_BASELINE.write_text(json.dumps(counts, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(f'wrote {DOCS_BASELINE.relative_to(ROOT)}: {sum(counts.values())} line(s) in {len(counts)} doc(s)')
    return 0


def surface_hits(name):
    """The (line number, key, line) hits of one surface; an empty surface is an error, not a pass."""
    text = SURFACES[name]()
    assert len(text) > 500, f'{name} came back empty'
    return scan(text)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ['--write-baseline']:
        return write_docs_baseline()
    failed = 0
    for name in SURFACES:
        hits = surface_hits(name)
        for number, key, line in hits:
            print(f'{name}: line {number}: {key}: {line}')
        failed += len(hits)
    counts = doc_counts()
    over = docs_over_baseline(counts)
    for name, count, allowed in over:
        for number, key, line in _baselined_hits(name):
            print(f'{name}: line {number}: {key}: {line}')
        print(f'{name}: {count} line(s) teach a retired spelling, baseline {allowed}')
    if failed or over:
        print(f'\n{failed + len(over)} problem(s): name a retired spelling only in a "replaced by" sentence '
              '(or use its replacement). See scripts/check_retired_names.py.')
        return 1
    print(f'retired-names ratchet OK ({len(teaching_table())} retired spellings, {len(SURFACES)} surfaces, '
          f'{len(shipped_docs())} shipped docs, {len(shipped_code())} modules\' literals: '
          f'{sum(counts.values())} baselined line(s) in {len(counts)} file(s))')
    return 0


if __name__ == '__main__':
    sys.exit(main())
