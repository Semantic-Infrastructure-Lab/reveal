"""Output contract harness (BACK-1513): every noun, one fixture tree, invariants checked on the answer.

Every request is a command line run through ``main`` from the fixture root, what a user types: ``reveal ast proj``,
``reveal git://proj/app.py --view history`` (a resource stays a URI word that takes flags). That reaches the typed
command-line checks a direct router call never sees (BACK-2966). The table is written by hand and checked complete
against the registries: ``test_every_registered_adapter_is_covered`` fails until a new adapter has a
``FIXTURE_REQUESTS`` row (or a ``NOT_RUNNABLE`` reason), and ``test_every_subcommand_is_covered`` until a new
subcommand has one (or a ``NOT_A_QUERY`` reason). Nouns and subcommands with a ``scheme:``/``subcommand:`` RETIREMENTS
row are left out, a set derived from those rows; each retired twin's coverage moved to the view that replaces it
(``RETIRED_TWIN_ROWS``), so it did not vanish. Every request in the table answers (exit 0, no error), asserted once
for the whole table by ``test_every_fixture_request_answers``, so an invariant checked on an error envelope cannot pass
in its place.

Runs are hermetic: HOME points at a fixture home, and so does every adapter class attribute holding a ``Path`` under
the real home (``CodexAdapter.CODEX_DB``, ``ClaudeAdapter.CONVERSATION_BASE``, ...), since those are resolved once at
import. The fixture home holds a Claude projects directory with one session and a Codex session DB with two, so
claude:// and codex:// return a real answer. The harness caches each answer under the retirement stage it ran at, and
never caches a refused request, so a test running at the note stage cannot warm an answer a later test reads at the
cut. Invariants:

1. ``contract``: Output Contract fields are present, ``source_type`` is one OUTPUT_CONTRACT.md lists and ``type`` is
   one the noun's schema declares.
2. ``missing``: a nonexistent resource exits nonzero. It is never a clean empty answer (BACK-1321).
3. ``error_exit``: a result carrying a top-level ``error`` exits nonzero. An error must not read as success
   (``cli/routing/uri._emit_result``, BACK-1059); the missing requests are its error cases.
4. ``abs_path``: no string in a result contains the fixture root's absolute path. The input was relative, so an
   absolute path is a leak (BACK-1366): ``reveal trace proj`` leaked every frame's file where ``trace://proj`` leaked
   none. ``test_the_abs_path_invariant_bites`` checks that an absolute input is still caught.
5. ``own_cap`` (with truncation): ``--limit 1`` on each ``OWN_CAP_REQUESTS`` row (the wider ``wide/`` tree) cuts its
   lists, and every cut is disclosed: as a ``truncated`` meta warning naming the list (``note_truncation``), printed
   in the text render as ``⚠ Truncated FIELD:`` (BACK-1059), or as a bounded ``rows`` record whose strict
   ``total``/``returned``/``omitted`` counts match the rows and the uncapped answer. The cut is honest: the capped list
   is the first N of the ``--limit 0`` (uncapped) one (git's date sort listed the newest commit, sorted after the walk
   stopped), and a disclosed ``total`` is the uncapped length, or at most it when ``exact`` is false (xlsx said
   ``total_matches: 3`` where 684 matched) (BACK-1543, BACK-1547). Every (noun, answer) whose declared ``limit`` reads
   has a row or a written exemption (``test_every_capped_answer_has_a_cap_row``).
6. ``subcommand``: every ``reveal <name>`` request prints its result through
   ``cli/routing/subcommand.emit_subcommand_result``, and every cut that result records is printed in its text output.
   Runners that built their own output never checked the outcome, so slice 2 of BACK-1059 silently dropped ``reveal
   overview``'s cut line (BACK-1544). A resource's subcommand conforms to the same contract version as its URI.
7. ``failure``: a query that fails on a missing resource reads the same whether the adapter returned the error or
   raised it: the error once, on stderr, in text; a JSON envelope with the Output Contract fields and the current
   ``contract_version``; the ``--output json=PATH`` sink written. A raise used to print twice, carry
   ``contract_version`` 1.0 and skip the JSON sink (BACK-1553).
8. ``stdin``/``batch``: ``--stdin --format json`` answers the list as one ``batch`` document whose entry for a line is
   that line's direct request, the same JSON and exit (COMMAND_MODEL "Transports", BACK-2707, BACK-3054); a URI line
   and a command line are answered alike (BACK-1554, BACK-2660).
9. ``posix_path``: no string in a result spells a fixture path with Windows separators (``proj\\app.py``); paths are
   written with ``/`` on every OS (BACK-1586). Only Windows CI can produce a violation.
10. ``warning_type``: every ``meta.warnings`` entry names its kind in a ``type`` key (``code`` is the optional catalog
   id beside it); an entry with only a ``code`` is invisible to ``outcome_of`` and the renderers (BACK-2282c).
11. ``envelope``: every answer, a success, a failure or a list document, has the current ``contract_version`` and a
   ``meta`` with a ``warnings`` and an ``errors`` list, so ``jq '.meta.warnings[]'`` runs on all of them. It reads every
   request of every table here; one view and the element diff had no ``meta`` (BACK-3493).
12. ``error_code``: an answer with a top-level ``error`` has a ``meta.errors`` entry with a ``code`` and a ``message``, so
   a script asks one place why (BACK-3558). The ``help://`` pages, codex without its database and the answers a noun
   builds from a damaged file had an empty list.

Plus the rule-line budget (BACK-2599, BACK-2685) and the reserved envelope field types (BACK-2887). Each invariant has
a positive control (``*_bites``) showing it can fail on this fixture. Violations that exist today are listed in
``KNOWN_VIOLATIONS`` as strict xfails, each naming its task or finding; a fix makes its case XPASS, which fails the run
until the entry is deleted.
"""

import copy
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import zipfile
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

import reveal
from reveal import adapters  # noqa: F401  (registers every adapter)
from conftest import production_schemes
from reveal.adapters import base as adapters_base
from reveal.adapters.registry import OPS_SCHEMES
from reveal.cli import invocation
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing import subcommand as subcommand_seam
from reveal.cli.routing import uri as uri_seam
from reveal.main import main
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.results import outcome_of, truncations_of

pytestmark = pytest.mark.contract

MISSING = 'nonexistent_zz_1513'

# label -> the command line after ``reveal``, run from the fixture root. 'proj' is the fixture tree.
FIXTURE_REQUESTS = {
    # Analysis nouns: the subcommand is their one form.
    'ast': ['ast', 'proj'],
    'calls': ['calls', 'proj', '--callers', 'helper'],
    'check': ['check', 'proj'],
    'contracts': ['contracts', 'proj'],
    'diff': ['diff', 'proj/app_old.py', 'proj/app.py'],
    'health': ['health', 'sqlite://proj/app.db'],  # health keeps resource targets; a code path is check's
    'imports': ['imports', 'proj'],
    'markdown': ['markdown', 'proj'],
    'metrics': ['metrics', 'proj'],
    'overview': ['overview', 'proj'],
    'pack': ['pack', 'proj'],
    'patches': ['patches', 'proj/tests'],
    'surface': ['surface', 'proj'],
    # Answers of their own type, and the views that replace the retired twins (RETIRED_TWIN_ROWS).
    'calls-callees': ['calls', 'proj', '--callees', 'main', '--depth', '2', '--detail', 'full'],
    'imports-circular': ['imports', 'proj', '--circular'],
    'imports-external': ['imports', 'proj', '--external'],
    'imports-importers': ['imports', 'proj', '--importers'],
    'imports-unused': ['imports', 'proj', '--unused'],
    'diff-element': ['diff', 'proj/app_old.py', 'proj/app.py/main'],
    'metrics-provenance': ['metrics', 'proj', '--view', 'provenance'],
    'patches-pressure': ['patches', 'proj', '--view', 'pressure'],
    # Resources: the subcommand, and the URI it reads.
    'claude': ['claude', 'sessions', '--base-path', 'home/.claude/projects'],
    'claude://': ['claude://sessions'],
    'codex': ['codex', 'sessions'],
    'codex://': ['codex://'],
    'diff://': ['diff://proj/app_old.py:proj/app.py'],
    'env': ['env'],  # the listing: the empty HOME keeps it hermetic
    'env://': ['env://'],
    'git': ['git', '.'],
    'git://': ['git://proj/app.py'],
    'help': ['help'],  # the index, help's own result type; its search is an own-cap row
    'help://': ['help://'],
    'json': ['json', 'proj/data.json'],
    'json://': ['json://proj/data.json'],
    'sqlite': ['sqlite', 'proj/app.db'],
    'sqlite://': ['sqlite://proj/app.db'],
    'xlsx': ['xlsx', 'proj/data.xlsx'],
    'xlsx://': ['xlsx://proj/data.xlsx'],
    # Resources with no subcommand.
    'nginx://': ['nginx://'],
    'reveal://': ['reveal://'],
}

# Each retired twin scheme -> the row of the view that replaced it, so its coverage moved instead of vanishing.
RETIRED_TWIN_ROWS = {
    'architecture': 'overview',
    'classify': 'metrics-provenance',
    'depends': 'imports-importers',
    'deps': 'imports-external',
    'stats': 'metrics',
    'testability': 'patches-pressure',
    'trace': 'calls-callees',
}

NOT_RUNNABLE = {
    'autossl': 'reads certbot renewal logs on a server',
    'cpanel': 'needs a live cPanel server',
    'domain': 'needs live DNS',
    'letsencrypt': 'reads /etc/letsencrypt on a server',
    'mysql': 'needs a live MySQL server',
    'ssl': 'needs a live TLS endpoint',
}

NOT_A_QUERY = {
    'dev': 'developer tooling (scaffold, config inspection), not an answer about a target',
    'offline': 'prepares grammars for offline use, not an answer about a target',
}

# The same request on a target that does not exist: one per noun and form (subcommand or URI) of FIXTURE_REQUESTS.
MISSING_REQUESTS = {
    'ast': ['ast', MISSING],
    'calls': ['calls', MISSING, '--callers', 'helper'],
    'check': ['check', MISSING],
    'contracts': ['contracts', MISSING],
    'diff': ['diff', f'{MISSING}.py', f'{MISSING}b.py'],
    'health': ['health', f'sqlite://{MISSING}'],
    'imports': ['imports', MISSING],
    'markdown': ['markdown', MISSING],
    'metrics': ['metrics', MISSING],
    'overview': ['overview', MISSING],
    'pack': ['pack', MISSING],
    'patches': ['patches', MISSING],
    'surface': ['surface', MISSING],
    'claude': ['claude', MISSING],
    'claude://': [f'claude://{MISSING}'],
    'codex': ['codex', MISSING],
    'codex://': [f'codex://{MISSING}'],
    'diff://': [f'diff://{MISSING}.py:{MISSING}b.py'],
    'env': ['env', MISSING],
    'env://': [f'env://{MISSING}'],
    'git': ['git', MISSING],
    'git://': [f'git://{MISSING}'],
    'help': ['help', MISSING],
    'help://': [f'help://{MISSING}'],
    'json': ['json', MISSING],
    'json://': [f'json://{MISSING}'],
    'sqlite': ['sqlite', MISSING],
    'sqlite://': [f'sqlite://{MISSING}'],
    'xlsx': ['xlsx', MISSING],
    'xlsx://': [f'xlsx://{MISSING}'],
    'nginx://': [f'nginx://{MISSING}'],
    'reveal://': [f'reveal://{MISSING}'],
}

# Missing requests that are not a failed request, so invariant 7 does not apply (invariant 2 still does).
FAILURE_EXEMPT = {
    'health': 'health reports each target with its verdict: a missing target is a failed verdict in a complete '
              'answer (exit 3, overall_exit), not a failed request',
}

# (invariant, label) -> the task or finding. Strict xfails: a fix makes the case XPASS until the entry is deleted.
KNOWN_VIOLATIONS = {
    # None today.
}

# Requests whose input names no path, so an absolute ``source`` is the configured store, not a leak of a relative input.
NO_PATH_INPUT = {
    'codex': 'the resource names a Codex session or resource; the source is the configured state DB',
    'env': "the resource names an environment variable; values are the process environment (HOME is the harness's)",
}

# Flags that make the small fixture cut a list, so the text-disclosure half of invariant 6 is not vacuously green.
SUBCOMMAND_CUT_ARGV = {
    'check': ['--severity', 'low', '--max-items', '1'],
}

# Invariant 5: label -> (command line on the wider wide/ tree, the answer it covers), cut with --limit 1 against
# --limit 0 (uncapped). The answer is a result type or selection its noun's limit declaration names (ParamSpec.answers),
# or '*' when limit reads every answer of the noun.
OWN_CAP_REQUESTS = {
    'ast': (['ast', 'wide'], 'ast_query'),
    'calls-callers': (['calls', 'wide', '--callers', 'helper'], 'calls_callers'),
    'calls-callees': (['calls', 'wide', '--callees', 'main', '--detail', 'full'], 'calls_callees'),
    'calls-ranking': (['calls', 'wide', '--sort=-callers'], 'calls_ranking'),
    'claude://sessions': (['claude://sessions', '--base-path', 'claude-wide'], 'claude_session_list'),
    'codex://': (['codex://'], 'codex_session_list'),
    # The repository view's recent commits, branches and tags; a ref's history; history newest-first and the same file
    # oldest-first (a sort must see every commit, not the ones walked before the limit); a directory's history.
    'git://.': (['git://.'], 'git_repository'),
    'git://ref': (['git://.@v1'], 'git_ref'),
    'git://history': (['git://wide/app.py', '--view', 'history'], 'git_file_history'),
    'git://history-by-date': (['git://wide/app.py', '--view', 'history', '--sort', 'date'], 'git_file_history'),
    'git://directory-history': (['git://wide', '--view', 'history'], 'git_directory_history'),
    'help-search': (['help', '--match', 'ast'], 'help_search'),
    'contracts': (['contracts', 'wide'], '*'),
    'imports-circular': (['imports', 'wide', '--circular'], 'circular_dependencies'),
    'imports-components': (['imports', 'wide', '--components'], 'components'),
    'imports-entrypoints': (['imports', 'wide', '--entrypoints'], 'entrypoints'),
    'imports-external': (['imports', 'wide', '--external'], 'external_packages'),
    'imports-unused': (['imports', 'wide', '--unused'], 'unused_imports'),
    'imports-fan-in': (['imports', 'wide', '--sort=-fan-in'], 'fan_in_ranking'),
    'imports-importers': (['imports', 'wide', '--importers'], 'importer_summary'),
    'imports-importers-file': (['imports', 'wide', '--importers', 'wide/pkg/y.py'], 'module_importers'),
    'json://': (['json://wide/data.json'], 'json_value'),
    'markdown': (['markdown', 'wide'], 'markdown_query'),
    'markdown-aggregate': (['markdown', 'wide', '--view', 'aggregate', '--field', 'state'], 'markdown_aggregate'),
    'markdown-links': (['markdown', 'wide', '--view', 'links'], 'markdown_link_graph'),
    'markdown-lint': (['markdown', 'wide', '--view', 'lint'], 'markdown_frontmatter_lint'),
    'metrics-provenance': (['metrics', 'wide', '--view', 'provenance'], 'view=provenance'),
    'markdown-backlinks': (['markdown', 'wide', '--backlinks', 'doc0.md'], 'markdown_backlinks'),
    'metrics': (['metrics', 'wide'], 'metrics_summary'),
    'metrics-hotspots': (['metrics', 'wide', '--view', 'hotspots'], 'view=hotspots'),
    'overview': (['overview', 'wide'], '*'),
    'patches': (['patches', 'wide/tests'], 'patches_scan'),
    'patches-pressure': (['patches', 'wide', '--view', 'pressure', '--where', 'patches>=1'], 'patches_pressure'),
    'surface': (['surface', 'wide'], '*'),
    'xlsx://sheet': (['xlsx://wide/data.xlsx', '--sheet', 'Sheet'], 'xlsx_sheet'),
    'xlsx://search': (['xlsx://wide/data.xlsx', '--match', 'n'], 'xlsx_search'),
}
_OWN_CAP_ARGV = {label: argv for label, (argv, _) in OWN_CAP_REQUESTS.items()}

# (noun, answer) -> why the fixture has no row for it; (noun, '*') covers the noun's answers no row names.
OWN_CAP_EXEMPT = {
    ('claude', '*'): "the session catalog is the one Claude answer this fixture cuts; the per-session and store answers "
                     "need a recorded session per answer (tests/test_claude_canonical_pagination_back2617.py)",
    ('codex', '*'): 'the session catalog is the one Codex answer this fixture cuts; the per-session and store answers '
                    'need a recorded session per answer',
    ('imports', 'layer_violations'): 'the fixture declares no architecture layers, so no import can violate one '
                                     '(tests/test_list_answers_take_limit_back2947.py cuts a list of them)',
    ('git', 'git_timeline'): "the fixture's commits fall in one week, so --bucket week has one bucket to cut",
    ('git', 'git_file'): "content is one string: --limit windows its lines and says so in a truncated warning (tests/test_git_file_at_ref_window_back3058.py)",
    ('git', 'git_ownership'): 'the fixture has one author, so the ownership lists hold one contributor',
}

# (row, list) -> why a list --limit 1 shortens is not a cut of the answer.
OWN_CAP_DERIVED = {
    ('calls-callees', 'definitions'): 'the definitions the shown edges reach: the cut of the edges is the one disclosed',
    ('help-search', 'next'): 'the next steps for the hits shown (at most 3): a cut answer suggests fewer, it hides none',
}

# Invariant 10 runs these as well as every fixture request: answers whose results carry warnings the fixture requests
# do not. The ranking adds the derived-signal and exclusion caveats; the fixture home has no tests, so the pressure view
# there declines as not applicable.
WARNING_REQUESTS = {
    'calls-ranking': ['calls', 'proj', '--sort=-callers'],
    'patches-pressure-home': ['patches', 'home', '--view', 'pressure'],
}

# Invariant 8 (--stdin lines) runs these as well: an answer that declines as not applicable.
STDIN_REQUESTS = {
    'patches-pressure-home': ['patches', 'home', '--view', 'pressure'],
}

# Invariant 8 (--batch) runs these bare URIs as well: a resource that declines (diff compares code, and JSON has none).
BATCH_REQUESTS = {
    'diff://json': ['diff://proj/data.json:proj/data.json'],
}

# Failed answers a noun builds itself from a file it cannot read: label -> (argv, the answer's type). The router builds the
# other failures, and the missing requests read those.
DAMAGED_REQUESTS = {
    'metrics-file': (['metrics', 'damaged/notebook.ipynb'], 'metrics_file'),
    'xlsx-connections': (['xlsx', 'damaged/parts.xlsx', '--connections', 'list'], 'xlsx_connections'),
    'xlsx-names': (['xlsx', 'damaged/parts.xlsx', '--names', 'list'], 'xlsx_names'),
    'xlsx-powerpivot': (['xlsx', 'damaged/model.xlsx', '--powerpivot', 'tables'], 'xlsx_powerpivot'),
    'xlsx-powerquery': (['xlsx', 'damaged/query.xlsx', '--powerquery', 'list'], 'xlsx_powerquery'),
    'xlsx-workbook': (['xlsx', 'damaged/parts.xlsx'], 'xlsx_workbook'),
}

# Invariant 12: failed answers a noun builds itself, and the code each must have. label -> (argv, code). A help:// name
# that matches nothing is a miss, as help://nosuch is; an address that names nothing at all is an invalid request.
FAILED_REQUESTS = {
    **{label: (argv, 'analysis') for label, (argv, _) in DAMAGED_REQUESTS.items()},
    'xlsx-not-a-zip': (['damaged/not_a_zip.xlsx'], 'invalid_request'),
    'help-topic': (['help://nosuch'], 'element_not_found'),
    'help-rule': (['help://rules/NOPE'], 'element_not_found'),
    'help-language': (['help://languages/nope'], 'element_not_found'),
    'help-schema': (['help://schemas/nope'], 'element_not_found'),
    'help-schema-type': (['help://schemas/ast/nope'], 'element_not_found'),
    'help-examples': (['help://examples/nope'], 'element_not_found'),
    'help-section': (['help://ast/nope'], 'element_not_found'),
    'help-capabilities-gone': (['help://capabilities/nope.py'], 'element_not_found'),
    'help-capabilities-none': (['help://capabilities'], 'invalid_request'),
}

# Invariant 11 runs every table above and these: answers no noun request gives. label -> (the --stdin lines or None, argv).
ENVELOPE_REQUESTS = {
    'nginx-global-audit': (None, ['conf/nginx.conf', '--global-audit']),
    'nginx-global-audit-of-an-ini': (None, ['conf/ini.conf', '--global-audit']),
    'git-ownership': (None, ['git', '.', '--view', 'ownership']),
    'sqlite-table': (None, ['sqlite', 'proj/app.db/users']),
    **{label: (None, argv) for label, (argv, _) in DAMAGED_REQUESTS.items()},
    'schema-unknown': (None, ['proj/README.md', '--validate-schema', MISSING]),
    'stdin': (['proj/app.py', 'metrics proj'], []),
    'stdin-schema': (['proj/README.md'], ['--validate-schema', 'session']),
    'stdin-schema-none': ([], ['--validate-schema', 'session']),
    'stdin-schema-unknown': (['proj/README.md'], ['--validate-schema', MISSING]),
}

_REQUIRED_FIELDS = ['contract_version', 'type', 'source', 'source_type']
_UNSET = object()
_CONTRACT_DOC = Path(reveal.__file__).parent / 'docs' / 'development' / 'OUTPUT_CONTRACT.md'


def _documented_source_types():
    """The ``source_type`` values OUTPUT_CONTRACT.md lists: the quoted words of the field's **Values**."""
    field = _CONTRACT_DOC.read_text(encoding='utf-8').partition('**`source_type`** (required)')[2]
    return set(re.findall(r'`"(\w+)"`', field.partition('**Values**')[2].partition('**Purpose**')[0]))


_VALID_SOURCE_TYPES = _documented_source_types()
_GRAMMAR_CACHE_ENV = 'TREE_SITTER_LANGUAGE_PACK_CACHE_DIR'


def _grammar_cache_root():
    """The cache root the pack resolves its grammars under (it appends tree-sitter-language-pack/
    <version>/libs), or None on a pack too old to report it (the 1.8.1 floor)."""
    try:
        from tree_sitter_language_pack import cache_dir
    except ImportError:
        return None
    for parent in Path(cache_dir()).parents:
        if parent.name == 'tree-sitter-language-pack':
            return str(parent.parent)
    return None


def _registered():
    return production_schemes()


def _stage_key():
    """What the retirement table answers at this moment: the request stage, the rows at the error stage and the
    generated-row hook. ``_cut_stage`` (conftest) sets them per test."""
    return (invocation.REQUEST_STAGE, invocation._shared_name_retirement,
            tuple(sorted(key for key, row in RETIREMENTS.items() if row.stage == 'error')))


def _retired(kind):
    """The names a ``scheme:``/``subcommand:`` RETIREMENTS row retires: read from the rows, never typed. Empty once
    the cut deletes the legacy spellings, so the exclusion deletes itself."""
    return {key.partition(':')[2] for key in RETIREMENTS if key.startswith(f'{kind}:')}


def _is_uri(argv):
    return '://' in argv[0]


def _noun(argv):
    """The noun a request runs: the scheme of a URI word, else the subcommand."""
    return argv[0].partition('://')[0] if _is_uri(argv) else argv[0]


def _cases(invariant, labels):
    """Parametrize `labels`, marking known violators as strict xfails."""
    params = []
    for label in labels:
        task = KNOWN_VIOLATIONS.get((invariant, label))
        marks = [pytest.mark.xfail(strict=True, reason=f'{task}: known violation')] if task else []
        params.append(pytest.param(label, marks=marks, id=label))
    return params


def _build_tree(root: Path) -> None:
    proj = root / 'proj'
    (proj / 'tests').mkdir(parents=True)
    (root / 'home').mkdir()
    # One recorded session, so a filter on claude://sessions (--since/--until) has
    # something to filter (BACK-1549).
    (root / 'home' / '.claude' / 'projects' / '-proj').mkdir(parents=True)
    (root / 'home' / '.claude' / 'projects' / '-proj' / 'fixture-session.jsonl').write_text(
        '{"type": "user", "sessionId": "fixture-session", "timestamp": "2026-01-01T00:00:00Z", '
        '"message": {"role": "user", "content": "hello"}}\n', encoding='utf-8')
    (root / 'home' / '.codex').mkdir()
    conn = sqlite3.connect(str(root / 'home' / '.codex' / 'state_5.sqlite'))
    conn.execute(
        'CREATE TABLE threads (id TEXT, title TEXT, first_user_message TEXT, model TEXT, '
        'model_provider TEXT, reasoning_effort TEXT, tokens_used INTEGER, cwd TEXT, '
        'created_at INTEGER, updated_at INTEGER, cli_version TEXT, git_branch TEXT, '
        'approval_mode TEXT, thread_source TEXT, archived INTEGER)')
    # Two sessions, so --limit on codex:// has a list to cut (BACK-1604).
    for n in (1, 2):
        conn.execute('INSERT INTO threads (id, title, created_at, updated_at, archived) '
                     'VALUES (?, ?, ?, ?, 0)', (f'fixture-codex-{n}', f'session {n}', n, n))
    conn.commit()
    conn.close()
    (proj / 'app.py').write_text(
        'import os\n\n\ndef main():\n    return helper()\n\n\n'
        'def helper():\n    return os.getcwd()\n', encoding='utf-8')
    (proj / 'app_old.py').write_text('def main():\n    pass\n', encoding='utf-8')
    (proj / 'tests' / 'test_app.py').write_text(
        'from unittest import mock\n\n\ndef test_main():\n'
        '    with mock.patch("app.helper"):\n        pass\n', encoding='utf-8')
    (proj / 'README.md').write_text('# Proj\n\nSee [app](app.py).\n', encoding='utf-8')
    # A doc under tests/, so the flag ledger's '--exclude tests' probe has something to drop
    # on markdown://, which walks through the shared walker since BACK-1516.
    (proj / 'tests' / 'NOTES.md').write_text('# Test notes\n', encoding='utf-8')
    (proj / 'data.json').write_text('{"key": "value", "items": [1, 2]}', encoding='utf-8')
    conn = sqlite3.connect(str(proj / 'app.db'))
    conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)')
    conn.commit()
    conn.close()
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.append(['name', 'value'])
        wb.save(str(proj / 'data.xlsx'))
    except ImportError:
        pass
    _build_wide_tree(root / 'wide')
    (root / 'conf').mkdir()
    (root / 'conf' / 'nginx.conf').write_text('http {\n    server {\n        listen 80;\n    }\n}\n', encoding='utf-8')
    (root / 'conf' / 'ini.conf').write_text('[section]\nkey = value\n', encoding='utf-8')
    # Two Claude sessions for the catalog's --limit 1 to cut, apart from the home's one (--base-path claude-wide).
    for n in (1, 2):
        (root / 'claude-wide' / '-wide').mkdir(parents=True, exist_ok=True)
        (root / 'claude-wide' / '-wide' / f'wide-{n}.jsonl').write_text(
            f'{{"type": "user", "sessionId": "wide-{n}", "timestamp": "2026-01-0{n}T00:00:00Z", '
            '"message": {"role": "user", "content": "hi"}}\n', encoding='utf-8')
    if shutil.which('git'):  # the root is the repo: git:// resolves it from the cwd
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
                   GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com')

        def git(*cmd, day=1):
            # A day apart, so a date sort has one right answer (invariant 5's prefix rule).
            date = f'2026-01-{day:02d}T12:00:00'
            subprocess.run(['git', '-C', str(root), *cmd], check=True, capture_output=True,
                           env=dict(env, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date))

        git('init', '-q')
        git('add', 'proj', 'wide')
        git('commit', '-q', '-m', 'init')
        for day, name in ((2, 'later'), (3, 'latest')):
            with open(root / 'wide' / 'app.py', 'a', encoding='utf-8') as f:
                f.write(f'\n\ndef {name}():\n    pass\n')
            git('commit', '-q', '-am', name, day=day)
        # Two of each ref, a day apart, so the repository view's ?limit cuts its newest
        # branches and tags too (BACK-1551).
        git('branch', 'first', 'HEAD~2')
        git('tag', 'v1', 'HEAD~1')
        git('tag', 'v2')


def _build_wide_tree(wide: Path) -> None:
    """Two or more of everything a cap cuts (invariant 5): hotspot files, complex
    functions, callers, imports, modules, patches, JSON items, sheet rows, commits, surface entries. Kept
    apart from proj/ so the other invariants' fixture answers don't move."""
    (wide / 'pkg').mkdir(parents=True)
    (wide / 'tests').mkdir()
    nested = ''.join('    ' * (i + 1) + f'if x > {i}:\n' for i in range(6)) + '    ' * 7 + 'return x\n'
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(12))
    for n in ('a', 'b', 'c'):
        (wide / f'deep_{n}.py').write_text(
            f'def deep_{n}(x):\n{nested}    return 0\n\n\n'
            f'def cx_{n}(x):\n{branches}    return -1\n', encoding='utf-8')
    (wide / 'app.py').write_text(
        'import os\nimport json\nimport sys\nfrom pkg import x, y\n\n\n'
        'def main():\n    return helper() + a() + b()\n\n\n'
        'def a():\n    return helper()\n\n\ndef b():\n    return helper()\n\n\n'
        'def helper():\n    return os.getcwd()\n\n\n'
        'def unused_one():\n    pass\n\n\ndef unused_two():\n    pass\n', encoding='utf-8')
    (wide / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (wide / 'pkg' / 'x.py').write_text(
        'import requests\nimport yaml\nfrom pkg import y\n\n\ndef fx():\n    return y.fy()\n',
        encoding='utf-8')
    (wide / 'pkg' / 'y.py').write_text(
        'import numpy\nfrom pkg import x\n\n\ndef fy():\n    return 1\n', encoding='utf-8')
    (wide / 'tests' / 'test_app.py').write_text(
        'from unittest import mock\n\n\ndef test_main():\n'
        '    with mock.patch("app.helper"):\n        pass\n'
        '    with mock.patch("app.a"):\n        pass\n\n\n'
        'def test_b():\n    with mock.patch("app.b"):\n        pass\n', encoding='utf-8')
    (wide / 'data.json').write_text(json.dumps([{'n': i} for i in range(4)]), encoding='utf-8')
    # two entries in one surface category, so surface's --limit 1 cuts a list
    (wide / 'settings.py').write_text('import os\n\nA = os.getenv("PROBE_A")\nB = os.getenv("PROBE_B")\n',
                                      encoding='utf-8')
    for i in range(3):
        link = '' if i == 0 else '\n[Doc 0](doc0.md)\n'  # two backlinks to doc0
        (wide / f'doc{i}.md').write_text(f'# Doc {i}\n\n## One\n\n## Two\n{link}', encoding='utf-8')
    for state in ('open', 'shut'):  # two values of one front matter field, and an orphan each
        (wide / f'{state}.md').write_text(f'---\nstate: {state}\n---\n\n# {state}\n', encoding='utf-8')
    (wide / 'loops').mkdir()  # two import cycles and two contracts of one kind
    for here, there in (('p', 'q'), ('q', 'p'), ('r', 's'), ('s', 'r')):
        (wide / 'loops' / f'{here}.py').write_text(
            f'from typing import TypedDict\n\nfrom . import {there}\n\n\nclass T{here}(TypedDict):\n    x: int\n\n\n'
            f'def f{here}():\n    return {there}\n', encoding='utf-8')
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        for i in range(4):
            wb.active.append([f'n{i}', i])
        wb.create_sheet('second').append(['k'])
        wb.save(str(wide / 'data.xlsx'))
    except ImportError:
        pass


def _build_damaged_tree(damaged: Path) -> None:
    """The files DAMAGED_REQUESTS reads: a notebook that is not JSON, and workbooks whose part a view reads is broken."""
    def workbook(name, parts):
        with zipfile.ZipFile(damaged / name, 'w') as archive:
            for part, content in parts.items():
                archive.writestr(part, content)

    damaged.mkdir()
    (damaged / 'not_a_zip.xlsx').write_text('text', encoding='utf-8')
    (damaged / 'notebook.ipynb').write_text('{not json', encoding='utf-8')
    workbook('parts.xlsx', {'xl/workbook.xml': '<workbook><unclosed>', 'xl/connections.xml': '<connections><unclosed>'})
    workbook('query.xlsx', {'xl/workbook.xml': '<workbook/>',  # 101 characters are not base64
                            'customXml/item1.xml': f"<DataMashup>{'A' * 101}</DataMashup>"})
    workbook('model.xlsx', {'xl/workbook.xml': '<workbook/>', 'xl/model/item.data': b'',
                            'customXml/item1.xml': '<Gemini><MetadataRecoveryInformation>'.encode('utf-16')})


class _Harness:
    def __init__(self, root: Path):
        self.root = root
        self.home = root / 'home'
        self._cache = {}
        self.needles = {str(p) for r in (root, root.resolve()) for p in (r, r.as_posix())}

    def _home_paths(self):
        """(class, attr, fake path) for adapter class attributes under the real home."""
        real = Path.home()
        for scheme in _registered():
            cls = adapters_base.get_adapter_class(scheme)
            for klass in cls.__mro__:
                for name, value in vars(klass).items():
                    if isinstance(value, Path):
                        try:
                            yield cls, name, self.home / value.relative_to(real)
                        except ValueError:
                            pass

    @contextmanager
    def _hermetic(self):
        # The language pack fixes its grammar cache directory at first use, under HOME. Use it
        # once before HOME moves, or each xdist worker downloads grammars into the empty home
        # (8s+ per worker, and a network dependency).
        from tree_sitter_language_pack import get_parser
        get_parser('python')
        cwd = os.getcwd()
        grammar_root = _grammar_cache_root()
        saved_env = {k: os.environ.get(k)
                     for k in ('HOME', 'USERPROFILE', _GRAMMAR_CACHE_ENV, 'REVEAL_NO_UPDATE_CHECK')}
        redirected = [(cls, name, cls.__dict__.get(name, _UNSET), fake)
                      for cls, name, fake in self._home_paths()]
        os.environ['HOME'] = os.environ['USERPROFILE'] = str(self.home)
        # Child processes (health runs check and URI children) resolve both from HOME too: under
        # the empty one each refetched every grammar (~15-20 s per worker, over the network) and
        # ran the daily PyPI check (BACK-2144).
        if grammar_root:
            os.environ[_GRAMMAR_CACHE_ENV] = grammar_root
        os.environ['REVEAL_NO_UPDATE_CHECK'] = '1'
        for cls, name, _, fake in redirected:
            setattr(cls, name, fake)
        os.chdir(self.root)
        try:
            yield
        finally:
            os.chdir(cwd)
            for cls, name, original, _ in redirected:
                if original is _UNSET:
                    delattr(cls, name)
                else:
                    setattr(cls, name, original)
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def run_subcommand(self, *argv, cache=True):
        """(exit code, stdout, stderr, results) for the command line `reveal <argv>` through ``main``.

        ``results`` are the result dicts that reached ``emit_subcommand_result``, seen at its ``outcome_of`` call (or
        the URI seam's ``announce_outcome``); empty when the runner printed its output some other way. An answer is
        cached under the retirement stage it ran at, so an answer at one stage cannot warm an answer
        a test at another reads; a refused request is never cached, so each test that makes one is refused itself and
        the cut ratchet sees it. ``cache=False`` runs it afresh (env:// reads os.environ, which tests change).
        """
        key = (_stage_key(), argv)
        if cache and key in self._cache:
            return self._cache[key]
        out, err, code, results, refused = StringIO(), StringIO(), 0, [], []

        def recording_outcome_of(result, _real=subcommand_seam.outcome_of):
            results.append(result)
            return _real(result)

        def recording_announce(result, label, _real=uri_seam.announce_outcome):
            results.append(result)
            return _real(result, label)

        def recording_refusal(error, key, entry, _real=invocation.RetiredSpellingError.__init__):
            refused.append(key)
            _real(error, key, entry)

        with self._hermetic(), redirect_stdout(out), redirect_stderr(err), pytest.MonkeyPatch.context() as mp:
            mp.setattr(subcommand_seam, 'outcome_of', recording_outcome_of)
            mp.setattr(uri_seam, 'announce_outcome', recording_announce)
            mp.setattr(invocation.RetiredSpellingError, '__init__', recording_refusal)
            try:
                main(['reveal', *argv])
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        answer = (code, out.getvalue(), err.getvalue(), results)
        if cache and not refused:
            self._cache[key] = answer
        return answer

    def answer(self, argv, *extra, cache=True):
        """(exit code, parsed JSON or None, stderr) for the command line `argv` with `extra` and --format json."""
        code, out, err, _ = self.run_subcommand(*argv, *extra, '--format', 'json', cache=cache)
        try:
            payload = json.loads(out)
        except ValueError:
            payload = None
        return code, payload, err

    def text(self, argv, *extra):
        """(exit code, stdout, stderr) for the command line `argv` with `extra`, in text."""
        code, out, err, _ = self.run_subcommand(*argv, *extra)
        return code, out, err

    def run_stdin(self, lines, *flags):
        """(exit code, stdout, stderr) for `reveal --stdin <flags>` reading `lines`, never cached."""
        out, err, code = StringIO(), StringIO(), 0
        with self._hermetic(), redirect_stdout(out), redirect_stderr(err), pytest.MonkeyPatch.context() as mp:
            mp.setattr('sys.stdin', StringIO(''.join(f'{line}\n' for line in lines)))
            try:
                main(['reveal', '--stdin', *flags])
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope='module')
def harness(tmp_path_factory):
    root = tmp_path_factory.mktemp('contract_harness')
    _build_tree(root)
    _build_damaged_tree(root / 'damaged')
    return _Harness(root)


def _strings(obj, path=''):
    """(json-path, string) for every string value and key in `obj`."""
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield f'{path}.<key>', str(key)
            yield from _strings(value, f'{path}.{key}')
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from _strings(value, f'{path}[{i}]')


# -- coverage --------------------------------------------------------------------------

def test_every_registered_adapter_is_covered():
    registered, retired = set(_registered()), _retired('scheme')
    nouns = {_noun(argv) for argv in FIXTURE_REQUESTS.values()}
    assert not nouns & set(NOT_RUNNABLE), 'a NOT_RUNNABLE adapter has a fixture request'
    assert not nouns & retired, f'fixture requests of retired nouns: {sorted(nouns & retired)}; test their replacements'
    assert registered - set(NOT_RUNNABLE) - retired - nouns == set(), (
        'New adapter(s) with no contract-harness entry: add a FIXTURE_REQUESTS row '
        '(or a NOT_RUNNABLE reason) in tests/test_output_contract_compliance.py')
    assert set(NOT_RUNNABLE) <= registered, 'NOT_RUNNABLE lists adapters that are no longer registered'
    assert nouns - registered <= set(COMMANDS), 'Harness lists nouns that are neither adapters nor subcommands'


def test_every_subcommand_is_covered():
    retired = _retired('subcommand')
    named = {argv[0] for argv in FIXTURE_REQUESTS.values() if not _is_uri(argv)}
    assert not named & set(NOT_A_QUERY) and not named & retired, sorted(named & (set(NOT_A_QUERY) | retired))
    assert set(COMMANDS) - set(NOT_A_QUERY) - retired - named == set(), (
        'New subcommand(s) with no contract-harness entry: add a FIXTURE_REQUESTS row '
        '(or a NOT_A_QUERY reason) in tests/test_output_contract_compliance.py')
    assert named | set(NOT_A_QUERY) <= set(COMMANDS), 'Harness lists subcommands that no longer exist'


def test_every_retired_twin_moved_to_its_replacement():
    """A retired noun's coverage moves to the view its RETIREMENTS row names, never vanishes: each one still registered
    has a row here, a request of the noun its replacement names, with every option the row gives."""
    retired = {scheme for scheme in _registered() if f'scheme:{scheme}' in RETIREMENTS}
    assert retired <= set(RETIRED_TWIN_ROWS), f'retired noun(s) with no replacement row: {sorted(retired - set(RETIRED_TWIN_ROWS))}'
    for twin in sorted(retired):
        argv = FIXTURE_REQUESTS[RETIRED_TWIN_ROWS[twin]]
        replacement = RETIREMENTS[f'scheme:{twin}'].replacement
        assert replacement.startswith(f'reveal {_noun(argv)} '), (twin, replacement)
        assert [word for word in argv if word.startswith('--') and word not in replacement] == [], (twin, argv, replacement)


def test_every_missing_request_matches_a_fixture_request():
    def forms(table):
        return {(_noun(argv), _is_uri(argv)) for argv in table.values()}
    assert forms(MISSING_REQUESTS) == forms(FIXTURE_REQUESTS), 'one missing request per noun and form'
    assert set(MISSING_REQUESTS) <= set(FIXTURE_REQUESTS)
    assert all(_noun(MISSING_REQUESTS[label]) == _noun(FIXTURE_REQUESTS[label]) for label in MISSING_REQUESTS)
    assert all(MISSING in ' '.join(argv) for argv in MISSING_REQUESTS.values())
    assert set(FAILURE_EXEMPT) <= set(MISSING_REQUESTS)


def test_known_violations_name_real_cases():
    for invariant, label in KNOWN_VIOLATIONS:
        assert invariant in ('contract', 'missing', 'error_exit', 'abs_path', 'subcommand', 'own_cap', 'own_cap_prefix',
                             'own_cap_total', 'failure', 'stdin', 'batch', 'warning_type', 'rule_budget', 'envelope')
        assert label in {**FIXTURE_REQUESTS, **MISSING_REQUESTS, **WARNING_REQUESTS, **_ERROR_EXIT_REQUESTS,
                         **ENVELOPE_REQUESTS}


# -- invariants ------------------------------------------------------------------------

def _unrunnable(harness, argv):
    """Why `argv` cannot run on this host, or None."""
    if any('.xlsx' in word for word in argv) and not (harness.root / 'proj' / 'data.xlsx').exists():
        return 'openpyxl not installed'
    if (_noun(argv) == 'git' or '--against' in argv) and not (harness.root / '.git').exists():
        return 'git not installed'
    return None


def _request(harness, label, table=FIXTURE_REQUESTS):
    """The command line of `label`, skipping the test when this host cannot run it."""
    argv = table[label]
    reason = _unrunnable(harness, argv)
    if reason:
        pytest.skip(reason)
    return argv


def test_every_fixture_request_answers(harness):
    """Every fixture request exits 0 with an answer: no top-level error, no per-file error, not declined. Asserted once
    for the whole table, so an invariant below that holds on any error envelope (paths, warning types, reserved field
    types) is never satisfied by one."""
    broken = {}
    for label, argv in FIXTURE_REQUESTS.items():
        if _unrunnable(harness, argv):
            continue
        code, payload, err = harness.answer(argv)
        if code != 0 or not isinstance(payload, dict) or outcome_of(payload) not in ('ok', 'truncated') \
                or (payload.get('meta') or {}).get('errors'):
            broken[label] = (code, outcome_of(payload), err[-300:])
    assert broken == {}, f'fixture requests that did not answer: {broken}'


@pytest.mark.parametrize('label', _cases('contract', sorted(FIXTURE_REQUESTS)))
def test_contract(harness, label):
    argv = _request(harness, label)
    code, payload, err = harness.answer(argv)
    assert code == 0, f'{label}: exit {code}: {err[:300]}'
    assert isinstance(payload, dict), f'{label}: --format json did not print a JSON object'
    for field in _REQUIRED_FIELDS:
        assert payload.get(field), f'{label}: missing or empty contract field {field!r}'
    assert payload['source_type'] in _VALID_SOURCE_TYPES - {'unknown'}, payload['source_type']
    noun = _noun(argv)
    schema = (adapters_base.get_adapter_class(noun).get_schema() or {}) if noun in _registered() else {}
    declared = {ot['type'] for ot in schema.get('output_types', [])}
    if declared:
        assert payload['type'] in declared, f"{label}: type {payload['type']!r} is not in the schema's output_types"


def _envelope_faults(payload):
    """What the answer's envelope lacks: the current contract version, or a diagnostics list in ``meta``."""
    meta = payload.get('meta')
    meta = meta if isinstance(meta, dict) else {}
    faults = [] if payload.get('contract_version') == CONTRACT_VERSION else [f"contract_version {payload.get('contract_version')!r}"]
    return faults + [f'no meta.{key} list' for key in ('warnings', 'errors') if not isinstance(meta.get(key), list)]


# Every noun request of every table, a (table, label) pair each: one label names different requests in two tables.
_ENVELOPE_ROWS = {f'{table}:{label}': argv for table, rows in (
    ('fixture', FIXTURE_REQUESTS), ('missing', MISSING_REQUESTS), ('cap', _OWN_CAP_ARGV), ('warning', WARNING_REQUESTS),
    ('batch', BATCH_REQUESTS)) for label, argv in rows.items()}


@pytest.mark.parametrize('row', sorted(_ENVELOPE_ROWS))
def test_every_answer_carries_the_whole_envelope(harness, row):
    """Invariant 11 on every noun request the harness makes, whatever its outcome."""
    code, payload, err = harness.answer(_request(harness, row, _ENVELOPE_ROWS))
    assert isinstance(payload, dict), f'{row}: exit {code} and no JSON object: {err[:300]}'
    assert _envelope_faults(payload) == [], f"{row}: type {payload.get('type')!r}, exit {code}"


@pytest.mark.parametrize('label', _cases('envelope', sorted(ENVELOPE_REQUESTS)))
def test_every_other_document_carries_the_whole_envelope(harness, label):
    """Invariant 11 on the documents no noun request prints, and on each answer inside a list's."""
    lines, argv = ENVELOPE_REQUESTS[label]
    if lines is None:
        payload = harness.answer(argv)[1]
    else:
        payload = json.loads(harness.run_stdin(lines, *argv, '--format', 'json')[1])
    assert _envelope_faults(payload) == [], f"{label}: type {payload.get('type')!r}"
    if payload['type'] == 'batch':
        assert [_envelope_faults(entry['data']) for entry in payload['results']] == [[]] * len(lines)


def _source_types(value):
    """Every ``source_type`` in *value*, those of the answers inside a list document included."""
    if isinstance(value, dict):
        if isinstance(value.get('source_type'), str):
            yield value['source_type']
        for item in value.values():
            yield from _source_types(item)
    elif isinstance(value, list):
        for item in value:
            yield from _source_types(item)


def test_every_source_type_is_documented(harness):
    """Every ``source_type`` of every request here is one OUTPUT_CONTRACT.md lists, or the answer of a hosting-operations
    noun, which is outside the freeze."""
    seen = {}
    for row, argv in {**_ENVELOPE_ROWS, **{label: argv for label, (lines, argv) in ENVELOPE_REQUESTS.items()
                                          if lines is None}}.items():
        if not _unrunnable(harness, argv) and _noun(argv) not in OPS_SCHEMES:
            for value in _source_types(harness.answer(argv)[1]):
                seen.setdefault(value, row)
    for label, (lines, argv) in ENVELOPE_REQUESTS.items():
        if lines is not None:
            for value in _source_types(json.loads(harness.run_stdin(lines, *argv, '--format', 'json')[1])):
                seen.setdefault(value, label)
    assert {'file', 'directory', 'database', 'runtime', 'stdin', 'table', 'unknown'} <= set(seen), seen
    assert {value: row for value, row in seen.items() if value not in _VALID_SOURCE_TYPES} == {}


def test_every_source_type_the_code_names_is_documented():
    """The same rule on the source: a value no request here reaches is documented, or in a hosting-operations noun."""
    package = Path(reveal.__file__).parent
    named = {}
    for path in package.rglob('*.py'):
        where = path.relative_to(package)
        if where.parts[0] == 'adapters' and Path(where.parts[1]).stem in OPS_SCHEMES:
            continue
        for value in re.findall(r"""\bsource_type['"]?\s*[=:]\s*['"](\w+)['"]""", path.read_text(encoding='utf-8')):
            named.setdefault(value, where.as_posix())
    assert {'repository', 'stdin', 'table'} <= set(named), named
    assert {value: where for value, where in named.items() if value not in _VALID_SOURCE_TYPES} == {}


@pytest.mark.parametrize('label', sorted(DAMAGED_REQUESTS))
def test_a_damaged_request_is_the_nouns_own_failure(harness, label):
    """Positive control for those rows: each is a failed answer of the type it names, so invariant 11 reads a failure."""
    argv, answer_type = DAMAGED_REQUESTS[label]
    code, payload, _ = harness.answer(argv)
    assert (code, payload['type'], bool(payload.get('error'))) == (3, answer_type, True)


def test_the_envelope_invariant_bites(harness):
    """Positive control: an answer with an old version, no ``meta``, or a ``meta`` missing one list is a fault."""
    payload = harness.answer(FIXTURE_REQUESTS['metrics'])[1]
    assert _envelope_faults(payload) == []
    assert _envelope_faults({**payload, 'contract_version': '1.0'}) == ["contract_version '1.0'"]
    assert _envelope_faults({**payload, 'meta': None}) == ['no meta.warnings list', 'no meta.errors list']
    assert _envelope_faults({**payload, 'meta': {'warnings': []}}) == ['no meta.errors list']


def _code_faults(payload):
    """What invariant 12 finds wrong: an ``error`` with no coded entry, or an entry with no lower-case code or no message."""
    entries = (payload.get('meta') or {}).get('errors') or []
    faults = ['error with an empty meta.errors'] if payload.get('error') and not entries else []
    return faults + [f'incomplete entry {entry}' for entry in entries
                     if not (re.fullmatch('[a-z_]+', str(entry.get('code'))) and entry.get('message'))]


@pytest.mark.parametrize('row', sorted(_ENVELOPE_ROWS))
def test_every_error_has_its_code(harness, row):
    """Invariant 12 on every noun request the harness makes; most are clean, the missing ones fail."""
    assert _code_faults(harness.answer(_request(harness, row, _ENVELOPE_ROWS))[1]) == []


@pytest.mark.parametrize('label', sorted(FAILED_REQUESTS))
def test_a_failed_answer_has_the_right_code(harness, label):
    """Invariant 12 on the failures a noun builds itself, the code asserted, not only its presence."""
    argv, expected = FAILED_REQUESTS[label]
    code, payload, _ = harness.answer(argv)
    assert code == (3 if expected == 'analysis' else 2) and payload['error']
    assert _code_faults(payload) == []
    assert [entry['code'] for entry in payload['meta']['errors']] == [expected]


def test_every_error_code_is_documented(harness):
    """Every code of every request here is a row of OUTPUT_CONTRACT.md's ``meta.errors`` table."""
    field = _CONTRACT_DOC.read_text(encoding='utf-8').partition('**`meta.errors`** (required')[2]
    documented = {word for row in re.findall(r'^  \| (`.+?) \|', field.partition('**Examples**')[0], re.M)
                  for word in re.findall(r'`(\w+)`', row)}
    requests = [argv for argv in _ENVELOPE_ROWS.values() if not _unrunnable(harness, argv)]
    seen = {entry['code'] for argv in [*requests, *(argv for argv, _ in FAILED_REQUESTS.values())]
            for entry in harness.answer(argv)[1]['meta']['errors']}
    assert {'invalid_request', 'element_not_found', 'analysis'} <= seen <= documented, (seen, documented)


def test_the_error_code_invariant_bites(harness):
    payload = harness.answer(FAILED_REQUESTS['help-topic'][0])[1]
    assert _code_faults(payload) == []
    assert _code_faults({**payload, 'meta': {'warnings': [], 'errors': []}}) == ['error with an empty meta.errors']
    for entry in ({'message': 'm', 'code': None}, {'message': 'm', 'code': 'E_COMPOSE'}, {'code': 'analysis'}):
        assert _code_faults({**payload, 'meta': {'errors': [entry]}}) == [f'incomplete entry {entry}']


@pytest.mark.parametrize('label', _cases('missing', sorted(MISSING_REQUESTS)))
def test_missing_resource_is_an_error(harness, label):
    code, _, err = harness.answer(_request(harness, label, MISSING_REQUESTS))
    assert code != 0, f'{label}: a nonexistent resource exited 0 (stderr: {err[:200]!r})'


# Invariant 3 reads both tables: the fixture requests are clean, the missing ones carry errors.
_ERROR_EXIT_REQUESTS = {**FIXTURE_REQUESTS, **{f'{label} (missing)': argv for label, argv in MISSING_REQUESTS.items()}}


@pytest.mark.parametrize('label', _cases('error_exit', sorted(_ERROR_EXIT_REQUESTS)))
def test_error_in_result_exits_nonzero(harness, label):
    code, payload, _ = harness.answer(_request(harness, label, _ERROR_EXIT_REQUESTS))
    if isinstance(payload, dict) and payload.get('error'):
        assert code != 0, f"{label}: result carries error {payload['error']!r} but exited 0"


def test_the_error_exit_invariant_bites(harness):
    """Positive control: the missing requests do carry a top-level error, so invariant 3 is not vacuously green."""
    carried = [label for label, argv in MISSING_REQUESTS.items()
               if not _unrunnable(harness, argv) and (harness.answer(argv)[1] or {}).get('error')]
    assert {'ast', 'calls', 'json://', 'git://', 'reveal://'} <= set(carried), carried


@pytest.mark.parametrize('label', _cases('failure', sorted(set(MISSING_REQUESTS) - set(FAILURE_EXEMPT))))
def test_a_failure_reads_the_same_however_it_happened(harness, label, tmp_path):
    """Invariant 7: a failed query reports its error once, as one envelope, whether the adapter returned the error or
    raised it (BACK-1553)."""
    argv = _request(harness, label, MISSING_REQUESTS)
    code, payload, _ = harness.answer(argv)
    assert code in (1, 2), f'{label}: a missing target exited {code}, not a failed request (1 or 2)'
    assert isinstance(payload, dict), f'{label}: a failure printed no JSON envelope'
    for field in _REQUIRED_FIELDS:
        assert payload.get(field), f'{label}: failure envelope lacks {field!r}'
    assert payload['contract_version'] == CONTRACT_VERSION, (
        f"{label}: failure envelope says contract_version {payload['contract_version']!r}")
    assert payload['source_type'] in _VALID_SOURCE_TYPES, payload['source_type']
    error = payload.get('error')
    assert error, f'{label}: exited {code} with no top-level error in its envelope'

    sink = tmp_path / 'failure.json'
    _, out, err, _ = harness.run_subcommand(*argv, '--output', f'json={sink}', cache=False)
    first = error.splitlines()[0]
    assert (out + err).count(first) == 1, (
        f'{label}: text printed the error {(out + err).count(first)} times, not once '
        f'(stdout {out[:120]!r}, stderr {err[:120]!r})')
    assert first not in out, f'{label}: the error went to stdout, not stderr'
    assert sink.exists() and json.loads(sink.read_text(encoding='utf-8')).get('error') == error, (
        f'{label}: --output json=PATH did not get the failure envelope')


def test_the_failure_invariant_bites(harness):
    """Positive control: invariant 7 compares failures the router built (an invalid request, an element not found)
    with one an adapter returned itself. Only nginx returns its own today; once it leaves core (D4) that half has no
    witness and goes."""
    built, returned = [], []
    for label in sorted(set(MISSING_REQUESTS) - set(FAILURE_EXEMPT)):
        argv = MISSING_REQUESTS[label]
        if _unrunnable(harness, argv):
            continue
        code, payload, _ = harness.answer(argv)
        if code and isinstance(payload, dict):
            codes = {e.get('code') for e in (payload.get('meta') or {}).get('errors') or []}
            assert codes & {'adapter_error', 'element_not_found', 'invalid_request', 'analysis'}, (label, codes)
            (returned if code == 1 else built).append(label)  # the router exits 1 on an error an adapter returned
    assert {'ast', 'calls', 'env', 'env://', 'git', 'git://', 'help', 'json', 'json://', 'reveal://'} <= set(built), built
    if 'nginx' in _registered():
        assert returned == ['nginx://'], returned


def _names_a_relative_path(argv):
    """A subcommand's target, or a URI that reads the fixture tree. The other URIs read host state."""
    return _noun(argv) not in NO_PATH_INPUT and (not _is_uri(argv) or '://proj' in argv[0])


@pytest.mark.parametrize('label', _cases('abs_path', sorted(
    label for label, argv in FIXTURE_REQUESTS.items() if _names_a_relative_path(argv))))
def test_no_absolute_fixture_path_in_result(harness, label):
    _, payload, _ = harness.answer(_request(harness, label))
    leaks = _path_leaks(harness, payload)
    assert not leaks, f'{label}: absolute path in a result for a relative input: {leaks[:3]}'


def _path_leaks(harness, payload):
    """Strings naming the fixture by its absolute path (BACK-1366)."""
    return [(where, value) for where, value in _strings(payload)
            if any(needle in value for needle in harness.needles)]


def _windows_spellings(root):
    """Every multi-part relative path in the fixture, spelled with '\\' -- 'proj\\app.py',
    and the same file below each of its directories ('pkg\\util.py')."""
    spellings = set()
    for path in root.rglob('*'):
        parts = path.relative_to(root).parts
        spellings.update('\\'.join(parts[i:]) for i in range(len(parts) - 1))
    return spellings


def _native_separators(harness, payload):
    """Strings spelling a fixture path with Windows separators (BACK-1586)."""
    if not hasattr(harness, 'windows_spellings'):
        harness.windows_spellings = _windows_spellings(harness.root)
    return [(where, value) for where, value in _strings(payload)
            if '\\' in value and any(needle in value for needle in harness.windows_spellings)]


@pytest.mark.parametrize('label', sorted(FIXTURE_REQUESTS))
def test_paths_use_posix_separators(harness, label):
    _, payload, _ = harness.answer(_request(harness, label))
    native = _native_separators(harness, payload)
    assert not native, f'{label}: a path written with Windows separators: {native[:3]}'


def test_the_posix_path_invariant_bites(harness):
    """Positive control: the needles are the fixture's own files spelled the Windows way, so
    a clean run on Linux is not a needle set that never matches. A regex escape is not one."""
    payload = {'results': [{'file': 'proj\\app.py'}], 'pattern': r'\d+\.py'}
    assert [w for w, _ in _native_separators(harness, payload)] == ['.results[0].file']


def _untyped_warnings(payload):
    """The ``meta.warnings`` entries of `payload` that name no ``type``."""
    meta = payload.get('meta') if isinstance(payload, dict) else None
    entries = meta.get('warnings') if isinstance(meta, dict) else None
    return [w for w in entries or []
            if not (isinstance(w, dict) and isinstance(w.get('type'), str) and w['type'])]


_WARNING_TYPE_REQUESTS = {**FIXTURE_REQUESTS, **WARNING_REQUESTS}


@pytest.mark.parametrize('label', _cases('warning_type', sorted(_WARNING_TYPE_REQUESTS)))
def test_every_warning_names_its_type(harness, label):
    argv = _request(harness, label, _WARNING_TYPE_REQUESTS)
    code, payload, err = harness.answer(argv)
    assert code == 0 and isinstance(payload, dict), f'{label}: exit {code}: {err[-300:]}'
    assert _untyped_warnings(payload) == [], f'{label}: a meta.warnings entry has no type'


def test_the_warning_type_invariant_bites(harness):
    """Positive control: an entry with only a code, or an empty type, is reported, and a typed
    one is not -- so a clean run is not a check that never sees an entry."""
    untyped = {'meta': {'warnings': [{'code': 'W-X-1', 'message': 'm'},
                                     {'type': '', 'message': 'm'},
                                     {'type': 'k', 'code': 'W-X-2', 'message': 'm'}]}}
    assert [w['message'] for w in _untyped_warnings(untyped)] == ['m', 'm']
    # Requests whose answers carry request warnings (a healthy answer has none since standing caveats became
    # meta.known_limits, BACK-3023): the callee walk's not-measured decline and the pressure report's decline.
    for label, argv in (('calls-walk', _RULE_BUDGET_CASES['calls']['walk']['argv']),
                        ('patches-pressure-home', _WARNING_TYPE_REQUESTS['patches-pressure-home'])):
        _, payload, _ = harness.answer(argv)
        assert payload['meta']['warnings'], f'the {label} request carries no warnings'


def test_the_abs_path_invariant_bites(harness):
    """Positive control: named by its absolute path, the target comes back that way, and
    the check above sees it -- so a clean relative run is not a needle that never matches."""
    code, payload, _ = harness.answer(['overview', str(harness.root / 'proj')])
    assert code == 0 and _path_leaks(harness, payload)


# --- Invariant 6: subcommand forms (BACK-1544) ---------------------------------------------

_SUBCOMMAND_ROWS = sorted(label for label, argv in FIXTURE_REQUESTS.items() if not _is_uri(argv))


@pytest.mark.parametrize('label', _cases('subcommand', _SUBCOMMAND_ROWS))
def test_subcommand_result_leaves_through_the_seam(harness, label):
    argv = _request(harness, label) + SUBCOMMAND_CUT_ARGV.get(label, [])
    name = argv[0]
    for fmt in ('json', 'text'):
        _, _, err, results = harness.run_subcommand(*argv, '--format', fmt)
        assert results, (
            f'reveal {name} --format {fmt} bypassed its shared result emitter '
            f'(cli/routing/subcommand.py), so a failed or cut answer goes unreported. '
            f'stderr: {err[-300:]}')
    # The envelope (BACK-906) under the subcommand's own name.
    code, payload, _ = harness.answer(argv)
    assert code == 0 and [f for f in _REQUIRED_FIELDS if f not in payload] == []
    if label == name:  # the noun's default answer
        declared = COMMANDS[name].declared_adapter
        expected = adapters_base.get_adapter_class(declared).RESULT_TYPE if declared else name
        # This fixture selects the catalog, rather than Claude's or Codex's single-session default.
        if name in ('claude', 'codex'):
            expected = f'{name}_session_list'
        assert payload['type'] == expected
    # A resource's subcommand conforms to the same contract version as its URI (BACK-1178: pack's said 1.0 to
    # pack://'s 1.1). Analysis nouns have no URI form to compare with.
    twin = FIXTURE_REQUESTS.get(f'{name}://')
    if twin:
        twin_code, twin_payload, _ = harness.answer(twin)
        assert twin_code == 0 and payload['contract_version'] == twin_payload['contract_version'], (
            f'reveal {name} and {name}:// disagree about the contract their payload conforms to')
    _, text, _, results = harness.run_subcommand(*argv, '--format', 'text')
    for entry in truncations_of(results[-1]):
        assert f"⚠ Truncated {entry['message']}" in text, (
            f"reveal {name}: the result records a cut of {entry['field']} that the text hides")


def test_the_subcommand_cut_invariant_bites(harness):
    """Positive control: with SUBCOMMAND_CUT_ARGV the fixture really cuts these
    subcommands' lists, so the text-disclosure check above is not vacuously green."""
    for label, extra in SUBCOMMAND_CUT_ARGV.items():
        _, text, _, results = harness.run_subcommand(*FIXTURE_REQUESTS[label], *extra, '--format', 'text')
        assert results and truncations_of(results[-1]), f'reveal {label} {extra}: nothing was cut'
        assert '⚠ Truncated ' in text


# --- Invariant 5: a cap, and its disclosure (BACK-1543, BACK-1059) ----------------------------

def _limit_answers(noun):
    """The answers a noun's declared ``limit`` reads ('*': every answer), or () when it declares none. Read from the
    declaration (ParamSpec.answers), never typed here."""
    cls = adapters_base.get_adapter_class(noun)
    spec = next((p for p in getattr(cls, 'PARAM_SPECS', None) or () if p.name == 'limit'), None)
    return () if spec is None else (spec.answers or ('*',))


def _capped_nouns():
    """Every current noun that declares ``limit``: registered, runnable and not retired."""
    return sorted(scheme for scheme in _registered()
                  if scheme not in NOT_RUNNABLE and scheme not in _retired('scheme') and _limit_answers(scheme))


def test_every_capped_answer_has_a_cap_row():
    """Each (noun, answer) its ``limit`` declaration reads has an OWN_CAP_REQUESTS row or a written exemption; a
    (noun, '*') exemption covers the noun's remaining answers. A row names the answer it covers, and that answer is
    one the noun's limit reads."""
    covered = {(_noun(argv), answer) for argv, answer in OWN_CAP_REQUESTS.values()}
    assert {label for label, _ in OWN_CAP_DERIVED} <= set(OWN_CAP_REQUESTS)
    for noun, answer in covered:
        assert answer in _limit_answers(noun), f'{noun}: --limit does not read {answer!r}'
    for noun, answer in OWN_CAP_EXEMPT:
        assert answer == '*' or answer in _limit_answers(noun), (noun, answer)
        assert (noun, answer) not in covered, f'{noun} {answer}: both a row and an exemption'
    missing = [(noun, answer) for noun in _capped_nouns() for answer in _limit_answers(noun)
               if (noun, answer) not in covered and (noun, answer) not in OWN_CAP_EXEMPT
               and (noun, '*') not in OWN_CAP_EXEMPT]
    assert missing == [], f'answers --limit caps with no OWN_CAP_REQUESTS row or OWN_CAP_EXEMPT reason: {missing}'


@pytest.mark.parametrize('label', sorted(OWN_CAP_REQUESTS))
def test_a_cap_row_answers_the_answer_it_names(harness, label):
    """The row's declared answer is the one it selects: its result type, or the view its argv selects."""
    argv, answer = OWN_CAP_REQUESTS[label]
    code, payload, err = harness.answer(_request(harness, label, _OWN_CAP_ARGV), '--limit', '0')
    assert code == 0 and isinstance(payload, dict) and not payload.get('error'), f'{label}: exit {code}: {err[-300:]}'
    if '=' in answer:
        name, _, value = answer.partition('=')
        assert argv[argv.index(f'--{name}') + 1] == value, (label, answer)
    elif answer != '*':
        assert payload['type'] == answer, (label, payload['type'], answer)


def _lists(obj, path=()):
    """(path, list) for every list in a result, two levels deep, meta excluded. A list's dict items are a level too,
    keyed by index: xlsx's search cuts each sheet's matches (sheet_results[0].matches)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == 'meta':
                continue
            if isinstance(value, list):
                yield path + (key,), value
                if len(path) < 1:
                    for index, item in enumerate(value):
                        if isinstance(item, dict):
                            yield from _lists(item, path + (key, index))
            elif isinstance(value, dict) and len(path) < 2:
                yield from _lists(value, path + (key,))


def _knob_cuts(harness, label):
    """{'<argv> --limit 1': ([shortened list paths], cut result, uncapped result, cut text)}: the row at --limit 1 and
    uncapped (--limit 0, the Caps row's no-cap value)."""
    argv = _request(harness, label, _OWN_CAP_ARGV)
    _, full, _ = harness.answer(argv, '--limit', '0')
    _, cut, _ = harness.answer(argv, '--limit', '1')
    _, text, _ = harness.text(argv, '--limit', '1')
    whole, part = dict(_lists(full)), dict(_lists(cut))
    shortened = sorted(p for p, v in whole.items() if p in part and len(part[p]) < len(v)
                       and (label, _dotted(p)) not in OWN_CAP_DERIVED)
    return {f"{shlex.join(argv)} --limit 1": (shortened, cut, full, text)}


def _names(path):
    """The field names a cut of the list at ``path`` may be recorded under: its key, or
    its dotted path when it is nested (git:// root's ``commits.recent``)."""
    return {str(path[-1]), _dotted(path)}


def _dotted(path):
    return '.'.join(map(str, path))


def _row_parents(cut, whole, path):
    for key in path[:-1]:
        if not isinstance(cut, dict) or not isinstance(whole, dict):
            return None, None
        cut, whole = cut.get(key), whole.get(key)
    return cut, whole


def _row_counts_match(cut, whole):
    if not isinstance(cut, dict) or not isinstance(whole, dict):
        return False
    rows, uncut = cut.get('rows'), whole.get('rows')
    if not isinstance(rows, list) or not isinstance(uncut, list):
        return False
    counts = [cut.get(key) for key in ('total', 'returned', 'omitted')]
    if any(type(count) is not int or count < 0 for count in counts):
        return False
    total, returned, omitted = counts
    return returned == len(rows) and total == returned + omitted == len(uncut)


def _intrinsic_row_bounds(cut, whole, path):
    """A bounded rows record discloses its own cut against the actual full probe."""
    if not path or path[-1] != 'rows':
        return False
    cut, whole = _row_parents(cut, whole, path)
    return _row_counts_match(cut, whole) and cut['omitted'] > 0


def _same_after_nested_row_cuts(cut, whole):
    """Only intrinsic pages may differ; ordinary lists and scalar values stay exact."""
    if not isinstance(cut, dict) or not isinstance(whole, dict):
        return cut == whole
    if cut.keys() != whole.keys():
        return False
    fields = {'rows', 'total', 'returned', 'omitted'}
    if fields.issubset(cut):
        if not _row_counts_match(cut, whole) or not _row_counts_match(whole, whole):
            return False
        if not all(_same_after_nested_row_cuts(row, original)
                   for row, original in zip(cut['rows'], whole['rows'])):
            return False
        return all(_same_after_nested_row_cuts(cut[key], whole[key]) for key in cut.keys() - fields)
    return all(_same_after_nested_row_cuts(value, whole[key]) for key, value in cut.items())


def _page(rows, total=None):
    total = len(rows) if total is None else total
    return {'rows': rows, 'total': total, 'returned': len(rows), 'omitted': total - len(rows)}


def test_nested_intrinsic_prefix_keeps_group_and_witness_order():
    whole = _page([{'members': _page(['a', 'b']), 'path': _page(['a', 'b', 'a']), 'label': 'first'},
                   {'members': _page(['c', 'd']), 'path': _page(['c', 'd', 'c']), 'label': 'second'}])
    cut = _page([{'members': _page(['a'], 2), 'path': _page(['a'], 3), 'label': 'first'}], 2)
    assert _same_after_nested_row_cuts(cut, whole)
    assert cut['rows'] != whole['rows'][:1]  # Nested pages differ while their evidence is a true prefix.
    assert not _same_after_nested_row_cuts(cut, {**whole, 'rows': list(reversed(whole['rows']))})


def test_overview_actual_nested_cycle_pages_keep_the_full_probe_prefix(harness):
    for label in ('first', 'second'):
        directory = harness.root / 'cycle-pages' / label
        directory.mkdir(parents=True)
        (directory / 'a.py').write_text('from .b import value\n', encoding='utf-8')
        (directory / 'b.py').write_text('from .a import value\nvalue=1\n', encoding='utf-8')
    _, full, _ = harness.answer(['overview', 'cycle-pages', '--limit', '20'])
    _, cut, _ = harness.answer(['overview', 'cycle-pages', '--limit', '1'])
    whole, part = full['map']['cycles'], cut['map']['cycles']
    assert whole['total'] == whole['returned'] == 2
    assert part['total'] == 2 and part['returned'] == 1
    assert part['rows'][0]['members']['rows'] == ['first/a.py']
    assert part['rows'][0]['members']['total'] == 2
    assert part['rows'][0]['path']['total'] == 3
    assert part['rows'] != whole['rows'][:1]
    assert _intrinsic_row_bounds(cut, full, ('map', 'cycles', 'rows'))
    assert _same_after_nested_row_cuts(part, whole)


@pytest.mark.parametrize('damage', ['order', 'missing', 'bool', 'negative', 'length', 'total', 'scalar', 'raw_list'])
def test_nested_intrinsic_prefix_rejects_changed_or_dishonest_evidence(damage):
    whole = _page([{'members': _page(['a', 'b']), 'label': 'first', 'raw': ['x', 'y']}])
    cut = _page([{'members': _page(['a'], 2), 'label': 'first', 'raw': ['x', 'y']}])
    row = cut['rows'][0]
    if damage == 'order':
        row['members']['rows'] = ['b']
    elif damage == 'missing':
        row['members'].pop('omitted')
    elif damage == 'bool':
        row['members']['returned'] = True
    elif damage == 'negative':
        row['members']['omitted'] = -1
    elif damage == 'length':
        row['members']['rows'] = []
    elif damage == 'total':
        row['members'].update(total=3, omitted=2)
    elif damage == 'scalar':
        row['label'] = 'changed'
    else:
        row['raw'] = ['x']
    assert not _same_after_nested_row_cuts(cut, whole)


def test_intrinsic_row_bounds_accept_only_measured_cut_population():
    whole = {'map': {'rows': ['a', 'b', 'c']}}
    cut = {'map': {'rows': ['a'], 'total': 3, 'returned': 1, 'omitted': 2}}
    assert _intrinsic_row_bounds(cut, whole, ('map', 'rows'))
    assert not _intrinsic_row_bounds({'rows': ['a']}, {'rows': ['a', 'b']}, ('rows',))
    assert not _intrinsic_row_bounds({'files': ['a']}, {'files': ['a', 'b']}, ('files',))


@pytest.mark.parametrize('field', ['total', 'returned', 'omitted'])
@pytest.mark.parametrize('value', [None, True, -1, '1'])
def test_intrinsic_row_bounds_reject_missing_or_invalid_counts(field, value):
    whole = {'rows': ['a', 'b', 'c']}
    cut = {'rows': ['a'], 'total': 3, 'returned': 1, 'omitted': 2}
    if value is None:
        cut.pop(field)
    else:
        cut[field] = value
    assert not _intrinsic_row_bounds(cut, whole, ('rows',))


@pytest.mark.parametrize('patch', [{'rows': []}, {'rows': None}, {'returned': 2}, {'omitted': 0},
                                  {'total': 4, 'omitted': 3}, {'total': 2, 'omitted': 1}])
def test_intrinsic_row_bounds_reject_wrong_lengths_or_dishonest_totals(patch):
    whole = {'rows': ['a', 'b', 'c']}
    cut = {'rows': ['a'], 'total': 3, 'returned': 1, 'omitted': 2, **patch}
    assert not _intrinsic_row_bounds(cut, whole, ('rows',))


@pytest.mark.parametrize('label', _cases('own_cap', sorted(OWN_CAP_REQUESTS)))
def test_a_cap_is_disclosed(harness, label):
    """Every list --limit 1 makes shorter is disclosed, in JSON and in the text render: a cut list must not read as the
    whole answer. A raw list is recorded with note_truncation and printed as '⚠ Truncated FIELD:'; a bounded rows record
    discloses itself with its counts."""
    hidden, unprinted = {}, {}
    for run, (shortened, cut, whole, text) in _knob_cuts(harness, label).items():
        disclosed = {entry.get('field') for entry in truncations_of(cut)}
        missed = [_dotted(path) for path in shortened
                  if not _names(path) & disclosed and not _intrinsic_row_bounds(cut, whole, path)]
        if missed:
            hidden[run] = missed
        printed_as = {entry.get('label') or entry.get('field') for entry in truncations_of(cut)}  # one note per label
        silent = [name for name in sorted(printed_as) if f'⚠ Truncated {name}: ' not in text]
        if silent:
            unprinted[run] = silent
    assert not hidden, (
        f'cut without saying so: {hidden}. Record it with note_truncation '
        f'(reveal/utils/results.py), or compose(..., cut_as=...)')
    assert not unprinted, f'the text render hides a recorded cut: {unprinted}'


@pytest.mark.parametrize('label', _cases('own_cap_prefix', sorted(OWN_CAP_REQUESTS)))
def test_a_cap_keeps_the_first_n(harness, label):
    """A cap cuts the answer: the capped list is the uncapped list's first N. A cap that
    bounds what is read instead (git walked 1 commit, then sorted it) answers a different
    question."""
    wrong = {}
    for run, (shortened, cut, full, _) in _knob_cuts(harness, label).items():
        whole, part = dict(_lists(full)), dict(_lists(cut))
        for path in shortened:
            if _intrinsic_row_bounds(cut, full, path):
                parent, uncut_parent = _row_parents(cut, full, path)
                matches = _same_after_nested_row_cuts(parent, uncut_parent)
            else:
                matches = part[path] == whole[path][:len(part[path])]
            if not matches:
                wrong[f"{run} {_dotted(path)}"] = (part[path], whole[path][:len(part[path])])
    assert not wrong, f'capped list is not the first N of the uncapped one: {wrong}'


@pytest.mark.parametrize('label', _cases('own_cap_total', sorted(OWN_CAP_REQUESTS)))
def test_a_disclosed_total_is_the_real_total(harness, label):
    """A cut says how many there are: the uncapped length, or at most it for a lower bound
    (``exact: false``, a walk that stopped one past the page)."""
    wrong = {}
    for run, (shortened, cut, full, _) in _knob_cuts(harness, label).items():
        whole = dict(_lists(full))
        for path in shortened:
            for entry in truncations_of(cut):
                if entry.get('field') not in _names(path):
                    continue
                real = len(whole[path])
                honest = (entry['total'] == real if entry.get('exact', True)
                          else entry['shown'] < entry['total'] <= real)
                if not honest:
                    wrong[f"{run} {_dotted(path)}"] = (
                        entry['total'], entry.get('exact', True), real)
    assert not wrong, f'disclosed (total, exact) vs the real length: {wrong}'


def test_the_own_cap_invariant_bites(harness):
    """Positive control: on wide/ --limit 1 really cuts a list of every row, so the three checks above are not
    vacuously green, and the cut text prints. Re-derived by running every row (BACK-2966): each one cuts."""
    cuts = {label: _knob_cuts(harness, label) for label in sorted(OWN_CAP_REQUESTS)
            if not _unrunnable(harness, OWN_CAP_REQUESTS[label][0])}
    bitten = [label for label, probes in cuts.items() if any(shortened for shortened, *_ in probes.values())]
    assert bitten == sorted(cuts), _unbitten_report(cuts, set(cuts) - set(bitten))
    printed = [label for label, probes in cuts.items() if any('⚠ Truncated ' in text for *_, text in probes.values())]
    assert set(printed) >= set(cuts) - {'overview'}, sorted(set(cuts) - set(printed))  # overview's rows disclose themselves


def _unbitten_report(cuts, missing):
    """What each probe of a row that was not bitten returned (BACK-1647: the bare list diff
    left four CI recurrences undiagnosable). Evaluated only when the assertion fails."""
    lines = []
    for label in sorted(missing):
        for run, (shortened, cut, full, _) in cuts.get(label, {}).items():
            lengths = lambda payload: {_dotted(path): len(items) for path, items in _lists(payload)}  # noqa: E731
            lines.append(f'{run}: shortened={shortened} list lengths: uncapped={lengths(full)} cut={lengths(cut)}')
            for name, payload in (('uncapped', full), ('cut', cut)):
                if not isinstance(payload, dict):
                    lines.append(f'  {name} payload is {payload!r} (the run printed no JSON object)')
                    continue
                scalars = {k: v for k, v in payload.items() if not isinstance(v, (list, dict))}
                detail = {key: payload[key] for key in ('metadata', 'edge_rule') if key in payload}
                lines.append(f'  {name}: {scalars} {detail}')
    return 'rows not bitten, and what their probes returned:\n' + '\n'.join(lines)


class _EmptyImporters:
    """The harness, except that the importers of wide/pkg/y.py come back empty (as on a worker whose
    import extraction failed): the failure that BACK-1647's CI recurrences looked like."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def answer(self, argv, *extra, **kwargs):
        code, payload, err = self._real.answer(argv, *extra, **kwargs)
        if list(argv) == OWN_CAP_REQUESTS['imports-importers-file'][0] and payload:
            payload = {**payload, 'importers': [], 'metadata': {**(payload.get('metadata') or {}), 'importers': 0}}
        return code, payload, err


def test_the_own_cap_failure_carries_what_the_probe_returned(harness):
    """BACK-1647: when a row is not bitten the assertion names the payload its probe returned,
    so a CI recurrence is diagnosable from the log alone (four recurrences were not)."""
    with pytest.raises(AssertionError) as raised:
        test_the_own_cap_invariant_bites(_EmptyImporters(harness))
    message = str(raised.value)
    assert 'imports wide --importers wide/pkg/y.py --limit 1: shortened=[]' in message
    assert "uncapped={" in message and "'importers': 0" in message and "'type': 'module_importers'" in message
    assert 'ast wide' not in message  # only the rows that were not bitten are reported


# --- Invariant 8: --stdin lines and their batch entries (BACK-1554, BACK-2707, BACK-3054) ----------------

def _expected_batch_status(code, payload):
    if code:
        return 'error'
    return 'not_applicable' if outcome_of(payload) == 'not_applicable' else 'success'


def _json_or_text(out):
    try:
        return json.loads(out)
    except ValueError:
        return out


# Every request of the table, failed and declined ones included, as one --stdin command line.
_STDIN_LINES = {**FIXTURE_REQUESTS, **{f'{label} (missing)': argv for label, argv in MISSING_REQUESTS.items()},
                **STDIN_REQUESTS}


@pytest.mark.parametrize('label', _cases('stdin', sorted(_STDIN_LINES)))
def test_a_stdin_line_answers_as_its_direct_request(harness, label):
    """Invariant 8a: ``reveal --stdin`` answers each command line as ``reveal LINE`` does, the same JSON and exit
    (COMMAND_MODEL 'Transports', BACK-2707). Run back to back, uncached: env:// reads os.environ, which other tests in
    the worker change."""
    argv = _request(harness, label, _STDIN_LINES)
    code, out, err, _ = harness.run_subcommand(*argv, '--format', 'json', cache=False)
    direct = _json_or_text(out)
    if label.endswith(' (missing)') or label in STDIN_REQUESTS:
        expected = 'error' if label.endswith(' (missing)') else 'not_applicable'
        assert _expected_batch_status(code, direct if isinstance(direct, dict) else None) == expected, (label, code)
    else:
        assert code == 0 and isinstance(direct, dict) and not direct.get('error'), f'{label}: exit {code}: {err[-300:]}'
    line_code, line_out, line_err = harness.run_stdin([shlex.join(argv)], '--format', 'json')
    (entry,) = json.loads(line_out)['results']
    assert entry['data'] == direct, f'{label}: the --stdin line answered differently from the request'
    assert entry['exit_code'] == code, f"{label}: the --stdin entry exited {entry['exit_code']}, the request {code}"
    assert line_code == code, f'{label}: the --stdin run exited {line_code}, the request {code} ({line_err[-200:]})'


# The bare resource URIs of the table and their missing twins.
_BATCH_LINES = {**{label: argv for label, argv in FIXTURE_REQUESTS.items() if _is_uri(argv) and len(argv) == 1},
                **{f'{label} (missing)': argv for label, argv in MISSING_REQUESTS.items()
                   if _is_uri(argv) and len(argv) == 1},
                **BATCH_REQUESTS}


def _batch(harness, uri):
    """(direct exit, direct JSON, batch exit, the one batch entry) for `uri`, run back to back."""
    code, payload, _ = harness.answer([uri], cache=False)
    batch_code, out, err = harness.run_stdin([uri], '--format', 'json')
    entries = json.loads(out)['results']
    assert len(entries) == 1, (entries, err)
    return code, payload, batch_code, entries[0]


@pytest.mark.parametrize('label', _cases('batch', sorted(_BATCH_LINES)))
def test_batch_answers_like_the_uri(harness, label):
    """Invariant 8b: a URI piped to --stdin gets the answer `reveal URI` gives, and a failure there is a failure here
    (BACK-1554); every entry exits as its direct request does (COMMAND_MODEL 'Transports', Scott 2026-11-17,
    BACK-2660) and its ``outcome`` is the one the answer states (``outcome_of``, BACK-3054)."""
    (uri,) = _request(harness, label, _BATCH_LINES)
    code, payload, batch_code, entry = _batch(harness, uri)
    expected = outcome_of(payload) if isinstance(payload, dict) else ('failed' if code else 'ok')
    assert entry['outcome'] == expected, f"{uri}: the entry says {entry['outcome']!r}, the URI answers {expected!r}"
    assert entry.get('data') == payload, f'{uri}: the entry answered differently from the URI'
    assert entry.get('exit_code') == code, f"{uri}: the entry exit {entry.get('exit_code')}, the URI {code}"
    assert batch_code == code, f'{uri}: the run exited {batch_code} for a {expected!r} entry, the URI {code}'


def test_the_document_answers_uri_lines_and_command_lines_alike(harness):
    """One document for any list: a command line, a URI with a flag and a bare URI are each answered as their direct
    request, in order, none of them an error row (BACK-3054; ``--batch`` took bare URIs only)."""
    lines = [shlex.join(FIXTURE_REQUESTS['ast']), 'git://proj/app.py --view history', 'json://proj/data.json']
    code, out, _ = harness.run_stdin(lines, '--format', 'json')
    rows = json.loads(out)['results']
    assert [row['request'] for row in rows] == lines
    assert [row['exit_code'] for row in rows] == [0, 0, 0] and code == 0, rows
    assert all(row['outcome'] == 'ok' and row['data']['type'] for row in rows)


def test_the_stdin_and_batch_invariants_bite(harness):
    """Positive control: invariants 8a and 8b compare successes, failures and a not-applicable answer, and the fixture
    answers are not empty, so equal answers are not vacuous."""
    for table in (_STDIN_LINES, _BATCH_LINES):
        statuses = {}
        for label, argv in table.items():
            if not _unrunnable(harness, argv):
                code, payload, _ = harness.answer(argv)
                statuses.setdefault(_expected_batch_status(code, payload), []).append(label)
        assert {'success', 'error', 'not_applicable'} <= set(statuses), statuses
    assert harness.answer(FIXTURE_REQUESTS['ast'])[1]['results'], 'ast proj found nothing: the fixture answer is empty'
    assert harness.answer(FIXTURE_REQUESTS['json://'])[1]['value'], 'json://proj/data.json is empty'


# BACK-2599: opt-in rule budget; other nouns can register cases at this same owner.
_RULE_BUDGET_CASES = {
    'calls': json.loads((Path(__file__).parent / 'fixtures' / 'calls_rule_text_back2599.json').read_text(encoding='utf-8')),
    # BACK-2685: Imports, Metrics and Overview adopt the pointer; their cases name the rule fields and read the full
    # sentences from the answer's own JSON (``detail_supported``: the view offers --detail full; ``full_text``: it asks).
    **json.loads((Path(__file__).parent / 'fixtures' / 'rule_text_back2685.json').read_text(encoding='utf-8')),
    # Patches (every view, the pressure view that replaced testability included): the test-path basis and the standing
    # caveats (advisory, best-effort target resolution) behind the pointer.
    **json.loads((Path(__file__).parent / 'fixtures' / 'patches_rule_text_back2599.json').read_text(encoding='utf-8')),
    # The remaining nouns (BACK-2599): each case names its rule fields; the full sentences are read from the answer's JSON.
    **json.loads((Path(__file__).parent / 'fixtures' / 'rule_budget_registry_back2599.json').read_text(encoding='utf-8')),
}
_RULE_BUDGET_STANDING = frozenset({'analysis_limit', 'scope_limit', 'derived_signal', 'implicit_exclusion',
                                   'not_measured', 'advisory', 'complexity_is_unweighted',
                                   'degraded_language_conformance'})


def _rule_value(payload, path):
    value = payload
    for key in path.split('.'):
        assert isinstance(value, dict) and key in value, f'pointer field missing from JSON: {path}'
        value = value[key]
    return value


def _assert_rule_pointer(text, payload, expected_fields, detail_supported):
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith('Rules: ')]
    assert len(lines) == 1, f'expected exactly one Rules: pointer, got {len(lines)}'
    pointer = lines[0]
    fields = tuple(pointer.partition('(')[2].partition(')')[0].split(', '))
    assert fields == expected_fields, f'pointer must name the actual rule fields: {fields}'
    assert '--format json' in pointer, 'pointer must name the JSON command option'
    assert ('--detail' in pointer) == detail_supported, 'detail hint must apply to this view'
    for path in fields:
        _rule_value(payload, path)


@pytest.mark.parametrize('noun,case', [(noun, case) for noun, cases in _RULE_BUDGET_CASES.items() for case in cases])
def test_rule_budget_pointer_names_existing_json_fields(harness, noun, case):
    expected = _RULE_BUDGET_CASES[noun][case]
    code, payload, _ = harness.answer(expected['argv'])
    text_code, text, _ = harness.text(expected['argv'])
    assert code == text_code == expected['exit']
    fields = tuple(expected['fields']) + (('meta.warnings',) if expected['standing'] else ())
    _assert_rule_pointer(text, payload, fields, expected['detail_supported'])


_RULE_BUDGET_RETROFIT = [(noun, case) for noun in ('imports', 'metrics', 'overview') for case in _RULE_BUDGET_CASES[noun]]


@pytest.mark.parametrize('noun,case', _RULE_BUDGET_RETROFIT)
def test_rule_budget_retrofit_text_points_and_json_keeps_the_rule(harness, noun, case):
    """BACK-2685: the text names where the rule is; the JSON still carries every full sentence, which the default
    text no longer repeats and --detail full prints."""
    expected = _RULE_BUDGET_CASES[noun][case]
    _, payload, _ = harness.answer(expected['argv'])
    _, text, _ = harness.text(expected['argv'])
    # ``sentences``: the leaf rule sentences when the pointer names parent objects (overview, BACK-2599).
    sentences = [_rule_value(payload, path) for path in expected.get('sentences', expected['fields'])]
    assert all(isinstance(s, str) and len(s) > 20 for s in sentences), sentences
    for sentence in sentences:
        assert (sentence in text) == bool(expected.get('full_text')), f'{case}: full rule in text: {sentence[:60]}'
    # Standing caveats stay verbatim in JSON and leave the text (a comparison's per-side caveat, merged in text as
    # 'base and head: ...', is checked without its side prefix).
    standing = [w['message'] for w in payload['meta']['warnings'] if w.get('type') in _RULE_BUDGET_STANDING]
    assert standing == expected['standing'], 'full standing caveats must remain verbatim in JSON'
    for message in standing:
        assert message.removeprefix('base: ').removeprefix('head: ') not in text, f'{case}: {message[:60]}'


_RULE_BUDGET_PATCHES = [('patches', case) for case in _RULE_BUDGET_CASES['patches']]


@pytest.mark.parametrize('noun,case', _RULE_BUDGET_PATCHES)
def test_rule_budget_patches_text_points_and_json_keeps_the_rule(harness, noun, case):
    """BACK-2599: the default text no longer repeats the test-path basis of a selected project or the standing
    caveats; the JSON keeps each verbatim in its own field, and the scope line keeps the policy and the scanned count."""
    expected = _RULE_BUDGET_CASES[noun][case]
    _, payload, _ = harness.answer(expected['argv'])
    _, text, _ = harness.text(expected['argv'])
    for path, value in expected['fields'].items():
        assert _rule_value(payload, path) == value, f'full JSON rule changed: {path}'
        for sentence in value if isinstance(value, list) else [value]:
            assert sentence not in text, f'{case}: default text repeats the rule: {sentence}'
    standing = [w['message'] for w in payload['meta']['warnings'] if w.get('type') in _RULE_BUDGET_STANDING]
    assert standing == expected['standing'], 'full standing caveats must remain verbatim in JSON'
    for sentence in standing:
        assert sentence not in text, f'{case}: default text repeats the standing caveat: {sentence}'
    scope = payload['test_scope']
    assert f"Test scope: {scope['rule']} ({scope['files_scanned']} test files scanned)" in text


_RULE_BUDGET_REGISTRY = [(noun, case) for noun, cases in json.loads(
    (Path(__file__).parent / 'fixtures' / 'rule_budget_registry_back2599.json').read_text(encoding='utf-8')).items()
    for case in cases]


@pytest.mark.parametrize('noun,case', _RULE_BUDGET_REGISTRY)
def test_rule_budget_registry_text_points_and_json_keeps_the_rule(harness, noun, case):
    """BACK-2599: neither stdout nor stderr repeats a rule sentence or a standing caveat the pointer names; the JSON
    keeps each one verbatim."""
    expected = _RULE_BUDGET_CASES[noun][case]
    _, payload, _ = harness.answer(expected['argv'])
    _, text, err = harness.text(expected['argv'])
    for path in expected['fields']:
        value = _rule_value(payload, path)
        for sentence in value if isinstance(value, list) else [value]:
            assert isinstance(sentence, str) and len(sentence) > 20, (path, sentence)
            assert sentence not in text and sentence not in err, f'{case}: answer repeats the rule: {sentence[:60]}'
    standing = [w['message'] for key in ('meta', '_meta') for w in (payload.get(key) or {}).get('warnings', [])
                if w.get('type') in _RULE_BUDGET_STANDING]
    assert standing == expected['standing'], 'full standing caveats must remain verbatim in JSON'
    for message in standing:
        assert message not in text and message not in err, f'{case}: {message[:60]}'


def test_rule_budget_pack_default_points_and_names_the_next_step(harness):
    """pack without --architecture or --focus: the standing notice (it ranks by filename/entry-point heuristics and
    recency) was a stderr warning; it is the Rules pointer plus a next step naming the two flags (BACK-2599)."""
    _, text, err = harness.text(['pack', 'proj'])
    lines = text.splitlines()
    assert 'Rules: --format json (meta.relevance_warning)' in lines
    assert ('Ranked by file name and recency only; --architecture ranks by import fan-in, '
            '--focus PATTERN by graph relevance') in lines  # BACK-2859: the pointer alone said nothing
    assert 'Warning:' not in err, err
    _, focused, focused_err = harness.text(['pack', 'proj', '--focus', 'app'])
    assert 'Ranked by file name' not in focused and 'meta.relevance_warning' not in focused and not focused_err  # control


# The one check across every noun's default answer (BACK-2599; teaching T1 decision D1: cases at this owner, no new
# conformance column). A rule sentence is a JSON string at a ``rule``/``*_rule`` key (or the ``text`` of a ``*_rule``
# object), ``known_limits``, ``reading_note``, ``relevance_warning`` or a test-path ``basis``.
_RULE_SENTENCE_KEY = re.compile(r'(?:^|_)rule$|^known_limits$|^reading_note$|^relevance_warning$|^basis$')
# Rule sentences a default answer prints by design beside its pointer (BACK-2599 note #1: facts of this request).
_RULE_BUDGET_VISIBLE = {
    'map.entry_point_filter.rule': 'overview prints the entrypoint predicate with its counts (rules R1)',
}
# Acquisition-proof receipts: claude and codex record how their catalog proof counts operations
# (meta.session_catalog.count_rule). Their text prints no rule; whether such a receipt is an answer's counting rule
# that needs a pointer is a cross-noun question left to the manager (rules R2 report, D19), so it is not a rule here.
_RULE_BUDGET_RECEIPTS = ('meta.session_catalog.',)


def _rule_sentences(node, path=''):
    """(dotted path, sentence) for every rule sentence in a JSON answer."""
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for key, value in items:
        here = f'{path}[{key}]' if isinstance(key, int) else f'{path}.{key}' if path else key
        rule_key = isinstance(key, str) and bool(_RULE_SENTENCE_KEY.search(key))
        if isinstance(value, str):
            if (rule_key or (key == 'text' and re.search(r'(?:^|_)rule$', path.rpartition('.')[2]))) and len(value) > 20:
                yield here, value
        elif isinstance(value, list) and rule_key and value and all(isinstance(item, str) for item in value):
            yield from ((f'{here}[{i}]', item) for i, item in enumerate(value) if len(item) > 20)
        else:
            yield from _rule_sentences(value, here)


def _assert_rule_budget(payload, text, err):
    """No rule sentence or standing caveat is printed in full; a Rules pointer appears if and only if the answer has
    one, and it names a field that holds (or whose sentence contains) each one."""
    sentences = [(path, sentence) for path, sentence in _rule_sentences(payload)
                 if not path.startswith(_RULE_BUDGET_RECEIPTS)]
    standing = [(f'{key}.warnings', w['message']) for key in ('meta', '_meta')
                for w in (payload.get(key) or {}).get('warnings', [])
                if isinstance(w, dict) and w.get('type') in _RULE_BUDGET_STANDING and w.get('message')]
    for path, sentence in sentences + standing:
        if path not in _RULE_BUDGET_VISIBLE and not path.endswith(tuple(f'.{v}' for v in _RULE_BUDGET_VISIBLE)):
            assert sentence not in text and sentence not in err, f'printed in full: {path}: {sentence[:60]}'
    pointers = [line.strip() for line in text.splitlines() if line.strip().startswith('Rules: ')]
    assert len(pointers) == (1 if sentences or standing else 0), f'Rules pointers {pointers} for {len(sentences + standing)} rules'
    if not pointers:
        return
    named = pointers[0].partition('(')[2].partition(')')[0].split(', ')
    covered = [value for value in (_pointer_value(payload, f) for f in named) if value is not None]
    for path, sentence in sentences + standing:
        under = any(path == f or path.startswith((f'{f}.', f'{f}[')) for f in named)
        within = any(sentence in json.dumps(value, ensure_ascii=False) for value in covered)
        assert under or within, f'the pointer {named} names no field holding {path}'


def _pointer_value(payload, path):
    value = payload
    for key in path.split('.'):
        value = value.get(key) if isinstance(value, dict) else None
    return value


# A request that asks for --detail full asks for the full rule text (test_rule_budget_detail_keeps_full_sentences).
@pytest.mark.parametrize('label', _cases('rule_budget', sorted(
    label for label, argv in FIXTURE_REQUESTS.items() if '--detail' not in argv)))
def test_rule_budget_every_default_answer_points_or_prints_no_rule(harness, label):
    argv = _request(harness, label)
    code, payload, _ = harness.answer(argv)
    _, text, err = harness.text(argv)
    assert code == 0 and isinstance(payload, dict), f'{label}: exit {code}'
    _assert_rule_budget(payload, text, err)


@pytest.mark.parametrize('damage', ['full-sentence', 'no-pointer', 'stray-pointer', 'wrong-field'])
def test_rule_budget_negative_check_bites(harness, damage):
    """Positive control: the check fails each way an answer can break the budget."""
    _, payload, _ = harness.answer(['surface', 'proj'])
    _, text, err = harness.text(['surface', 'proj'])
    _assert_rule_budget(payload, text, err)
    if damage == 'full-sentence':
        text += payload['meta']['known_limits'][0] + '\n'
    elif damage == 'no-pointer':
        text = '\n'.join(line for line in text.splitlines() if not line.startswith('Rules: '))
    elif damage == 'stray-pointer':
        payload = {'meta': {'warnings': []}}
    else:
        text = text.replace('meta.known_limits', 'meta.elsewhere')
    with pytest.raises(AssertionError):
        _assert_rule_budget(payload, text, err)


def test_patches_pressure_header_names_no_retiring_noun(harness):
    """--view pressure answered under the header 'Testability: <path>', the retiring noun's name (teaching T1 bug 2)."""
    _, text, _ = harness.text(['patches', 'proj', '--view', 'pressure'])
    assert not text.startswith('Testability:'), text.splitlines()[0]
    assert text.startswith('Patch Pressure: proj'), text.splitlines()[0]


@pytest.mark.parametrize('case', ['callers', 'not-found', 'callees', 'walk', 'rank'])
def test_rule_budget_default_omits_long_sentences(harness, case):
    expected = _RULE_BUDGET_CASES['calls'][case]
    _, text, _ = harness.text(expected['argv'])
    values = [v for value in expected['fields'].values() for v in (value if isinstance(value, list) else [value])]
    for sentence in values + expected['standing']:
        assert sentence not in text, f'default text repeats the full standing rule: {sentence}'


@pytest.mark.parametrize('case', _RULE_BUDGET_CASES['calls'])
def test_rule_budget_full_json_facts_are_verbatim(harness, case):
    expected = _RULE_BUDGET_CASES['calls'][case]
    _, payload, _ = harness.answer(expected['argv'])
    for path, sentence in expected['fields'].items():
        assert _rule_value(payload, path) == sentence, f'full JSON rule changed: {path}'
    actual = [w['message'] for w in payload['meta']['warnings'] if w.get('type') in _RULE_BUDGET_STANDING]
    assert actual == expected['standing'], 'full standing caveats must remain verbatim in JSON'


def test_rule_budget_detail_keeps_full_sentences(harness):
    expected = _RULE_BUDGET_CASES['calls']['detail']
    code, text, _ = harness.text(expected['argv'])
    assert code == 0
    values = [v for value in expected['fields'].values() for v in (value if isinstance(value, list) else [value])]
    for sentence in values + expected['standing']:
        assert sentence in text, f'detail lost the full standing rule: {sentence}'


@pytest.mark.parametrize('damage', ['drop-pointer', 'drop-json-rule', 'rename-json-rule'])
def test_rule_budget_guard_bites(harness, damage):
    expected = _RULE_BUDGET_CASES['calls']['callers']
    _, text, _ = harness.text(expected['argv'])
    _, payload, _ = harness.answer(expected['argv'])
    fields = ('walk_rule.text', 'meta.known_limits')  # the standing caveats are known limits (BACK-3023)
    _assert_rule_pointer(text, payload, fields, False)  # positive control first
    broken = copy.deepcopy(payload)
    if damage == 'drop-pointer':
        text = '\n'.join(line for line in text.splitlines() if not line.startswith('Rules: '))
        message = 'exactly one Rules:'
    else:
        rule = broken.pop('walk_rule')
        if damage == 'rename-json-rule':
            broken['renamed_rule'] = rule
        message = 'pointer field missing from JSON'
    with pytest.raises(AssertionError, match=message):
        _assert_rule_pointer(text, broken, fields, False)


@pytest.mark.parametrize('detail', [False, True])
def test_rule_budget_missing_callee_detail_uses_request_not_rows(harness, detail):
    argv = ['calls', 'proj', '--callees', 'missing', '--depth', '2'] + (['--detail', 'full'] if detail else [])
    code, payload, _ = harness.answer(argv)
    text_code, text, _ = harness.text(argv)
    assert code == text_code == 2
    assert payload['definitions'] == []  # row contents cannot reveal whether --detail was requested
    sentence = payload['walk_rule']['text']
    assert (sentence in text) == detail, 'full rule must follow the request even without definition rows'


@pytest.mark.parametrize('code', ['W-CALLS-10', 'W-CALLS-12'])
def test_rule_budget_keeps_request_specific_uncertainty(harness, code):
    from reveal.adapters.calls.renderer import render_calls_structure
    _, payload, _ = harness.answer(['calls', 'proj', '--callers', 'helper'])
    payload = copy.deepcopy(payload)
    warning = {'type': 'not_measured', 'code': code, 'message': f'Request-specific uncertainty: {code}'}
    payload['meta']['warnings'].append(warning)
    before = json.dumps(payload, sort_keys=True)
    out = StringIO()
    with redirect_stdout(out):
        render_calls_structure(payload, 'text')
    assert out.getvalue().count(warning['message']) == 1, 'request-specific uncertainty must stay visible once'
    assert json.dumps(payload, sort_keys=True) == before, 'text rendering must not mutate JSON facts'


# -- reserved envelope field types (BACK-2887) -----------------------------------------
# OUTPUT_CONTRACT reserves five optional top-level fields with fixed JSON types so callers
# never branch on `isinstance(x, dict)` vs `str`. 1.0 freezes the envelope (D16).

_RESERVED_FIELD_CHECKS = {
    'metadata': ('dict', lambda v: v is None or isinstance(v, dict)),
    'query': ('dict', lambda v: v is None or isinstance(v, dict)),
    'next_steps': ('list[str]', lambda v: v is None or (isinstance(v, list) and all(isinstance(x, str) for x in v))),
    'status': ('dict', lambda v: v is None or isinstance(v, dict)),
    'issues': ('list[dict]', lambda v: v is None or (isinstance(v, list) and all(isinstance(x, dict) for x in v))),
}


def _assert_reserved_field_types(payload, label):
    assert isinstance(payload, dict), f'{label}: expected JSON object'
    for field, (expected, check) in _RESERVED_FIELD_CHECKS.items():
        if field in payload:
            value = payload[field]
            assert check(value), (
                f'{label}: reserved envelope field {field!r} must be {expected} (or None), '
                f'got {type(value).__name__}: {value!r}'
            )


@pytest.mark.parametrize('label', sorted(FIXTURE_REQUESTS))
def test_reserved_envelope_field_types(harness, label):
    """The printed answer, and every result the request recorded on its way out."""
    code, out, _, results = harness.run_subcommand(*_request(harness, label), '--format', 'json')
    assert code == 0 and results, f'{label}: exit {code}, {len(results)} recorded results'
    _assert_reserved_field_types(json.loads(out), label)
    for idx, result in enumerate(results):
        if isinstance(result, dict):
            _assert_reserved_field_types(result, f'{label}[{idx}]')


def test_reserved_envelope_field_types_on_search_answers(harness):
    """Search/filter answers that set `query` directly (not reached by the fixture requests)."""
    for label, argv in (
        ('help_search', ['help', '--match', 'calls']),
        ('ast_where', ['ast', 'proj', '--where', 'kind==function']),
        ('markdown_where', ['markdown', 'proj', '--where', 'title~=Doc']),
    ):
        code, payload, _ = harness.answer(argv)
        assert code == 0, label
        _assert_reserved_field_types(payload, label)
        assert isinstance(payload.get('query'), dict), f'{label}: no query object to check'


@pytest.mark.parametrize('field, bad', [
    ('query', 'complexity>10'),
    ('next_steps', [{'question': 'q', 'command': 'c'}]),
    ('metadata', ['not-a-dict']),
    ('status', 'ok'),
    ('issues', ['not-a-dict']),
])
def test_the_reserved_field_type_invariant_bites(field, bad):
    with pytest.raises(AssertionError, match=f'reserved envelope field {field!r}'):
        _assert_reserved_field_types({'type': 'sample', field: bad}, 'probe')
