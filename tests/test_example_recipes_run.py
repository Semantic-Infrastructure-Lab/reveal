"""Every ``help://examples`` recipe runs as written (BACK-1365, first slice).

``help://examples/<task>`` is the cheapest answer reveal gives an agent, and nothing ran it:
recipes drifted from the code (a flag the adapter ignores, a result type that was renamed)
and only a hand audit found out (BACK-859, blazing-permafrost-0925). This runs each recipe
in the contract harness's hermetic fixture tree (``tests/test_output_contract_compliance``)
and fails when one

- exits nonzero, beyond its command's own findings exit (``review`` 1 = warnings),
- prints a warning or error on stderr (the flag ledger's "has no effect" note, an error), or
  carries a ``meta.warnings`` entry saying the query named something the adapter doesn't
  have or consume (``unknown_filter_key``, ``unknown_sort_field``, ``unused_flag``, ...), or
- answers with a result ``type`` other than the recipe's ``output_type``.

Placeholders (``<repo>``, ``src``, ``/path/to/app.db``) are mapped onto the fixture. Recipes
that need a live host, a server's config or a recorded session are skipped with the reason;
AGENT_HELP.md and guides are inventoried, with discovery commands executed; target-specific
commands run literally in ``tests/doc_command_fixture.py``, a tree built under the names the
docs use, and the ones it can't hold (a host, a jq pipeline, a fake commit hash, a path it
lacks) stay skips that name what they need -- this is not complete coverage. Violations
that exist today are strict xfails naming their task, so a fix fails the run until its entry
is deleted. Text recipes run too, with positive matches for nine result families;
registered grep pipelines run without a shell, and multiline doc arguments stay intact.
Filter recipes, schema examples and bare ast:// / markdown:// doc commands are held to their
own query: every row satisfies its predicates, in its sort= order, within its limit=.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from reveal.adapters.help import _EXAMPLE_RECIPES
from reveal.cli.invocation import COMMANDS, RETIREMENTS, refused_noun_row
from claude_session_fixture import build_claude_home
from codex_session_fixture import build_codex_home
from test_output_contract_compliance import _Harness, _build_tree
from scripts.doc_examples import (DOCUMENTED_FAILURE as _DOCUMENTED_FAILURE,  # noqa: F401  (re-exported)
                                  documented_commands as _documented_commands,
                                  documented_sources as _documented_sources,
                                  documented_uri_requests as _documented_uri_requests,
                                  embedded_markdown_commands as _embedded_markdown_commands,  # noqa: F401
                                  shell_reveal_commands as _shell_reveal_commands)

pytestmark = pytest.mark.contract

# Schemes whose recipes need a network host, a server's own files or credentials.
NEEDS_HOST = ('ssl://', 'nginx://', 'domain://', 'autossl://', 'cpanel://', 'letsencrypt://',
              'mysql://')
# Schemes whose recipes name a recorded session the fixture doesn't have (BACK-1594;
# claude:// has one: tests/claude_session_fixture.py).
NEEDS_SESSION = ()

# Placeholder -> fixture path, longest first; `src` is mapped separately below.
PLACEHOLDERS = (
    ('codex://SESSION-ID', 'codex://019e5cc5'),
    ('<old-tag>..<new-tag>', 'v1..v2'),
    ('<repo>/<module>', 'proj/app.py'),
    ('<repo>', 'proj'),
    ('<file>', 'proj/app.py'),
    ('<refA>', 'v1'),
    ('<refB>', 'v2'),
    ('/path/to/app.db', 'proj/app.db'),
    ('/path/to/data.xlsx', 'proj/data.xlsx'),
    ('docs/README.md', 'proj/README.md'),
    ('docs/', 'proj/'),
    ('config.json', 'proj/data.json'),
)

# A subcommand's own findings exit (its --help states it); anything else must exit 0. Exit 2 is usage
# rejection and 3 is lost analysis for every command here, so neither is a findings exit (BACK-2051).
FINDINGS_EXITS = {'review': {0, 1}, 'check': {0, 1}, 'hotspots': {0, 1}, 'deps': {0, 1},
                  'health': {0, 1}, 'imports': {0, 1}}
# Flag forms with the same findings exit: --check is `reveal check` (1 = issues found);
# --validate-schema documents 1 = validation failures (SCHEMA_VALIDATION_HELP.md "Exit Codes").
FINDINGS_FLAGS = {'--check': {0, 1}, '--validate-schema': {0, 1}, '--fail-on': {0, 1}}


def _findings_exits(argv):
    exits = set(FINDINGS_EXITS.get(argv[0], {0}))
    for flag, codes in FINDINGS_FLAGS.items():
        if flag in argv:
            exits |= codes
    return exits

# A stderr line that reports a problem. Progress lines (review's "Scanning complexity…")
# are not one.
# The one note of a retiring URI request (BACK-2716): a doc example that still teaches a URI request answers with it. Such
# examples are counted and may only fall (`test_doc_uri_requests_only_fall`); they move per noun package and in the
# consumer sweep (BACK-2071), so the clean-stderr check does not fail on the note itself.
REQUEST_NOTE = re.compile(r'^(?:note: )?an? \w+:// (?:request|query string) is deprecated(?: and works until 1\.0)?; use ')
PROBLEM_LINE = re.compile(r'(?i)\b(error|warning|note|no effect|unknown|not recognized|ignored)\b')
# stderr lines that are the test environment talking, not the recipe. (pack's standing not-requested notice,
# BACK-1006, left stderr for its Rules pointer, BACK-2599.)
ENVIRONMENT_NOISE = ('not yet downloaded',)
# meta.warnings that mean the query itself drifted. The standing disclosures (W-CALLS-1
# "dynamic dispatch is not resolved", complexity_is_unweighted) are true of every run.
DRIFT_WARNING = re.compile(r'^(?:unknown_|unused_flag$|unused_query_param$)')

KNOWN_VIOLATIONS: dict = {}


def _recipes():
    params = []
    for task, group in sorted(_EXAMPLE_RECIPES.items()):
        for recipe in group['recipes']:
            query = recipe['query']
            marks = []
            if any(scheme in query for scheme in NEEDS_HOST):
                marks.append(pytest.mark.skip(reason='needs a live host or server files'))
            elif any(scheme in query for scheme in NEEDS_SESSION):
                marks.append(pytest.mark.skip(reason='needs a recorded session (BACK-1594)'))
            elif query in KNOWN_VIOLATIONS:
                marks.append(pytest.mark.xfail(strict=True, reason=f'{KNOWN_VIOLATIONS[query]}: known violation'))
            params.append(pytest.param(recipe, marks=marks, id=f'{task}:{query}'))
    return params


def _argv(query):
    """The recipe as the argv `reveal` gets, placeholders mapped onto the fixture."""
    query = query.split(' | ')[0]  # first stage; _assert_text_as_written executes the remaining stages
    for placeholder, path in PLACEHOLDERS:
        query = query.replace(placeholder, path)
    argv = shlex.split(query)
    if argv[0] == 'reveal':
        argv = argv[1:]
    return [('proj' + a[3:] if a == 'src' or a.startswith('src/') else a.replace('://src', '://proj'))
            for a in argv]


@pytest.fixture(scope='module')
def harness(tmp_path_factory):
    root = tmp_path_factory.mktemp('recipe_harness')
    _build_tree(root)
    _enrich_recipe_tree(root)
    build_claude_home(root / 'home')
    build_codex_home(root / 'home')
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv('DB_RECIPE_FIXTURE', 'fixture-db')
        mp.setenv('DATABASE_URL', 'postgres://fixture')  # env://DATABASE_URL examples
        yield _Harness(root)


def _enrich_recipe_tree(root):
    """Positive matches for documented claims, separate from the base contract fixture."""
    if shutil.which('git'):
        # Pack's --since examples name `main` and `HEAD~3`, and a ref that is not there fails (BACK-2857).
        identity = ['-c', 'user.name=t', '-c', 'user.email=t@example.com']
        subprocess.run(['git', '-C', str(root), *identity, 'commit', '-q', '--allow-empty', '-m', 'fourth'],
                       check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_DATE='2026-01-04T12:00:00',
                                GIT_COMMITTER_DATE='2026-01-04T12:00:00'))
        subprocess.run(['git', '-C', str(root), 'branch', '-f', 'main', 'HEAD~1'], check=True, capture_output=True)
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(30))
    padding = ''.join(f'    x += {i}\n' for i in range(110))
    (root / 'proj' / 'claims.py').write_text(
        'import requests\nfrom abc import ABC, abstractmethod\n'
        'class Boundary(ABC):\n    @abstractmethod\n    def run(self):\n        pass\n'
        'def auth_gate(x):\n    return x\n'
        'def error_handler(x):\n    return x\n'
        f'def query_complex(x):\n{branches}    return -1\n'
        f'def large_function(x):\n{padding}    return x\n'
        'def external_boundary():\n    return requests.get("https://example.invalid")\n'
        # calls:// examples name validate_item: an absent name exits 2 (BACK-2066, decision d).
        'def validate_item(x):\n    return auth_gate(x)\n'
        'def post_item(x):\n    return validate_item(x)\n',
        encoding='utf-8')
    (root / 'proj' / 'cycle_a.py').write_text('import cycle_b\n', encoding='utf-8')
    (root / 'proj' / 'cycle_b.py').write_text('import cycle_a\n', encoding='utf-8')
    (root / 'proj' / 'README.md').write_text(
        '---\ntitle: Fixture\ntype: guide\n---\n# Proj\n'
        'nginx deploy auth token\n\nSee [auth](auth.md) and [app](app.py).\n', encoding='utf-8')
    (root / 'proj' / 'auth.md').write_text('# Auth\nAuthentication token guide.\n', encoding='utf-8')
    # The markdown schema examples filter on topics, tags and status and aggregate beth_topics: a positive matching
    # fixture for them, so they answer rows rather than the unknown-field typo warning (BACK-2654 note #14; an aggregate
    # field gets the same warning since BACK-2614).
    (root / 'proj' / 'notes.md').write_text(
        '---\ntitle: Notes\ntopics: [reveal]\nbeth_topics: [reveal, docs]\ntags: [python]\nstatus: active\n---\n'
        '# Notes\n', encoding='utf-8')


def _pipeline(query):
    """Split shell pipes without splitting quoted URI operators; never invoke a shell."""
    lexer = shlex.shlex(query, posix=True, punctuation_chars='|')
    lexer.whitespace_split = True
    stages = [[]]
    for token in lexer:
        if token == '|':
            stages.append([])
        else:
            stages[-1].append(token)
    assert all(stages), f'Empty pipeline stage: {query}'
    return stages


def _assert_text_as_written(harness, query, literal=False):
    """``literal``: run the words as written (the named fixture has the names), no placeholder map."""
    stages = _pipeline(query)
    argv = stages[0][1:] if literal else _argv(query)
    code, out, err, _ = harness.run_subcommand(argv[0], *argv[1:])
    problems = [line for line in err.splitlines()
                if PROBLEM_LINE.search(line) and not any(n in line for n in ENVIRONMENT_NOISE)
                and not REQUEST_NOTE.search(line)]
    assert not problems, f"{query}: text stderr {problems[:3]}"
    assert code in _findings_exits(argv), f"{query}: text exit {code}"
    assert out.strip(), f"{query}: text renderer printed nothing"
    for stage in stages[1:]:
        assert stage[0] == 'grep', f'Pipeline stage needs an explicit fixture: {stage}'
        if not shutil.which('grep'):
            pytest.skip('grep is unavailable on this CI platform; pipeline requires it')
        filtered = subprocess.run(stage, input=out, capture_output=True, text=True,
                                  encoding='utf-8', timeout=30)
        assert filtered.returncode == 0 and filtered.stdout.strip(), (
            f"{query}: pipeline matched nothing: {filtered.stderr}")
        out = filtered.stdout
    return out


def _without_format(argv):
    """*argv* without its --format: a setting given twice with different values is an invalid request."""
    kept, skip = [], False
    for token in argv:
        if skip:
            skip = False
        elif token == '--format':
            skip = True
        elif not token.startswith('--format='):
            kept.append(token)
    return kept


def _assert_runs_as_written(harness, query, output_type, retired_note=None):
    """*retired_note* is the one note a retired scheme's own schema example prints (BACK-2066);
    any other note, a retired spelling's in a recipe included, is a problem."""
    argv = _without_format(_argv(query))  # the JSON run replaces the recipe's format: one --format (BACK-2654)
    code, out, err, _ = harness.run_subcommand(argv[0], *argv[1:], '--format', 'json')
    if retired_note is not None:
        # The JSON answer carries the note, and it is not also printed on stderr (BACK-2659).
        assert retired_note not in err.splitlines(), f"{query}: {retired_note!r} on stderr beside JSON"
        carried = [w.get('message') for w in (json.loads(out).get('meta') or {}).get('warnings') or []
                   if isinstance(w, dict) and w.get('code') == 'retired_spelling']
        assert carried.count(retired_note.removeprefix('note: ')) == 1, f"{query}: expected {retired_note!r} in {carried}"
    problems = [line for line in err.splitlines()
                if PROBLEM_LINE.search(line) and not any(n in line for n in ENVIRONMENT_NOISE)
                and not REQUEST_NOTE.search(line)]
    assert not problems, f"{query}: stderr {problems[:3]}"
    assert code in _findings_exits(argv), f"{query}: exit {code}"
    payload = json.loads(out)
    warnings = [w for w in (payload.get('meta') or {}).get('warnings') or []
                if isinstance(w, dict) and DRIFT_WARNING.match(str(w.get('type', '')))]
    assert not warnings, f"{query}: meta.warnings {warnings[:2]}"
    # A JSON answer carries its notes and prints none on stderr (BACK-2659), so the stderr check above no longer sees a
    # recipe that teaches a retired spelling: the answer's own retired_spelling entries are the evidence (BACK-2654).
    expected = retired_note.removeprefix('note: ') if retired_note else None
    notes = [w.get('message') for w in (payload.get('meta') or {}).get('warnings') or []
             if isinstance(w, dict) and w.get('code') == 'retired_spelling' and w.get('message') != expected
             and not REQUEST_NOTE.search(str(w.get('message')))]
    assert not notes, f"{query}: teaches a retired spelling: {notes[:2]}"
    if output_type:
        assert payload.get('type') == output_type, (
            f"{query}: type {payload.get('type')!r}, the recipe says {output_type!r}")

    return payload


def _assert_positive_claim(query, payload):
    fields = {'ast_query': 'results', 'markdown_query': 'results',
              'circular_dependencies': 'cycles', 'contracts': 'abcs',
              'markdown_backlinks': 'linked_by', 'markdown_link_graph': 'nodes',
              'patches_scan': 'groups', 'calls_uncalled': 'entries',
              'hotspots_scan': 'function_hotspots'}
    field = fields.get(payload.get('type'))
    if field:
        assert payload.get(field), f'{query}: positive fixture matched nothing in {field}'


# What a filter recipe's description claims ("Locate high-complexity functions") is what its own
# query states (complexity>15): every row satisfies each predicate, rows come in the sort=
# order, and limit= caps them (BACK-1611). Checked for the families whose rows carry the
# filtered field; a query naming any other key is not claim-checked (see the inventory test).
_PREDICATE = re.compile(r'^([a-z_-]+)(~=|>=|<=|=|>|<)(.+)$')
_AST_FIELDS = {'name': 'name', 'type': 'category', 'complexity': 'complexity', 'lines': 'line_count'}
_AST_TYPES = {'function': 'functions', 'class': 'classes', 'method': 'methods'}
_MARKDOWN_FIELDS = {'type': 'type', 'status': 'status'}
_IGNORED_KEYS = {'explain'}
# The canonical spellings the docs teach, read as the claims the checker already knows (BACK-2654: AST type is
# kind's legacy word, Markdown body-contains is match's).
_CANONICAL_KEYS = {'ast_query': {'kind': 'type'}, 'markdown_query': {'match': 'body-contains'}}
_SORT_FIELDS = {'name': 'name', 'lines': 'line_count', 'complexity': 'complexity',
                'modified': 'modified'}


def _markdown_body(root, row):
    text = (root / row['path']).read_text(encoding='utf-8')
    return text.split('---', 2)[2] if text.startswith('---') else text


def _row_matches(family, key, op, value, row, root):
    import fnmatch
    if family == 'markdown_query' and key == 'body-contains':
        return value.lower() in _markdown_body(root, row).lower()
    actual = row.get((_AST_FIELDS if family == 'ast_query' else _MARKDOWN_FIELDS)[key])
    if key == 'type' and family == 'ast_query':
        # ?type=a,b and ?type=a|b are OR; `method` is a function row that has an owner class.
        wanted = re.split(r'[,|]', value)
        if op == '=' and len(wanted) > 1:
            return any(_row_matches(family, key, op, one, row, root) for one in wanted)
        if value == 'method':
            return actual == 'functions' and bool(row.get('owner'))
        value = _AST_TYPES.get(value, value)
    if op == '~=':
        return re.search(value, str(actual)) is not None
    if op == '=' and re.fullmatch(r'\d+\.\.\d+', value):  # lo..hi, inclusive
        low, high = value.split('..')
        return actual is not None and int(low) <= float(actual) <= int(high)
    if op == '=':
        return fnmatch.fnmatch(str(actual), value) if '*' in value else str(actual) == value
    return actual is not None and {'>': float.__gt__, '<': float.__lt__, '>=': float.__ge__,
                                   '<=': float.__le__}[op](float(actual), float(value))


# A canonical request's flags, read as the query-string claims above (BACK-2613: the ast docs teach
# `reveal ast PATH --where EXPR --kind K --sort F --limit N`, the same claims as `ast://PATH?EXPR&kind=K&...`).
_CLAIM_NOUNS = ('ast', 'markdown')  # the nouns whose examples teach the flag form (BACK-2613, BACK-2614)
_CLAIM_FLAGS = {'--where': None, '--kind': 'kind', '--match': 'match', '--sort': 'sort', '--limit': 'limit'}


def _claim_uri(argv):
    """The URI query *argv* spells with flags (``ast PATH --where X`` or ``ast://PATH --where X``), so the claim
    check reads the flag form as it reads the query string; *argv*'s first word when a flag has no reading here."""
    if not argv:
        return ''
    head, rest = argv[0], list(argv[1:])
    if head in _CLAIM_NOUNS and rest and not rest[0].startswith('-'):
        head, rest = f'{head}://{rest[0]}', rest[1:]
    if '://' not in head or '?' in head:
        return head
    parts, i = [], 0
    while i < len(rest):
        flag, eq, value = rest[i].partition('=')
        step = 1 if eq else 2
        if not eq:
            if i + 1 >= len(rest):
                return head
            value = rest[i + 1]
        i += step
        if flag == '--format':
            continue
        if flag not in _CLAIM_FLAGS:
            return head
        parts.append(value if _CLAIM_FLAGS[flag] is None else f'{_CLAIM_FLAGS[flag]}={value}')
    return f"{head}?{'&'.join(parts)}" if parts else head


def _claim_violations(uri, payload, root):
    """Rows that contradict the query's own predicates, or None when it is not claim-checkable."""
    family = payload.get('type')
    fields = {'ast_query': _AST_FIELDS, 'markdown_query': {**_MARKDOWN_FIELDS, 'body-contains': 0}}
    if family not in fields or '?' not in uri:
        return None
    rows, problems, predicates, sort, limit = payload.get('results') or [], [], [], None, None
    for part in uri.split('?', 1)[1].split('&'):
        if part in _IGNORED_KEYS:
            continue
        match = _PREDICATE.match(part)
        if not match:
            return None  # a flag (?!topics, ?circular) this checker has no reading of
        key, op, value = match.groups()
        key = _CANONICAL_KEYS.get(family, {}).get(key, key)
        if key == 'sort' and value.lstrip('-') in _SORT_FIELDS:
            sort = value
        elif key == 'limit' and value.isdigit():
            limit = int(value)
        elif key in fields[family]:
            predicates.append((key, op, value))
        else:
            return None
    for row in rows:
        problems += [f"{row.get('name') or row.get('path')}: not {k}{o}{v}"
                     for k, o, v in predicates if not _row_matches(family, k, o, v, row, root)]
    if sort:  # rows without the field (a class has no complexity) come last either way
        keys = [row.get(_SORT_FIELDS[sort.lstrip('-')]) for row in rows]
        valued = [k for k in keys if k is not None]
        if keys != sorted(valued, reverse=sort.startswith('-')) + [None] * (len(keys) - len(valued)):
            problems.append(f'not in {sort} order: {keys}')
    if limit is not None and len(rows) > limit:
        problems.append(f'{len(rows)} rows past limit={limit}')
    return problems


def _assert_claim(harness, query, payload):
    problems = _claim_violations(_claim_uri(_argv(query)), payload, harness.root)
    assert not problems, f'{query}: output contradicts the query: {problems[:3]}'
    return problems is not None


@pytest.mark.parametrize('recipe', _recipes())
def test_recipe_runs_as_written(harness, recipe):
    payload = _assert_runs_as_written(harness, recipe['query'], recipe.get('output_type'))
    _assert_positive_claim(recipe['query'], payload)
    _assert_claim(harness, recipe['query'], payload)
    _assert_text_as_written(harness, recipe['query'])


# -- second source: every adapter's get_schema()['example_queries'] (BACK-1599) -------------
# Nothing executed these (~200): reveal://adapters/reveal.py get_element had been dead since it
# was written (BACK-1565). They are written in their own dialect, so the placeholders differ.

SCHEMA_PLACEHOLDERS = (
    ('/path/to/app.db', 'proj/app.db'),
    ('/path/to/file.xlsx', 'proj/data.xlsx'),
    ('/path/to/data.xlsx', 'proj/data.xlsx'),
    ('sqlite://./relative/path/data.db', 'sqlite://proj/app.db'),
    ('project/src/main.c', 'proj/app.py'),
    ('root=project', 'root=proj'),
    ('src/utils.py', 'proj/app.py'),
    ('src/main.py', 'proj/app.py'),
    ('src/core.py', 'proj/app.py'),
    ('src/app.py', 'proj/app.py'),
    ('src/models/', 'proj/tests/'),
    ('main.py', 'proj/app.py'),
    ('package.json', 'proj/data.json'),
    ('data.json', 'proj/data.json'),
    ('config.json', 'proj/data.json'),
    ('diff://app.py:backup/app.py', 'diff://proj/app.py:proj/app_old.py'),
    ('diff://app.py:git://app.py@HEAD~1', 'diff://proj/app.py:git://proj/app.py@HEAD~1'),
    ('diff://app.py:old.py/handle_request', 'diff://proj/app.py:proj/app_old.py/main'),
    ('markdown://sessions/', 'markdown://proj/'),
    ('markdown sessions/', 'markdown proj/'),
    ('patches://tests', 'patches://proj/tests'),
    ('patches tests', 'patches proj/tests'),
    ('./src', 'proj'),
    ('docs/', 'proj/'),
)
_PLACEHOLDER_RE = re.compile('|'.join(re.escape(p) for p, _ in SCHEMA_PLACEHOLDERS))
_PLACEHOLDER_MAP = dict(SCHEMA_PLACEHOLDERS)

# Examples that name content no shared fixture has (a host, a ref, a sheet, an env var, a JSON
# key). Their syntax is not checked here; a fixture that grew the content would be.
SCHEMA_UNRUNNABLE = (
    'diff://git://app.py@main', 'git://.@abc1234', 'git://.@main',
    'git://src/app.py@v1.0', 'load_config', 'sheet=Sales',
    'json://data.json/users', 'json://package.json/', 'format=dot',
)
# Also needs a live host / package / session beyond the recipe list's schemes.
SCHEMA_SKIP_SCHEMES = NEEDS_HOST + NEEDS_SESSION
# Run exactly as written by a gate step: test.yml's "Reveal self-validation" (ubuntu, 3.12) and
# ci-local.sh. Here it was ~50 s in one worker, twice (this test and the hint harvest, which
# skips marked examples); its output prints no next-step hints (BACK-2144).
SCHEMA_GATE_STEPS = ('reveal:// --check',)

# uri -> task naming why it fails today. Strict xfail: fixing one fails the run until deleted.
SCHEMA_KNOWN_VIOLATIONS: dict = {}


def _schema_examples():
    from reveal.adapters.base import get_adapter_class, list_supported_schemes
    params = []
    for scheme in sorted(list_supported_schemes()):
        if refused_noun_row(scheme) is not None:
            continue  # help refuses the scheme's pages, so it publishes no example (BACK-2937)
        # A retiring scheme's page and examples answer, with its note, only until the cut.
        retiring = [pytest.mark.until_cut] if f'scheme:{scheme}' in RETIREMENTS else []
        schema = get_adapter_class(scheme).get_schema() or {}
        for example in schema.get('example_queries', []):
            uri = _example_command(example)
            marks = list(retiring)
            if any(uri.startswith(s) for s in SCHEMA_SKIP_SCHEMES):
                marks.append(pytest.mark.skip(reason='needs a live host or recorded session'))
            elif any(u in uri for u in SCHEMA_UNRUNNABLE):
                marks.append(pytest.mark.skip(reason='names content the fixture does not have'))
            elif uri in SCHEMA_GATE_STEPS:
                marks.append(pytest.mark.skip(reason='run as written by the self-validation gate step'))
            elif uri in SCHEMA_KNOWN_VIOLATIONS:
                marks.append(pytest.mark.xfail(
                    strict=True, reason=f'{SCHEMA_KNOWN_VIOLATIONS[uri]}: known violation'))
            params.append(pytest.param(example, marks=marks, id=f'{scheme}:{uri}'))
    return params


def _example_command(example):
    """An example query as run: its bare URI, then the flags it takes (git's ``flags``, BACK-2616)."""
    return ' '.join(filter(None, (example['uri'], example.get('flags'))))


def _schema_query(uri):
    """One pass, so a replacement is never itself replaced (data.json -> proj/data.json)."""
    uri = _PLACEHOLDER_RE.sub(lambda m: _PLACEHOLDER_MAP[m.group(0)], uri)
    return uri.replace('://src', '://proj')


@pytest.mark.parametrize('example', _schema_examples())
def test_schema_example_runs_as_written(harness, example):
    query = _schema_query(_example_command(example))
    retired = RETIREMENTS.get(f"scheme:{query.partition('://')[0]}")
    note = f'note: {retired.text}' if retired is not None and retired.stage == 'note' else None
    _assert_claim(harness, query, _assert_runs_as_written(harness, query, example.get('output_type'), note))


# -- third source: help://fields examples (FIELD_SELECTION_GUIDE.md, BACK-1607) -------------
# The guide's --fields examples answered `{}` (git://) and `results: [{}, ...]` (ast://), and
# named stats:// fields that don't exist; nothing ran them. Each one-line `--format=json`
# example runs here and must select something: no `matched no field` note (stderr), no
# empty answer, no list of empty objects.

# A syntax template, content the fixture doesn't have, or a shell variable set in a loop.
GUIDE_UNRUNNABLE = ('<uri>', 'users.json', '$')


def _guide_field_examples():
    from pathlib import Path

    import reveal
    guide = Path(reveal.__file__).parent / 'docs' / 'guides' / 'FIELD_SELECTION_GUIDE.md'
    commands = []
    for block in re.findall(r'```bash\n(.*?)```', guide.read_text(encoding='utf-8'), re.S):
        for line in block.replace('\\\n', ' ').splitlines():
            line = ' '.join(line.split())
            if line.startswith('reveal ') and '--fields' in line and '--format=json' in line:
                commands.append(line)
    params = []
    for command in dict.fromkeys(commands):
        marks = []
        if any(scheme in command for scheme in NEEDS_HOST):
            marks.append(pytest.mark.skip(reason='needs a live host'))
        elif any(token in command for token in GUIDE_UNRUNNABLE):
            marks.append(pytest.mark.skip(reason='names content the fixture does not have'))
        params.append(pytest.param(command, marks=marks, id=command))
    return params


@pytest.mark.parametrize('command', _guide_field_examples())
def test_guide_field_example_selects_something(harness, command):
    query = _schema_query(command)
    _assert_runs_as_written(harness, query, None)
    argv = _argv(query)
    _, out, _, _ = harness.run_subcommand(argv[0], *argv[1:], '--format', 'json')
    envelope = {'contract_version', 'type', 'source', 'source_type', 'meta'}
    payload = {k: v for k, v in json.loads(out).items() if k not in envelope}
    assert payload, f"{command}: selected nothing"
    for key, value in payload.items():
        assert not (isinstance(value, list) and value and all(item == {} for item in value)), (
            f"{command}: {key} is a list of empty objects")


def test_guide_field_examples_are_enumerated_and_mostly_run():
    params = _guide_field_examples()
    runnable = [p for p in params if not any(m.name == 'skip' for m in p.marks)]
    assert len(params) >= 12 and len(runnable) >= 8, (len(params), len(runnable))


def test_the_recipe_gate_bites(harness):
    """Positive control: each check sees the drift it is for, so a clean run is not a check
    that can't fail -- an ignored flag/key in JSON warnings, text stderr, and a
    type the recipe would misname."""
    # An ignored flag needs an undeclared adapter: after a declared noun's URI a flag it does not take exits 2
    # (BACK-2673), which the gate's exit check catches instead.
    _, out, err, _ = harness.run_subcommand('reveal://', '--expiring-within', '30', '--format', 'json')  # env:// is declared
    warnings = [w for w in json.loads(out)['meta']['warnings'] if w['type'] == 'unused_flag']
    assert [(w['code'], w['fields']) for w in warnings] == [('unused_flag', ['--expiring-within'])]
    assert '--expiring-within' not in err
    with pytest.raises(AssertionError, match='meta.warnings'):
        _assert_runs_as_written(harness, 'reveal reveal:// --expiring-within 30', 'reveal_structure')
    # limit (canonical since BACK-2620) caps only the ranking: elsewhere it is refused (BACK-2656), which fails a recipe.
    code, _, err, _ = harness.run_subcommand('imports', 'proj', '--limit', '1', '--format', 'json')
    assert code == 2 and "control 'limit' is not read by this answer" in err
    with pytest.raises(AssertionError, match='stderr|exit 2'):
        _assert_runs_as_written(harness, 'reveal imports proj --limit 1', None)
    with pytest.raises(AssertionError, match='meta.warnings'):
        _assert_runs_as_written(harness, 'reveal ast proj --where no_such_key=1', 'ast_query')
    with pytest.raises(AssertionError, match='text stderr'):
        _assert_text_as_written(harness, 'reveal reveal:// --expiring-within 30')
    with pytest.raises(AssertionError, match='the recipe says'):
        _assert_runs_as_written(harness, 'reveal ast proj', 'contracts')
    _assert_runs_as_written(harness, 'reveal ast proj --kind function', 'ast_query')
    _, out, _, _ = harness.run_subcommand('ast', 'proj', '--where', 'no_such_key=1', '--format', 'json')
    payload = json.loads(out)
    # one type (note #15); the flag spelling carries no note
    assert [w['type'] for w in payload['meta']['warnings']] == ['unknown_filter_field']
    assert payload['type'] == 'ast_query' != 'contracts'


@pytest.mark.until_cut
def test_the_recipe_gate_reads_a_retired_spelling_note(harness):
    """While retired spellings answer, a recipe that teaches one passes every other check: its note rides in the JSON
    answer, not on stderr, so the gate reads it there (BACK-2654); a URI request's own note does not fail a recipe."""
    # (A per-key note a request note covers is said once, as that note; a standalone legacy operation keeps its own.)
    with pytest.raises(AssertionError, match='teaches a retired spelling'):
        _assert_runs_as_written(harness, "reveal 'metrics://proj?top=3&hotspots=true'", 'stats_hotspots')
    _assert_runs_as_written(harness, "reveal 'ast://proj?kind=function'", 'ast_query')
    _, out, _, _ = harness.run_subcommand('ast://proj?no_such_key=1', '--format', 'json')
    payload = json.loads(out)
    # one type (note #15), besides the URI request's own note (BACK-2716)
    assert [w['type'] for w in payload['meta']['warnings'] if w['type'] != 'retired_spelling'] == ['unknown_filter_field']
    assert payload['type'] == 'ast_query' != 'contracts'


@pytest.mark.expects_refusal
def test_at_the_cut_a_recipe_with_a_retired_spelling_fails_the_gate(harness, monkeypatch):
    """At the cut the retired spelling is refused, so the gate fails the recipe on its exit and stderr instead."""
    from dataclasses import replace
    for key in ('param:metrics.top', 'param:metrics.hotspots'):
        monkeypatch.setitem(RETIREMENTS, key, replace(RETIREMENTS[key], stage='error'))
    code, out, _, _ = harness.run_subcommand('metrics', 'proj', '--top', '3', '--hotspots', '--format', 'json')
    refusal = json.loads(out)
    assert code == 2 and [e['code'] for e in refusal['meta']['errors']] == ['invalid_request']
    assert 'is deprecated' in refusal['error'] and '--view hotspots' in refusal['error']
    with pytest.raises(AssertionError, match='stderr|exit 2'):
        _assert_runs_as_written(harness, 'reveal metrics proj --top 3 --hotspots', 'metrics_summary')


def test_every_task_has_a_recipe_that_runs():
    """The skips can't swallow a whole task: each task keeps at least one recipe that runs."""
    runnable = {task for task, group in _EXAMPLE_RECIPES.items()
                for r in group['recipes']
                if not any(s in r['query'] for s in NEEDS_HOST + NEEDS_SESSION)}
    skipped_whole = set(_EXAMPLE_RECIPES) - runnable
    assert skipped_whole <= {'infrastructure', 'sessions', 'history'}, skipped_whole


def test_schema_examples_are_enumerated_and_mostly_run():
    """A positive control for the second source: an empty enumeration would pass vacuously."""
    params = _schema_examples()
    runnable = [p for p in params if not any(m.name == 'skip' for m in p.marks)]
    assert len(params) > 150 and len(runnable) > 100, (len(params), len(runnable))


def test_filter_claims_are_checked_and_the_check_bites(harness):
    """The claim check covers the filter recipes (not vacuous) and catches a row, an order or a
    count that contradicts the query; flags it has no reading of are left unchecked."""
    params = [p for p in _recipes() + _schema_examples() if not p.marks]
    checked = [p for p in params if _claim_violations(
        _claim_uri(_argv(p.values[0].get('query') or _schema_query(p.values[0]['uri']))),
        {'type': p.values[0].get('output_type'), 'results': []}, None) is not None]
    assert len(checked) >= 20, len(checked)
    assert _claim_violations('markdown://proj/?!topics', {'type': 'markdown_query'}, None) is None
    rows = [{'name': 'big', 'category': 'functions', 'complexity': 20, 'line_count': 9},
            {'name': 'small', 'category': 'functions', 'complexity': 3, 'line_count': 90}]
    ast = {'type': 'ast_query', 'results': rows}
    assert _claim_violations('ast://proj?complexity>15', ast, None) == ['small: not complexity>15']
    assert _claim_violations('ast://proj?type=class', ast, None) == [
        'big: not type=class', 'small: not type=class']
    assert _claim_violations('ast://proj?sort=-lines&limit=1', ast, None) == [
        'not in -lines order: [9, 90]', '2 rows past limit=1']
    assert _claim_violations('ast://proj?name~=^b&type=function', ast, None) == ['small: not name~=^b']
    assert _claim_violations('ast://proj?lines=9..50', ast, None) == ['small: not lines=9..50']
    nulls = {'type': 'ast_query', 'results': [{'name': 'C'}, *rows]}
    assert _claim_violations('ast://proj?sort=-complexity', nulls, None) == [
        'not in -complexity order: [None, 20, 3]']
    doc = {'type': 'markdown_query', 'results': [{'path': 'proj/README.md'}, {'path': 'proj/auth.md'}]}
    # The flag form is the same claim (BACK-2613).
    assert _claim_violations(_claim_uri(['ast', 'proj', '--where', 'complexity>15', '--format', 'json']), ast,
                             None) == ['small: not complexity>15']
    assert _claim_violations(_claim_uri(['ast://proj', '--kind', 'class']), ast, None) == [
        'big: not type=class', 'small: not type=class']
    assert _claim_violations(_claim_uri(['ast', 'proj', '--sort=-lines', '--limit', '1']), ast, None) == [
        'not in -lines order: [9, 90]', '2 rows past limit=1']
    assert _claim_uri(['ast', 'proj', '--view', 'dict-heatmap']) == 'ast://proj'
    assert _claim_violations('markdown://proj/?body-contains=nginx', doc, harness.root) == [
        'proj/auth.md: not body-contains=nginx']


def test_pipeline_and_positive_claim_guards_bite(harness):
    assert _pipeline("reveal 'ast://src?complexity>10' | grep query") == [
        ['reveal', 'ast://src?complexity>10'], ['grep', 'query']]
    with pytest.raises(AssertionError, match='pipeline matched nothing'):
        _assert_text_as_written(harness, "reveal env:// --format=grep | grep '^ENV_RECIPE_IMPOSSIBLE'" )
    with pytest.raises(AssertionError, match='positive fixture matched nothing'):
        _assert_positive_claim('negative control', {'type': 'ast_query', 'results': []})


# Fourth source: enumerate AGENT_HELP and guides, beginning with discovery commands.
# Target-specific commands remain visible skips until their named fixtures are added. The extractor itself lives in
# scripts/doc_examples.py, shared with the guide-migration script (BACK-2726).
DISCOVERY_FLAGS = {'--adapters', '--languages', '--discover', '--agent-help', '--help',
                   '--help-all', '--profiles', '--language-info', '--capabilities', '--explain-file'}


# Whole sources whose every command runs, like guides/*.md and adapters/*.md. QUICK_START and
# WHY_REVEAL are the first pages a new user reads; run unqualified, 5 of their 34 commands failed
# (BACK-1365). The adapter guides came next: 82 of ~500 failed, and each was a harness read, a fixture
# name or a tutorial example (BACK-2518). The README and its embedded Markdown table last: 1 of its 12
# newly run commands failed, a fixture name; INDEX.md has no fenced commands today (BACK-1365).
# A source's embedded Markdown commands run when the source does.
RUN_SOURCES = frozenset({'AGENT_HELP.md', 'QUICK_START.md', 'WHY_REVEAL.md', '../../README.md', 'INDEX.md'})


# Commands a guide prints on purpose to teach something other than a working call: a made-up
# adapter in the how-to-write-one tutorial, a limitation, an anti-pattern. Key: the words after
# `reveal`, exactly as written (BACK-2518).
TUTORIAL_COMMANDS = {
    'README.md --frontmatter': 'shows the text-mode note that frontmatter data needs --format json',
    'README.md --frontmatter --code': 'shows the text-mode note that frontmatter data needs --format json',
    'git . --limit 10000':'the guide\'s own bad example (scan everything, filter later)',
    'claude://session/infernal-earth-0118/message/334': 'index into a long real session; the fixture has 8',
    'project:// --check --select P001,P002': 'rule codes of the tutorial\'s made-up project adapter',
}
TUTORIAL_PREFIXES = ('mything://', 'help://mything')


# Exact source-command identities whose answers a dedicated navigation fixture asserts (BACK-2444);
# the named fixture skips them. A source not in RUN_SOURCES runs only the identities listed here.
DOC_SOURCE_COHORT = {
    ('../../README.md', 'reveal overview .'),
    ('../../README.md', 'reveal markdown docs/ --match retry'),
    ('adapters/OVERVIEW_ADAPTER_GUIDE.md', 'reveal overview . --limit 0'),
    ('adapters/IMPORTS_ADAPTER_GUIDE.md', 'reveal imports src'),
}


# Named fixtures execute these examples; dedicated answer controls qualify the README Calls cohort.
DOC_NAMED_SOURCE_COHORT = {
    ('adapters/CALLS_ADAPTER_GUIDE.md',
     'reveal calls src/ --callees validate_item --depth 2 --detail full'),
    ('../../README.md', 'reveal calls src/ --callers main'),
    ('../../README.md', 'reveal calls src/ --callees main --depth 2 --detail full'),
}


def _source_cohort_reason(source, tokens):
    base = source.removesuffix('#embedded-md')
    if base in RUN_SOURCES or base.startswith(('guides/', 'adapters/')):
        return None
    if base != source:  # an embedded copy never borrows a shell example's qualification
        return f'embedded Markdown not yet qualified: {source} (BACK-1365)'
    if (source, shlex.join(tokens)) in DOC_SOURCE_COHORT | DOC_NAMED_SOURCE_COHORT:
        return None
    return f'source cohort not yet qualified: {source} (BACK-1365)'


def _documented_command_identities(docs=None):
    """Presence inventory also includes inline table examples, qualified separately.

    The executable shell/embedded collector keeps its provenance and does not
    interpret placeholder prose such as FILE FUNCTION as runnable commands.
    """
    import reveal
    from pathlib import Path
    identities = {(name, shlex.join(tokens)) for name, _, tokens, _ in _documented_commands(docs)}
    docs = docs or Path(reveal.__file__).parent / 'docs'
    for name, source in _documented_sources(docs):
        text = re.sub(r'^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$', '',
                      source.read_text(encoding='utf-8'), flags=re.M | re.S)
        for command in re.findall(r'(?<!`)`(reveal [^`\n]+)`(?!`)', text):
            for _line, tokens in _shell_reveal_commands(command):
                identities.add((name, shlex.join(tokens)))
    return identities


def _is_discovery(tokens):
    return tokens[1].startswith('help://') or tokens[1] in DISCOVERY_FLAGS


def _documentation_commands():
    params = []
    for source, line, tokens, _ in _documented_commands():
        if not _is_discovery(tokens):
            continue
        query = shlex.join(tokens)
        reason = _source_cohort_reason(source, tokens)
        marks = [pytest.mark.skip(reason=reason)] if reason else []
        for key, value in (('<topic>', 'ast'), ('<adapter>', 'ast'), ('<task>', 'codebase'),
                           ('<lang>', 'python'), ('<file>', 'proj/app.py')):
            query = query.replace(key, value)
        if ' '.join(tokens[1:]).startswith(TUTORIAL_PREFIXES):
            marks.append(pytest.mark.skip(reason='tutorial example: a made-up adapter (BACK-2518)'))
        if any(token in query for token in ('<', '$', '|')):
            marks.append(pytest.mark.skip(reason='discovery template needs explicit shell/content fixture'))
        params.append(pytest.param(query, marks=marks, id=f'{source}:{len(params)}:{line.strip()}'))
    return params


@pytest.mark.parametrize('command', _documentation_commands())
def test_documentation_discovery_runs_as_written(harness, command):
    _assert_text_as_written(harness, command)


def test_documentation_command_inventory_is_not_vacuous():
    params = _documentation_commands()
    runnable = [p for p in params if not any(m.name == 'skip' for m in p.marks)]
    assert len(params) > 40 and len(runnable) > 40


# Fifth source: the target-specific commands (`reveal src/processor.py process_batch --varflow
# results`, `reveal 'git://.?author=John'`) run literally in tests/doc_command_fixture.py, a
# tree built under the names the docs use. A command runs only when every path, ref and
# session it names exists there; the rest stay skips that say what they need.

SUBCOMMANDS = frozenset(COMMANDS)
# Path-less schemes: their target is the environment, reveal itself or the recorded homes.
PATHLESS_SCHEMES = ('env://', 'reveal://', 'adapter://', 'help://', 'claude://', 'codex://')
SHELL_OPERATORS = {'>', '>>', '||', '&&', ';', '2>/dev/null', '2>&1'}
_URI = re.compile(r'^([a-z]+)://(.*)$')
# A ref as the docs write it: a branch, a tag, HEAD~N, or a commit hash.
_REF_PARAM = re.compile(r'(?:^|&)(?:ref|since|hash|ignore)=([^&]+)')
# Two docs give one name two incompatible shapes; the fixture can hold only one of them.

FIXTURE_CONFLICTS = {
    'data.json/users': 'data.json is a root array here, for the ?filter examples',
    'data.json/products': 'data.json is a root array here, for the ?filter examples',
    'data.json/orders': 'data.json is a root array here, for the ?filter examples',
    'data.json/scores': 'data.json is a root array here, for the ?filter examples',
    'data.json/teams': 'data.json is a root array here, for the ?filter examples',
    'data.json/api': 'data.json is a root array here, for the ?filter examples',
    'users.json/data/users': 'users.json is a root array here, for the ?filter examples',
    'src/processor.py MyClass.process_batch': 'a method of the same name makes the bare '
                                              'process_batch the docs use 11 times ambiguous',
}


def _fixture_names():
    from doc_command_fixture import BRANCHES, GIT_COMMITS, TAGS, binary_paths, named_paths
    refs = {'HEAD', *BRANCHES, *TAGS} | {f'HEAD~{n}' for n in range(1, GIT_COMMITS)}
    return named_paths() | binary_paths(), refs


def _missing_path(path, paths):
    path = path.removeprefix('./')
    path = path.rstrip('/') or '.'
    return None if path in paths else path


def _missing_in_uri(uri, paths, refs):
    """The first path or ref a URI names that the fixture lacks, else None."""
    scheme, rest = _URI.match(uri).groups()
    resource, _, query = rest.partition('?')
    missing = [r for r in _REF_PARAM.findall(query)
               if r not in refs and r != 'off' and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', r)]
    if missing:
        return f'ref {missing[0]}'
    if scheme == 'diff':
        for side in re.split(r':(?!//)', resource):
            found = _missing_in_uri(side if _URI.match(side) else f'file://{side}', paths, refs)
            if found:
                return found
        return None
    if scheme == 'git':
        if '@' in resource:
            resource, ref = resource.split('@', 1)
            if ref not in refs:
                return f'ref {ref}'
        if uri.startswith('git://') and '/' in resource and resource.split('/')[0] in refs:
            resource = resource.split('/', 1)[1]  # git://HEAD~1/src/ inside diff://
    if scheme == 'calls' and ':' in resource:
        resource = resource.split(':', 1)[0]
    if scheme in ('json', 'sqlite', 'xlsx'):  # file, then a path inside it
        parts = resource.removeprefix('./').split('/')
        for n in range(len(parts), 0, -1):
            if '/'.join(parts[:n]) in paths:
                return None
    return _missing_path(resource or '.', paths)


# A <word> in a documented command is a template slot, except calls' own name for a file's top-level scope, which the
# command spells literally (`reveal calls src --callees '<module>'`, BACK-2814).
TEMPLATE_SLOT = re.compile(r'<(?!module>)[A-Za-z_-]+>')


def _named_fixture_skip(tokens, fixture_names=None):
    """Why a target-specific documented command cannot run in the named fixture, else None."""
    stages, stage = [[]], tokens
    for token in tokens:
        if token == '|':
            stages.append([])
        else:
            stages[-1].append(token)
    stage = stages[0]
    tools = sorted({s[0] for s in stages[1:] if s and s[0] != 'grep'})
    if tools:
        return f'pipes into {", ".join(tools)}: needs that tool and its expected output'
    if SHELL_OPERATORS & set(stage) or any(t.startswith(('>', '$')) or '$' in t for t in stage):
        return 'shell redirection, operator or variable'
    if any(TEMPLATE_SLOT.search(t) for t in stage):
        return '<placeholder> template'
    if any(scheme in t for t in stage for scheme in NEEDS_HOST) or any(
            t.endswith('.conf') or t.startswith(('/etc/', '@')) for t in stage):
        return 'needs a live host or server files'
    if '://' not in stage[1] and re.search(r'[*?]', stage[1]):
        return 'an unquoted glob the shell expands'
    shown = ' '.join(stage[1:])
    if shown in TUTORIAL_COMMANDS or shown.startswith(TUTORIAL_PREFIXES):
        return f'tutorial example: {TUTORIAL_COMMANDS.get(shown, "a made-up adapter")}'
    conflict = next((why for key, why in FIXTURE_CONFLICTS.items() if key in ' '.join(stage)), None)
    if conflict:
        return f'fixture conflict: {conflict}'
    if stage[1] == 'offline':
        return 'downloads grammars or prepares the installed environment'
    if stage[1] in ('dev', 'scaffold') and len(stage) > 2 and stage[2] != 'inspect-config':
        return 'writes generated files into the tree'
    paths, refs = _fixture_names() if fixture_names is None else fixture_names
    if stage[1] in SUBCOMMANDS:
        # reveal diff LEFT RIGHT names two targets, one per side (BACK-2214); every other subcommand one.
        args = [t for t in stage[2:4 if stage[1] == 'diff' else 3] if not t.startswith('-')]
        targets = []
        for arg in args or ['.']:
            if '..' in arg and stage[1] == 'review':
                bad = [r for r in arg.split('..') if r not in refs]
                if bad:
                    return f'names ref {bad[0]}, which the named fixture lacks'
            elif stage[1] == 'calls' and not _URI.match(arg) and ':' in arg and '/' not in arg.rpartition(':')[2]:
                targets.append(arg.rpartition(':')[0])  # the PATH:NAME shorthand names PATH (calls' resource_path)
            elif _URI.match(arg) or stage[1] not in ('dev', 'scaffold'):
                targets.append(arg)
        for flag in ('--against', '--since'):
            if flag in stage and stage[stage.index(flag) + 1] not in refs:
                return f'names ref {stage[stage.index(flag) + 1]}, which the named fixture lacks'
        if stage[1] == 'patches' and '--test-paths' in stage:
            for root in stage[stage.index('--test-paths') + 1:]:
                if root.startswith('-'):
                    break
                targets.append(root)
        if stage[1] == 'calls' and '--callees' in stage:
            from reveal.adapters.calls.index import _split_root
            file_filter, _ = _split_root(stage[stage.index('--callees') + 1])
            if file_filter:
                targets.append(file_filter)
        if '--from' in stage and ':' in stage[stage.index('--from') + 1]:
            targets.append(stage[stage.index('--from') + 1].split(':', 1)[0])
    elif stage[1].startswith('-'):
        targets = [t for t in stage[2:] if not t.startswith('-') and ('/' in t or re.search(r'\.\w+$', t))]
    else:
        targets = [stage[1]]
    if '--ref' in stage[:-1] and stage[stage.index('--ref') + 1] not in refs:  # git's --ref names a ref (BACK-2616)
        return f'names ref {stage[stage.index("--ref") + 1]}, which the named fixture lacks'
    for target in targets:
        if target.startswith(PATHLESS_SCHEMES):
            continue
        found = _missing_in_uri(target, paths, refs) if _URI.match(target) else _missing_path(target, paths)
        if found:
            return f'names {found}, which the named fixture lacks'
    return None


def _named_fixture_commands(docs=None):
    """Each distinct target-specific command once, under the first doc that shows it."""
    seen = {}
    for source, line, tokens, failing in _documented_commands(docs):
        if not _is_discovery(tokens):
            seen.setdefault(shlex.join(tokens), (source, tokens, failing))
    fixture_names = _fixture_names()
    params = []
    for query, (source, tokens, failing) in seen.items():
        reason = ('the doc shows it failing' if failing else
                  'run as written by the self-validation gate step'
                  if ' '.join(tokens[1:]) in SCHEMA_GATE_STEPS else
                  'qualified in dedicated navigation fixture (BACK-2444)'
                  if (source, query) in DOC_SOURCE_COHORT else
                  _source_cohort_reason(source, tokens) or _named_fixture_skip(tokens, fixture_names))
        marks = [pytest.mark.skip(reason=f'named fixture: {reason}')] if reason else []
        if query in NAMED_KNOWN_VIOLATIONS:
            marks.append(pytest.mark.xfail(strict=True, reason=NAMED_KNOWN_VIOLATIONS[query]))
        params.append(pytest.param(query, marks=marks, id=f'{source}:{query}'))
    return params


# command -> task naming why it fails today. Strict xfail: a fix fails the run until deleted.
# Untracked entries name the defect; the manager files them (wave1-c-docgate report).
NAMED_KNOWN_VIOLATIONS: dict = {}


@pytest.fixture(scope='module')
def named_harness(tmp_path_factory):
    from doc_command_fixture import CLAUDE_SESSIONS, FailedBuild, build_doc_command_tree, build_session_extras
    try:
        root = build_doc_command_tree(tmp_path_factory.mktemp('doc_commands'))
    except RuntimeError as exc:  # git's own message; one failure, not a replay per test (BACK-2133)
        yield FailedBuild(exc)
        return
    build_claude_home(root / 'home', extra_sessions=CLAUDE_SESSIONS)
    build_codex_home(root / 'home')
    build_session_extras(root / 'home')
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv('DATABASE_URL', 'postgres://fixture')  # env://DATABASE_URL
        mp.setenv('VIRTUAL_ENV', '/fixture/venv')  # env://VIRTUAL_ENV
        # env://PYTHONPATH: append, never replace -- a worktree run puts its checkout there.
        mp.setenv('PYTHONPATH', os.pathsep.join(filter(None, (os.environ.get('PYTHONPATH'),
                                                                '/fixture/pythonpath'))))
        yield _Harness(root)


@pytest.mark.parametrize('command', _named_fixture_commands())
def test_documentation_command_runs_in_named_fixture(named_harness, command):
    _assert_text_as_written(named_harness, command, literal=True)
    argv = _pipeline(command)[0][1:]
    claim = _claim_uri(argv)
    flag_form = claim != argv[0] and '?' in claim  # an ast request spelled with flags (BACK-2613)
    if flag_form or (len(argv) == 1 and argv[0].startswith(('ast://', 'markdown://'))):  # rows as the request has them
        typed = [w for i, w in enumerate(argv)
                 if not w.startswith('--format') and not (i and argv[i - 1] == '--format')]
        _, out, _, _ = named_harness.run_subcommand(*typed, '--format', 'json')
        problems = _claim_violations(claim, json.loads(out), named_harness.root)
        assert not problems, f'{command}: output contradicts the query: {problems[:3]}'


def test_named_fixture_inventory_runs_most_and_says_why_it_skips_the_rest():
    """The skips can't grow silently: most target commands run, and every skip names its need."""
    params = _named_fixture_commands()
    skipped = [p for p in params if any(m.name == 'skip' for m in p.marks)]
    # BACK-2195 stopped teaching ?uncalled: 6 fewer commands (1222 to 1216), 4 of them runnable (901 to 897 run).
    assert len(params) > 1100 and len(params) - len(skipped) > 890, (len(params), len(skipped))
    assert all(m.kwargs['reason'].startswith('named fixture: ')
               for p in skipped for m in p.marks if m.name == 'skip')


def test_named_fixture_gate_bites(named_harness, tmp_path):
    """Negative control: a documented command naming an element, flag or path the code doesn't
    have fails the gate; one the doc marks as failing, or one naming a path the fixture lacks,
    is a disclosed skip; a correct one passes."""
    (tmp_path / 'guides').mkdir()
    (tmp_path / 'AGENT_HELP.md').write_text(
        '```bash\nreveal app.py process_batch\nreveal app.py no_such_element\n'
        'reveal app.py process_batch --no-such-flag\nreveal app.py ghost  # not valid\n'
        'reveal nosuch/app.py main\n```\n', encoding='utf-8')
    params = {p.values[0]: p.marks for p in _named_fixture_commands(tmp_path)}
    assert [m.kwargs['reason'] for m in params['reveal app.py ghost']] == ['named fixture: the doc shows it failing']
    assert [m.kwargs['reason'] for m in params['reveal nosuch/app.py main']] == [
        'named fixture: names nosuch/app.py, which the named fixture lacks']
    _assert_text_as_written(named_harness, 'reveal app.py process_batch', literal=True)
    for broken in ('reveal app.py no_such_element', 'reveal app.py process_batch --no-such-flag'):
        assert not params[broken]
        with pytest.raises(AssertionError):
            _assert_text_as_written(named_harness, broken, literal=True)


def test_multiline_documentation_collector():
    commands = list(_shell_reveal_commands("reveal 'ast://src' | jq '[.results[] |\n {name}]'\n"))
    assert len(commands) == 1
    assert commands[0][1][-1] == '[.results[] |\n {name}]'
    with pytest.raises(AssertionError, match='Unterminated'):
        list(_shell_reveal_commands("reveal 'ast://unterminated"))


# A next-step block header; the commands follow on the next lines (BACK-1611 item 8).
_HINT_HEADER = re.compile(r'\s*(Next [Ss]teps|Next Commands|Next:|💡 Try:)')
_HINT_COMMAND = re.compile(r'^(?:Next:|💡 Try:)?\s*(reveal\s+\S.*?)(?:\s{2,}#.*)?$')


def _hint_commands(text):
    """`reveal ...` commands printed under next-step headers, comments and templates dropped."""
    lines = text.splitlines()
    found = []
    for i, line in enumerate(lines):
        if _HINT_HEADER.match(line):
            for candidate in lines[i:i + 6]:
                match = _HINT_COMMAND.match(candidate.strip())
                if match and '<' not in match.group(1):  # <table> and friends are templates
                    found.append(match.group(1))
    return list(dict.fromkeys(found))


def test_hint_extraction_keeps_commands_and_drops_templates_and_comments():
    text = ("Next steps\n  reveal check proj                  # Run quality rules\n"
            "  reveal 'imports://proj?circular'\n  reveal sqlite://x/<table>\nNext: reveal stats://p  # c\n")
    assert _hint_commands(text) == ["reveal check proj", "reveal 'imports://proj?circular'",
                                    'reveal stats://p']


def test_next_step_hints_in_recipe_output_run(harness):
    """The commands reveal itself suggests after a recipe's output run: no error line, no
    no-effect note, no crash. Exit 1 is a findings exit (check, deps, hotspots)."""
    hints = {}
    for param in _recipes() + _schema_examples():
        if param.marks:
            continue
        query = param.values[0].get('query') or _schema_query(param.values[0]['uri'])
        argv = _argv(query)
        _, out, _, _ = harness.run_subcommand(argv[0], *argv[1:])
        for command in _hint_commands(out):
            hints.setdefault(command, query)
    assert len(hints) >= 8, f'the inventory went vacuous: {sorted(hints)}'
    failures = []
    for command, source in sorted(hints.items()):
        argv = shlex.split(command)[1:]
        code, _, err, _ = harness.run_subcommand(argv[0], *argv[1:])
        problems = [line for line in err.splitlines()
                    if PROBLEM_LINE.search(line) and not any(n in line for n in ENVIRONMENT_NOISE)]
        if code not in (0, 1) or problems:
            failures.append(f'{command} (hinted after {source}): exit {code} {problems[:1]}')
    assert not failures, failures



@pytest.mark.parametrize('noun,kind,field', [
    ('imports', 'module_importers', 'importers'),
    ('markdown', 'markdown_backlinks', 'linked_by'),
    ('contracts', 'contracts', 'abcs'),
])
def test_agent_help_routing_rows_execute(named_harness, noun, kind, field):
    """The shipped screen's entry for a relation noun answers positively, as written (BACK-2640; the screen is
    generated from each noun's COMMANDS starter since BACK-1055, which names the named fixture's paths)."""
    code, screen, err, _ = named_harness.run_subcommand('--agent-help')
    assert code == 0 and not err
    assert len(screen.splitlines()) <= 150
    command = next(re.split(r'\s{2,}', line.strip())[0] for line in screen.splitlines()
                   if line.startswith(f'  reveal {noun} '))
    _assert_text_as_written(named_harness, command, literal=True)
    code, out, err, _ = named_harness.run_subcommand(*shlex.split(command)[1:], '--format', 'json')
    payload = json.loads(out)
    assert code == 0 and payload.get('type') == kind, (command, code, payload.get('type'), err)
    assert payload[field], f'{command}: route failed to return a positive answer'


DOC_URI_BASELINE = Path(__file__).resolve().parent.parent / '.github' / 'doc_uri_requests_baseline.json'


def test_doc_uri_requests_only_fall():
    """Documentation that teaches a retiring URI request may only shrink (BACK-2716, BACK-2713, BACK-2071): lower the
    baseline in the commit that migrates a doc (`REVEAL_WRITE_DOC_URI_BASELINE=1`)."""
    count = len(_documented_uri_requests())
    if os.environ.get('REVEAL_WRITE_DOC_URI_BASELINE'):
        DOC_URI_BASELINE.write_text(json.dumps({'count': count}) + '\n', encoding='utf-8')
    baseline = json.loads(DOC_URI_BASELINE.read_text(encoding='utf-8'))['count']
    assert count <= baseline, f'{count} documented commands teach a retiring URI request, baseline {baseline}'
