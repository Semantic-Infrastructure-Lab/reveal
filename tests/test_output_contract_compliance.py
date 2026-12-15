"""Adapter contract harness (BACK-1513): every registered adapter, one fixture tree,
invariants checked on the result dict.

The adapter set comes from the registry, never from a hand-written list. A new adapter
fails ``test_every_registered_adapter_is_covered`` until it gets a ``FIXTURE_URIS`` row (how
to run it here) or a ``NOT_RUNNABLE`` reason. This file used to hold one hand-written class
per adapter (15 of 35). An adapter nobody listed was never checked, which is the opt-in
failure mode BACK-1363 describes.

Each run goes through ``handle_uri`` with ``--format json`` from a temp cwd, using a
relative URI. That is the same result dict the CLI and MCP produce. Runs are hermetic: HOME
points at a fixture home, and so does every adapter class attribute holding a ``Path``
under the real home (``CodexAdapter.CODEX_DB``, ``ClaudeAdapter.CONVERSATION_BASE``, ...),
since those are resolved once at import. The fixture home holds a Claude projects
directory with one session and a Codex session DB with two, so claude:// and codex:// return
a real answer, with a list for --since and --head to act on. Without them their result is an error, and a contract check on an error envelope
proves nothing about the adapter's normal output. Invariants:

1. ``contract``: Output Contract fields are present, and ``type`` is one the schema declares.
2. ``missing``: a nonexistent resource exits nonzero. It is never a clean empty answer
   (BACK-1321).
3. ``error_exit``: a result carrying a top-level ``error`` exits nonzero. An error must not
   read as success. The router enforces this for every adapter since BACK-1059
   (``cli/routing/uri._emit_result``); the fixture runs below are normally clean, so
   the error paths themselves are pinned in ``tests/test_result_outcome.py``.
4. ``abs_path``: no string in the result contains the fixture root's absolute path. The
   input was relative, so an absolute path is a leak (BACK-1366). The subcommand forms are held to the same rule (``subcommand_abs_path``):
   their runners resolved the target before the adapter saw it, so ``reveal trace proj``
   leaked every frame's file where ``trace://proj`` leaked none.
   ``test_the_abs_path_invariant_bites`` checks that an absolute input is still caught.
5. ``truncation``: every list that ``--head 1`` makes shorter is disclosed as a
   ``truncated`` meta warning naming it (``note_truncation``), and the text render prints
   it (BACK-1059). A cut list must not read as the whole answer.
6. ``subcommand``: every ``reveal <name>`` that answers a query (the ``COMMANDS``
   registry, run through ``main``) prints its result through
   ``cli/routing/subcommand.emit_subcommand_result``, and every cut that result records is
   printed in its text output. Runners that built their own output never checked the
   outcome, so slice 2 of BACK-1059 silently dropped ``reveal overview``'s cut line
   (BACK-1544). ``SUBCOMMAND_CUT_ARGV`` makes the fixture cut real lists, and
   ``test_the_subcommand_cut_invariant_bites`` checks that it does.
7. ``own_cap``: every list an adapter's own cap knob makes shorter is disclosed. The knob is
   the key its ``CLI_QUERY_FLAGS['all']`` lifts, or a ``top``/``limit`` its schema declares;
   the adapter runs on the wider ``wide/`` tree with the knob at 1 and uncapped. A cap the
   adapter applies itself is a ``[:N]`` the router never sees, so ``--head`` (invariant 5)
   can't expose it: ``stats://?hotspots=true&top=2`` showed 2 of 43 hotspot files as the
   whole list (BACK-1543). ``test_the_own_cap_invariant_bites`` checks that it cuts.
   The cut must also be honest: the capped list is the first N of the uncapped one (git's
   ``?sort=date&limit=1`` listed the newest commit, sorted after the walk stopped), and a
   disclosed ``total`` is the uncapped length, or at most it when ``exact`` is false
   (xlsx said ``total_matches: 3`` where 684 matched) (BACK-1547).
   A bounded ``rows`` record can disclose its cut intrinsically when strict integer
   ``total``/``returned``/``omitted`` counts match the rows and the actual full probe.
   Raw lists still require the existing ``note_truncation`` disclosure.
8. ``failure``: a query that fails on a missing resource reads the same whether the adapter
   returned the error or raised it: the error once, on stderr, in text; a JSON envelope
   with the Output Contract fields and the current ``contract_version``; ``--also-json``
   written. A raise used to print twice, carry ``contract_version`` 1.0 and skip
   ``--also-json`` (BACK-1553). ``test_the_failure_invariant_bites`` checks that both kinds
   are compared.
9. ``batch``: ``--stdin --batch`` answers each URI as ``reveal URI`` does: the entry's ``data``
   is the same result, and its status is ``error`` exactly when the URI form exits nonzero
   (``not_applicable`` when it declines). Batch built each adapter itself from the whole URI
   and called only get_structure(), so ast:// found nothing on any path, env://HOME listed
   the whole environment, and a failed query counted as successful with exit 0 (BACK-1554).
   ``test_the_batch_invariant_bites`` checks that every status is compared.
10. ``posix_path``: no string in a result spells a fixture path with Windows separators
   (``proj\\app.py``, ``pkg\\util.py``); paths are written with ``/`` on every OS (BACK-1586).
   Only Windows CI can produce a violation, so this invariant has no strict-xfail list: on
   Linux an entry would XPASS. ``test_the_posix_path_invariant_bites`` checks the needles.

11. ``warning_type``: every ``meta.warnings`` entry of every fixture run names its kind in a
   ``type`` key (``code`` is the optional catalog id beside it). ``outcome_of``, ``note_warning``'s
   dedupe and the renderers' skip lists all read ``type``; an entry with only a ``code`` is
   invisible to them (BACK-2282c, BACK-2148). ``WARNING_URIS`` adds the runs that carry
   warnings the plain fixture URIs do not, and ``test_the_warning_type_invariant_bites``
   checks that an untyped entry is caught.

Violations that exist today are listed in ``KNOWN_VIOLATIONS`` as strict xfails, each
naming its task. A fix makes its case XPASS, which fails the run until the entry is
deleted. The list can only shrink.

Not covered yet (BACK-1513 follow-ups): caps with no knob (a hard-coded ``[:20]``, which
invariant 7 can't vary) and consumed flags (BACK-1514).
"""

import copy
import json
import os
import re
import shutil
import sqlite3
import subprocess
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

from reveal import adapters  # noqa: F401  (registers every adapter)
from conftest import production_schemes
from reveal.adapters import base as adapters_base
from reveal.cli import invocation
from reveal.cli.defaults import _default_args
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing import subcommand as subcommand_seam
from reveal.cli.routing import uri as uri_seam
from reveal.cli.routing.uri import handle_uri
from reveal.main import main
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.results import outcome_of, truncations_of

pytestmark = pytest.mark.contract

# How to run each adapter against the fixture (paths relative to its root). A URI that
# names 'proj' reads the fixture tree and is subject to the abs_path invariant; the rest
# read host state (made hermetic by an empty HOME).
FIXTURE_URIS = {
    'architecture': 'architecture://proj',
    'ast': 'ast://proj',
    'calls': 'calls://proj?target=helper',
    'classify': 'classify://proj',
    'contracts': 'contracts://proj',
    'depends': 'depends://proj',
    'deps': 'deps://proj',
    'diff': 'diff://proj/app_old.py:proj/app.py',
    'git': 'git://proj/app.py',
    'imports': 'imports://proj',
    'json': 'json://proj/data.json',
    'markdown': 'markdown://proj',
    'metrics': 'metrics://proj',
    'overview': 'overview://proj',
    'pack': 'pack://proj',
    'patches': 'patches://proj/tests',
    'sqlite': 'sqlite://proj/app.db',
    'stats': 'stats://proj',
    'surface': 'surface://proj',
    'testability': 'testability://proj',
    'trace': 'trace://proj?from=main',
    'xlsx': 'xlsx://proj/data.xlsx',
    'claude': 'claude://sessions',
    'codex': 'codex://',
    'env': 'env://',
    'help': 'help://',
    'nginx': 'nginx://',
    'reveal': 'reveal://',
}

NOT_RUNNABLE = {
    'autossl': 'reads certbot renewal logs on a server',
    'cpanel': 'needs a live cPanel server',
    'domain': 'needs live DNS',
    'letsencrypt': 'reads /etc/letsencrypt on a server',
    'mysql': 'needs a live MySQL server',
    'ssl': 'needs a live TLS endpoint',
}

# Where 'scheme://nonexistent' is not a well-formed request of that adapter. git reads the
# repository from the cwd; outside one it declines as not-applicable, which exits 0 by
# design (tests/test_routing.py::test_not_applicable_exits_zero_not_one).
MISSING_URIS = {
    'diff': 'diff://nonexistent_zz_1513.py:nonexistent_zz_1513b.py',
    'trace': 'trace://nonexistent_zz_1513?from=main',
}

KNOWN_VIOLATIONS: dict = {}

# How to run each `reveal <name>` against the fixture (invariant 6). Every COMMANDS entry
# needs a row here or a NOT_A_QUERY reason.
SUBCOMMAND_ARGV = {
    'claude': ['sessions', '--base-path', 'home/.claude/projects'],
    'codex': ['sessions'],
    'git': ['.'],
    'ast': ['proj'],
    'json': ['proj/data.json'],
    'sqlite': ['proj/app.db'],
    'xlsx': ['proj/data.xlsx'],
    'env': [],  # the listing, as env:// (FIXTURE_URIS): the empty HOME keeps it hermetic
    'diff': ['proj/app_old.py', 'proj/app.py'],  # the pair FIXTURE_URIS names, one word per side (BACK-2214)
    'help': [],  # the index, help's own result type; the search's cut is test_help_match_back2773's (BACK-2773)
    'markdown': ['proj'],
    'architecture': ['proj'],
    'calls': ['proj', '--target', 'main'],
    'check': ['proj'],
    'contracts': ['proj'],
    'deps': ['proj'],
    'health': ['proj'],
    'imports': ['proj'],
    'metrics': ['proj'],
    'overview': ['proj'],
    'pack': ['proj'],
    'patches': ['proj'],
    'review': ['proj'],
    'surface': ['proj'],
    'testability': ['proj'],
    'trace': ['proj', '--from', 'main'],
}

# Subcommands whose input names no path, so an absolute ``source`` is the configured store, not a leak of a relative
# input (the URI half of the invariant likewise checks only ``://proj`` URIs).
NO_PATH_INPUT = {
    'codex': 'the resource names a Codex session or resource; the source is the configured state DB',
    'env': 'the resource names an environment variable; values are the process environment (HOME is the harness\'s)',
}

NOT_A_QUERY = {
    'dev': 'developer tooling (scaffold, config inspection), not an answer about a target',
    'offline': 'prepares grammars for offline use, not an answer about a target',
    'scaffold': 'writes template files, not an answer about a target',
}

# Flags that make the small fixture cut a list, so the text-disclosure half of invariant 6
# is not vacuously green.
SUBCOMMAND_CUT_ARGV = {
    'check': ['--severity', 'low', '--max-items', '1'],
}

# Invariant 7 runs each adapter that has a cap knob on the wider tree: its FIXTURE_URIS row
# with 'proj' read as 'wide', plus any other views listed here (a view is where a list, and
# the knob that caps it, lives: calls:// ranks only under ?uncalled or ?rank=).
OWN_CAP_URIS = {
    'calls': ['calls://wide?rank=callers'],
    'depends': ['depends://wide/pkg/y.py'],
    # history newest-first, the same file oldest-first (a sort must see every commit, not
    # the ones walked before the limit), and the repository view's recent commits, branches
    # and tags
    'git': ['git://wide/app.py?type=history', 'git://wide/app.py?type=history&sort=date',
            'git://.'],
    'imports': ['imports://wide?rank=fan-in'],
    'metrics': ['metrics://wide?hotspots=true'],
    'stats': ['stats://wide?hotspots=true'],
    'xlsx': ['xlsx://wide/data.xlsx?sheet=Sheet', 'xlsx://wide/data.xlsx?search=n'],
}

# Invariant 9 compares each adapter's fixture and missing URIs through --batch, plus these: a
# not-applicable answer (the fixture home has no tests), so a declined query is compared too.
BATCH_URIS = {
    'testability': ['testability://home'],
}

# Invariant 11 runs these as well as every FIXTURE_URIS row: queries whose results carry the
# warnings a plain run does not. ?uncalled is retired (a retired_spelling entry) and adds the
# derived-signal and exclusion caveats; the fixture home has no tests, so testability://home
# declines as not applicable.
WARNING_URIS = [
    'calls://proj?rank=callers',
    'testability://home',
]

_REQUIRED_FIELDS = ['contract_version', 'type', 'source', 'source_type']
_UNSET = object()
_VALID_SOURCE_TYPES = {'file', 'directory', 'database', 'runtime', 'network'}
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


def _cases(invariant, schemes):
    """Parametrize `schemes`, marking known violators as strict xfails."""
    params = []
    for scheme in schemes:
        task = KNOWN_VIOLATIONS.get((invariant, scheme))
        marks = [pytest.mark.xfail(strict=True, reason=f'{task}: known violation')] if task else []
        params.append(pytest.param(scheme, marks=marks, id=scheme))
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
    # Two sessions, so --head/--max-items on codex:// have a list to cut (BACK-1604).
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
    if shutil.which('git'):  # the root is the repo: git:// resolves it from the cwd
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
                   GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com')

        def git(*cmd, day=1):
            # A day apart, so a date sort has one right answer (invariant 7's prefix rule).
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
    """Two or more of everything a cap knob cuts (invariant 7): hotspot files, complex
    functions, callers, imports, modules, patches, JSON items, sheet rows, commits. Kept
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
    for i in range(3):
        (wide / f'doc{i}.md').write_text(f'# Doc {i}\n\n## One\n\n## Two\n', encoding='utf-8')
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        for i in range(4):
            wb.active.append([f'n{i}', i])
        wb.create_sheet('second').append(['k'])
        wb.save(str(wide / 'data.xlsx'))
    except ImportError:
        pass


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

    def run_raw(self, uri, **flags):
        """(exit code, stdout, stderr) for `uri` with CLI `flags`, run once and cached."""
        key = (uri, tuple(sorted(flags.items())))
        if key not in self._cache:
            self._cache[key] = self._invoke(uri, **flags)
        return self._cache[key]

    def _invoke(self, uri, **flags):
        out, err, code = StringIO(), StringIO(), 0
        with self._hermetic(), redirect_stdout(out), redirect_stderr(err):
            try:
                handle_uri(uri, None, _default_args(**flags))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def run(self, uri, **flags):
        """(exit code, parsed JSON or None, stderr) for `uri` with --format json."""
        code, out, err = self.run_raw(uri, format='json', **flags)
        try:
            payload = json.loads(out)
        except ValueError:
            payload = None
        return code, payload, err

    def run_subcommand(self, *argv, cache=True):
        """(exit code, stdout, stderr, results) for the command line `reveal <argv>` through ``main``.

        ``results`` are the result dicts that reached ``emit_subcommand_result``, seen at its ``outcome_of`` call (or
        the URI seam's ``announce_outcome``); empty when the runner printed its output some other way. An answer is
        cached under the retirement stage it ran at, so a test at the note stage (``until_cut``) cannot warm an answer
        a test at the cut reads; a refused request is never cached, so each test that makes one is refused itself and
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

    def run_batch(self, uri):
        """(URI-form exit code, URI-form JSON, batch exit code, the one batch entry) for `uri`
        run as `reveal URI --format json` and piped to `reveal --stdin --batch --format json`.
        The two run back to back, not from the cache: env:// reads os.environ, which other
        tests in the worker change between an earlier cached run and this one."""
        key = ('--batch', uri)
        if key not in self._cache:
            direct_code, direct_out, _ = self._invoke(uri, format='json')
            try:
                direct = json.loads(direct_out)
            except ValueError:
                direct = None
            out, err, code = StringIO(), StringIO(), 0
            with self._hermetic(), redirect_stdout(out), redirect_stderr(err), \
                    pytest.MonkeyPatch.context() as mp:
                mp.setattr('sys.stdin', StringIO(uri + '\n'))
                try:
                    main(['reveal', '--stdin', '--batch', '--format', 'json'])
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else 1
            entries = json.loads(out.getvalue())['results']
            assert len(entries) == 1, entries
            self._cache[key] = (direct_code, direct, code, entries[0])
        return self._cache[key]

    def fixture_uri(self, scheme):
        if scheme == 'xlsx' and not (self.root / 'proj' / 'data.xlsx').exists():
            pytest.skip('openpyxl not installed')
        if scheme == 'git' and not shutil.which('git'):
            pytest.skip('git not installed')
        return FIXTURE_URIS[scheme]

    def run_fixture(self, scheme, **flags):
        return self.run(self.fixture_uri(scheme), **flags)


@pytest.fixture(scope='module')
def harness(tmp_path_factory):
    root = tmp_path_factory.mktemp('contract_harness')
    _build_tree(root)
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
    registered = set(_registered())
    covered = set(FIXTURE_URIS) | set(NOT_RUNNABLE)
    assert not set(FIXTURE_URIS) & set(NOT_RUNNABLE)
    assert registered - covered == set(), (
        'New adapter(s) with no contract-harness entry: add a FIXTURE_URIS row '
        '(or a NOT_RUNNABLE reason) in tests/test_output_contract_compliance.py')
    assert covered - registered == set(), 'Harness lists adapters that are no longer registered'


def test_known_violations_name_real_cases():
    for invariant, scheme in KNOWN_VIOLATIONS:
        assert invariant in ('contract', 'missing', 'error_exit', 'abs_path', 'truncation',
                             'subcommand', 'subcommand_abs_path', 'own_cap', 'failure', 'warning_type')
        assert scheme in (SUBCOMMAND_ARGV if invariant.startswith('subcommand') else FIXTURE_URIS)


# -- invariants ------------------------------------------------------------------------

@pytest.mark.parametrize('scheme', _cases('contract', sorted(FIXTURE_URIS)))
def test_contract(harness, scheme):
    code, payload, err = harness.run_fixture(scheme)
    assert code == 0, f'{scheme}: exit {code}: {err[:300]}'
    assert isinstance(payload, dict), f'{scheme}: --format json did not print a JSON object'
    for field in _REQUIRED_FIELDS:
        assert payload.get(field), f'{scheme}: missing or empty contract field {field!r}'
    assert payload['source_type'] in _VALID_SOURCE_TYPES, payload['source_type']
    schema = adapters_base.get_adapter_class(scheme).get_schema() or {}
    declared = {ot['type'] for ot in schema.get('output_types', [])}
    if declared:
        assert payload['type'] in declared, (
            f"{scheme}: type {payload['type']!r} is not in the schema's output_types")


@pytest.mark.parametrize('scheme', _cases('missing', sorted(FIXTURE_URIS)))
def test_missing_resource_is_an_error(harness, scheme):
    code, _, err = harness.run(MISSING_URIS.get(scheme, f'{scheme}://nonexistent_zz_1513'))
    assert code != 0, f'{scheme}: a nonexistent resource exited 0 (stderr: {err[:200]!r})'


@pytest.mark.parametrize('scheme', _cases('error_exit', sorted(FIXTURE_URIS)))
def test_error_in_result_exits_nonzero(harness, scheme):
    code, payload, _ = harness.run_fixture(scheme)
    if isinstance(payload, dict) and payload.get('error'):
        assert code != 0, f"{scheme}: result carries error {payload['error']!r} but exited 0"


def _missing_uri(scheme):
    return MISSING_URIS.get(scheme, f'{scheme}://nonexistent_zz_1513')


@pytest.mark.parametrize('scheme', _cases('failure', sorted(FIXTURE_URIS)))
def test_a_failure_reads_the_same_however_it_happened(harness, scheme, tmp_path):
    """Invariant 8: a failed query reports its error once, as one envelope, whether the
    adapter returned the error or raised it (BACK-1553)."""
    code, payload, _ = harness.run(_missing_uri(scheme))
    if code == 0:
        return  # not a failure: invariant 2 ('missing') owns an exit 0 here
    assert isinstance(payload, dict), f'{scheme}: a failure printed no JSON envelope'
    for field in _REQUIRED_FIELDS:
        assert payload.get(field), f'{scheme}: failure envelope lacks {field!r}'
    assert payload['contract_version'] == CONTRACT_VERSION, (
        f"{scheme}: failure envelope says contract_version {payload['contract_version']!r}")
    assert payload['source_type'] in _VALID_SOURCE_TYPES | {'unknown'}, payload['source_type']
    error = payload.get('error')
    assert error, f'{scheme}: exited {code} with no top-level error in its envelope'

    also = tmp_path / 'also.json'
    _, out, err = harness.run_raw(_missing_uri(scheme), format='text', also_json=str(also))
    first = error.splitlines()[0]
    assert (out + err).count(first) == 1, (
        f'{scheme}: text printed the error {(out + err).count(first)} times, not once '
        f'(stdout {out[:120]!r}, stderr {err[:120]!r})')
    assert first not in out, f'{scheme}: the error went to stdout, not stderr'
    assert also.exists() and json.loads(also.read_text(encoding='utf-8')).get('error') == error, (
        f'{scheme}: --also-json did not get the failure envelope')


def test_the_failure_invariant_bites(harness):
    """Positive control: the missing resources fail both ways, so invariant 8 compares an
    error an adapter returned with one the router built from a raise."""
    built, returned = [], []
    for scheme in sorted(FIXTURE_URIS):
        code, payload, _ = harness.run(_missing_uri(scheme))
        if code and isinstance(payload, dict):
            codes = {e.get('code') for e in (payload.get('meta') or {}).get('errors') or []}
            (built if codes & {'adapter_error', 'element_not_found', 'invalid_request'} else returned).append(scheme)
    assert {'ast', 'env', 'git', 'json'} <= set(built), built
    assert returned, 'no adapter returned its own failure on a missing resource'


@pytest.mark.parametrize('scheme', _cases(
    'abs_path', sorted(s for s, uri in FIXTURE_URIS.items() if '://proj' in uri)))
def test_no_absolute_fixture_path_in_result(harness, scheme):
    _, payload, _ = harness.run_fixture(scheme)
    leaks = _path_leaks(harness, payload)
    assert not leaks, f'{scheme}: absolute path in a result for a relative input: {leaks[:3]}'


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


@pytest.mark.parametrize('name', _cases('subcommand_abs_path', sorted(set(SUBCOMMAND_ARGV) - set(NO_PATH_INPUT))))
def test_no_absolute_fixture_path_in_subcommand_result(harness, name):
    _, out, _, _ = harness.run_subcommand(name, *SUBCOMMAND_ARGV[name], '--format', 'json')
    leaks = _path_leaks(harness, json.loads(out))
    assert not leaks, f'reveal {name}: absolute path in a result for a relative input: {leaks[:3]}'


@pytest.mark.parametrize('scheme', sorted(s for s, uri in FIXTURE_URIS.items() if '://proj' in uri))
def test_paths_use_posix_separators(harness, scheme):
    _, payload, _ = harness.run_fixture(scheme)
    native = _native_separators(harness, payload)
    assert not native, f'{scheme}: a path written with Windows separators: {native[:3]}'


@pytest.mark.parametrize('name', sorted(SUBCOMMAND_ARGV))
def test_subcommand_paths_use_posix_separators(harness, name):
    _, out, _, _ = harness.run_subcommand(name, *SUBCOMMAND_ARGV[name], '--format', 'json')
    native = _native_separators(harness, json.loads(out))
    assert not native, f'reveal {name}: a path written with Windows separators: {native[:3]}'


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


@pytest.mark.parametrize('uri', sorted(FIXTURE_URIS.values()) + WARNING_URIS)
def test_every_warning_names_its_type(harness, uri):
    scheme = uri.partition('://')[0]
    if scheme in FIXTURE_URIS and uri == FIXTURE_URIS[scheme]:
        harness.fixture_uri(scheme)  # skips when its optional dependency is missing
    _, payload, _ = harness.run(uri)
    assert _untyped_warnings(payload) == [], f'{uri}: a meta.warnings entry has no type'


def test_the_warning_type_invariant_bites(harness):
    """Positive control: an entry with only a code, or an empty type, is reported, and a typed
    one is not -- so a clean run is not a check that never sees an entry."""
    untyped = {'meta': {'warnings': [{'code': 'W-X-1', 'message': 'm'},
                                     {'type': '', 'message': 'm'},
                                     {'type': 'k', 'code': 'W-X-2', 'message': 'm'}]}}
    assert [w['message'] for w in _untyped_warnings(untyped)] == ['m', 'm']
    code, payload, _ = harness.run('calls://proj?callers=helper')
    assert payload['meta']['warnings'], 'the calls fixture run carries no warnings'


def test_the_abs_path_invariant_bites(harness):
    """Positive control: named by its absolute path, the target comes back that way, and
    the check above sees it -- so a clean relative run is not a needle that never matches."""
    absolute = str(harness.root / 'proj')
    _, out, _, _ = harness.run_subcommand('overview', absolute, '--format', 'json')
    assert _path_leaks(harness, json.loads(out))


def _cut_lists(full, cut):
    """Top-level lists that are shorter in `cut` than in `full`."""
    if not (isinstance(full, dict) and isinstance(cut, dict)):
        return []
    return sorted(key for key, value in full.items()
                  if isinstance(value, list) and isinstance(cut.get(key), list)
                  and len(cut[key]) < len(value))


@pytest.mark.parametrize('scheme', _cases('truncation', sorted(FIXTURE_URIS)))
def test_a_cut_list_is_disclosed(harness, scheme):
    _, full, _ = harness.run_fixture(scheme)
    _, cut, _ = harness.run_fixture(scheme, head=1)
    shortened = _cut_lists(full, cut)
    if not shortened:
        return
    disclosed = {entry.get('field') for entry in truncations_of(cut)}
    assert set(shortened) <= disclosed, (
        f'{scheme}: --head 1 cut {shortened} but the result discloses only {sorted(disclosed)}')
    _, text, _ = harness.run_raw(harness.fixture_uri(scheme), format='text', head=1)
    for field in shortened:
        assert f'⚠ Truncated {field}: ' in text, f'{scheme}: text render hides the cut of {field}'


def test_the_truncation_invariant_bites(harness):
    """Positive control: on this fixture --head 1 really cuts some adapters' lists, so
    test_a_cut_list_is_disclosed is not vacuously green."""
    expected = ['ast', 'classify', 'metrics', 'pack', 'reveal', 'stats']
    bitten = [scheme for scheme in expected
              if _cut_lists(harness.run_fixture(scheme)[1], harness.run_fixture(scheme, head=1)[1])]
    assert bitten == expected


# --- Invariant 6: subcommand forms (BACK-1544) ---------------------------------------------

def test_every_subcommand_is_covered():
    covered = set(SUBCOMMAND_ARGV) | set(NOT_A_QUERY)
    assert not set(SUBCOMMAND_ARGV) & set(NOT_A_QUERY)
    assert set(COMMANDS) - covered == set(), (
        'New subcommand(s) with no contract-harness entry: add a SUBCOMMAND_ARGV row '
        '(or a NOT_A_QUERY reason) in tests/test_output_contract_compliance.py')
    assert covered - set(COMMANDS) == set(), 'Harness lists subcommands that no longer exist'


@pytest.mark.parametrize('name', _cases('subcommand', sorted(SUBCOMMAND_ARGV)))
def test_subcommand_result_leaves_through_the_seam(harness, name):
    argv = SUBCOMMAND_ARGV[name] + SUBCOMMAND_CUT_ARGV.get(name, [])
    for fmt in ('json', 'text'):
        _, _, err, results = harness.run_subcommand(name, *argv, '--format', fmt)
        assert results, (
            f'reveal {name} --format {fmt} bypassed its shared result emitter '
            f'(cli/routing/subcommand.py), so a failed or cut answer goes unreported. '
            f'stderr: {err[-300:]}')
    # The envelope (BACK-906) under the subcommand's own name, conforming to the same
    # contract version as its URI twin (BACK-1178: pack's said 1.0 to pack://'s 1.1).
    _, out, _, _ = harness.run_subcommand(name, *argv, '--format', 'json')
    payload = json.loads(out)
    assert [f for f in _REQUIRED_FIELDS if f not in payload] == []
    declared = COMMANDS[name].declared_adapter
    expected = adapters_base.get_adapter_class(declared).RESULT_TYPE if declared else name
    # This fixture selects the catalog, rather than Claude's or Codex's single-session default.
    if name in ('claude', 'codex'):
        expected = f'{name}_session_list'
    assert payload['type'] == expected
    if name in FIXTURE_URIS:
        _, twin, _ = harness.run_fixture(name)
        assert payload['contract_version'] == twin['contract_version'], (
            f'reveal {name} and {name}:// disagree about the contract their payload conforms to')
    _, text, _, results = harness.run_subcommand(name, *argv, '--format', 'text')
    for entry in truncations_of(results[-1]):
        assert f"⚠ Truncated {entry['message']}" in text, (
            f"reveal {name}: the result records a cut of {entry['field']} that the text hides")


def test_the_subcommand_cut_invariant_bites(harness):
    """Positive control: with SUBCOMMAND_CUT_ARGV the fixture really cuts these
    subcommands' lists, so the text-disclosure check above is not vacuously green."""
    for name, extra in SUBCOMMAND_CUT_ARGV.items():
        _, text, _, results = harness.run_subcommand(
            name, *SUBCOMMAND_ARGV[name], *extra, '--format', 'text')
        assert results and truncations_of(results[-1]), f'reveal {name} {extra}: nothing was cut'
        assert '⚠ Truncated ' in text


# --- Invariant 7: an adapter's own cap (BACK-1543) ----------------------------------------

def _cap_knobs(scheme):
    """The query keys that cap this adapter's lists: the one --all lifts, plus a declared
    top/limit. Derived from the adapter's own declarations, never a hand-written table."""
    cls = adapters_base.get_adapter_class(scheme)
    knobs = set()
    lifted = (getattr(cls, 'CLI_QUERY_FLAGS', None) or {}).get('all')
    if lifted:
        knobs.add(lifted.partition('=')[0])
    params = (cls.get_schema() or {}).get('query_params') or {}
    return sorted(knobs | {key for key in params if key in ('top', 'limit')})


def _own_cap_uris(scheme):
    return [FIXTURE_URIS[scheme].replace('://proj', '://wide')] + OWN_CAP_URIS.get(scheme, [])


def _lists(obj, path=()):
    """(path, list) for every list in a result, two dict levels deep, meta excluded."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == 'meta':
                continue
            if isinstance(value, list):
                yield path + (key,), value
            elif isinstance(value, dict) and len(path) < 2:
                yield from _lists(value, path + (key,))


def _knob_cuts(harness, scheme):
    """{'<view>?<knob>=1': ([shortened list paths], cut result, uncapped result)}, each view
    with each knob at 1 vs uncapped."""
    harness.fixture_uri(scheme)  # the same skips as the proj/ runs
    cuts = {}
    for uri in _own_cap_uris(scheme):
        sep = '&' if '?' in uri else '?'
        for knob in _cap_knobs(scheme):
            _, full, _ = harness.run(f'{uri}{sep}{knob}=1000000')
            _, cut, _ = harness.run(f'{uri}{sep}{knob}=1')
            whole, part = dict(_lists(full)), dict(_lists(cut))
            cuts[f'{uri}{sep}{knob}=1'] = (
                sorted(p for p, v in whole.items() if p in part and len(part[p]) < len(v)),
                cut, full)
    return cuts


def _names(path):
    """The field names a cut of the list at ``path`` may be recorded under: its key, or
    its dotted path when it is nested (git:// root's ``commits.recent``)."""
    return {path[-1], '.'.join(path)}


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
    _, full, _ = harness.run('overview://cycle-pages?top=20')
    _, cut, _ = harness.run('overview://cycle-pages?top=1')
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


@pytest.mark.parametrize('scheme', _cases('own_cap', sorted(
    s for s in FIXTURE_URIS if _cap_knobs(s))))
def test_an_adapters_own_cap_is_disclosed(harness, scheme):
    hidden = {}
    for run, (shortened, cut, whole) in _knob_cuts(harness, scheme).items():
        disclosed = {entry.get('field') for entry in truncations_of(cut)}
        missed = ['.'.join(path) for path in shortened
                  if not _names(path) & disclosed and not _intrinsic_row_bounds(cut, whole, path)]
        if missed:
            hidden[run] = missed
    assert not hidden, (
        f'cut without saying so: {hidden}. Record it with note_truncation '
        f'(reveal/utils/results.py), or compose(..., cut_as=...)')


@pytest.mark.parametrize('scheme', _cases('own_cap_prefix', sorted(
    s for s in FIXTURE_URIS if _cap_knobs(s))))
def test_an_adapters_own_cap_keeps_the_first_n(harness, scheme):
    """A cap cuts the answer: the capped list is the uncapped list's first N. A cap that
    bounds what is read instead (git walked 1 commit, then sorted it) answers a different
    question."""
    wrong = {}
    for run, (shortened, cut, full) in _knob_cuts(harness, scheme).items():
        whole, part = dict(_lists(full)), dict(_lists(cut))
        for path in shortened:
            if _intrinsic_row_bounds(cut, full, path):
                parent, uncut_parent = _row_parents(cut, full, path)
                matches = _same_after_nested_row_cuts(parent, uncut_parent)
            else:
                matches = part[path] == whole[path][:len(part[path])]
            if not matches:
                wrong[f"{run} {'.'.join(path)}"] = (part[path], whole[path][:len(part[path])])
    assert not wrong, f'capped list is not the first N of the uncapped one: {wrong}'


@pytest.mark.parametrize('scheme', _cases('own_cap_total', sorted(
    s for s in FIXTURE_URIS if _cap_knobs(s))))
def test_a_disclosed_total_is_the_real_total(harness, scheme):
    """A cut says how many there are: the uncapped length, or at most it for a lower bound
    (``exact: false``, a walk that stopped one past the page)."""
    wrong = {}
    for run, (shortened, cut, full) in _knob_cuts(harness, scheme).items():
        whole = dict(_lists(full))
        for path in shortened:
            for entry in truncations_of(cut):
                if entry.get('field') not in _names(path):
                    continue
                real = len(whole[path])
                honest = (entry['total'] == real if entry.get('exact', True)
                          else entry['shown'] < entry['total'] <= real)
                if not honest:
                    wrong[f"{run} {'.'.join(path)}"] = (
                        entry['total'], entry.get('exact', True), real)
    assert not wrong, f'disclosed (total, exact) vs the real length: {wrong}'


def test_the_own_cap_invariant_bites(harness):
    """Positive control: on wide/ a knob at 1 really cuts these adapters' lists, so
    test_an_adapters_own_cap_is_disclosed is not vacuously green."""
    expected = ['architecture', 'ast', 'calls', 'codex', 'depends', 'git', 'imports', 'json', 'markdown', 'metrics', 'overview',
                'patches', 'stats', 'xlsx']
    cuts = {scheme: _knob_cuts(harness, scheme)
            for scheme in sorted(s for s in FIXTURE_URIS if _cap_knobs(s))}
    bitten = [scheme for scheme, probes in cuts.items()
              if any(shortened for shortened, _, _ in probes.values())]
    assert bitten == expected, _unbitten_report(cuts, set(expected) - set(bitten))


def _unbitten_report(cuts, missing):
    """What each probe of a scheme that was not bitten returned (BACK-1647: the bare list diff
    left four CI recurrences undiagnosable). Evaluated only when the assertion fails."""
    lines = []
    for scheme in sorted(missing):
        for uri, (shortened, cut, full) in cuts.get(scheme, {}).items():
            lengths = lambda payload: {'.'.join(path): len(items) for path, items in _lists(payload)}  # noqa: E731
            lines.append(f'{uri}: shortened={shortened} list lengths: uncapped={lengths(full)} cut={lengths(cut)}')
            for label, payload in (('uncapped', full), ('cut', cut)):
                if not isinstance(payload, dict):
                    lines.append(f'  {label} payload is {payload!r} (the run printed no JSON object)')
                    continue
                scalars = {k: v for k, v in payload.items() if not isinstance(v, (list, dict))}
                detail = {key: payload[key] for key in ('metadata', 'modules') if key in payload}
                lines.append(f'  {label}: {scalars} {detail}')
    return 'schemes not bitten, and what their probes returned:\n' + '\n'.join(lines)


class _EmptyDepends:
    """The harness, except that depends://wide finds no import edges (as on a worker whose
    import extraction failed): the failure that BACK-1647's CI recurrences looked like."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def run(self, uri, **flags):
        code, payload, err = self._real.run(uri, **flags)
        if uri.startswith('depends://wide') and payload:  # every depends probe: wide/pkg/y.py's dependents
            # are a list since its absolute imports resolve from the package root (BACK-2559)
            payload = {**payload, 'modules': [], 'total_modules': 0,
                       **({'dependents': []} if 'dependents' in payload else {}),
                       'metadata': {**payload['metadata'], 'total_import_edges': 0}}
        return code, payload, err


def test_the_own_cap_failure_carries_what_the_probe_returned(harness):
    """BACK-1647: when a scheme is not bitten the assertion names the payload its probe returned,
    so a CI recurrence is diagnosable from the log alone (four recurrences were not)."""
    with pytest.raises(AssertionError) as raised:
        test_the_own_cap_invariant_bites(_EmptyDepends(harness))
    message = str(raised.value)
    assert "depends://wide?top=1: shortened=[]" in message
    assert "'modules': []" in message and "'total_import_edges': 0" in message and 'total_files_scanned' in message
    assert 'ast://' not in message  # only the schemes that were not bitten are reported


def _batch_uris(harness, scheme):
    return (harness.fixture_uri(scheme), _missing_uri(scheme), *BATCH_URIS.get(scheme, ()))


def _expected_batch_status(code, payload):
    if code:
        return 'error'
    return 'not_applicable' if outcome_of(payload) == 'not_applicable' else 'success'


@pytest.mark.parametrize('scheme', _cases('batch', sorted(FIXTURE_URIS)))
def test_batch_answers_like_the_uri(harness, scheme):
    """Invariant 9: a URI piped to --batch gets the answer `reveal URI` gives, and a failure
    there is a failure here (BACK-1554)."""
    for uri in _batch_uris(harness, scheme):
        code, payload, batch_code, entry = harness.run_batch(uri)
        from reveal.cli.routing.declared import declared_adapter_class
        from reveal.adapters.factory import uses_bound_query_call
        from reveal.adapters.base import get_adapter_class as _owner_of
        if declared_adapter_class(scheme) is not None or (scheme in ('help', 'reveal')
                                                          and uses_bound_query_call(_owner_of(scheme))):
            # A declared noun's batch line is the same request as the URI form: same answer, same exit
            # (COMMAND_MODEL 'Transports', BACK-2325); batches used to keep a legacy result identity. help:// and
            # reveal:// are declared nouns with no subcommand (BACK-2767): their batch line is their URI's too.
            assert entry.get('data') == payload, f'{uri}: --batch answered differently from the URI form'
            assert entry['exit_code'] == code, f'{uri}: --batch entry exit {entry["exit_code"]}, URI form {code}'
            assert batch_code == code, f'{uri}: --batch exited {batch_code}, the URI form {code}'
            continue
        expected = _expected_batch_status(code, payload)
        assert entry['status'] == expected, (
            f"{uri}: --batch says {entry['status']!r}, the URI form exits {code} ({expected!r})")
        from reveal.cli.routing.declared import declared_adapter_class
        declared = declared_adapter_class(scheme)
        from reveal.adapters.base import get_adapter_class
        owner = get_adapter_class(scheme)
        select = getattr(owner, 'uri_execution_facts', None)
        qualified = declared or (owner if select and select(uri.partition('://')[2]) is not None else None)
        if qualified is not None and uri == _missing_uri(scheme):
            # Direct D6 adoption leaves mixed batches on their legacy result identity; a missing path is
            # an invalid request on both (BACK-2533: the batch said adapter_error, exit 1 semantics).
            select_type = getattr(qualified, 'uri_result_type', None)
            expected_type = select_type(uri.partition('://')[2]) if select_type else qualified.RESULT_TYPE
            assert payload['type'] == expected_type
            assert payload['meta']['errors'][0]['code'] == 'invalid_request'
            legacy = copy.deepcopy(payload)
            legacy['type'] = scheme
            legacy['source'] = uri.partition('://')[2]  # legacy router retains original resource spelling
            if not getattr(owner, 'RESOURCE_IS_PATH', False) and scheme not in ('git', 'diff'):
                # The adapter raises its own 'not found' before the router's path check (metrics,
                # patches, sqlite): a mixed batch still records that raise as adapter_error.
                legacy['meta']['errors'][0]['code'] = 'adapter_error'
            assert entry.get('data') == legacy
        elif scheme == 'testability' and payload.get('applicable') is False:
            # Direct D6 identity is fixed; mixed-batch N/A retains its legacy identity.
            assert payload['type'] == declared.RESULT_TYPE
            legacy = copy.deepcopy(payload)
            legacy['type'] = scheme
            assert entry.get('data') == legacy
        else:
            assert entry.get('data') == payload, f'{uri}: --batch answered differently from the URI form'
        # Every entry exits as its direct request does (COMMAND_MODEL 'Transports', Scott 2026-11-17, BACK-2660): a
        # legacy entry exited 2 for a failed answer whose URI form exits 1, and carried no exit_code.
        assert entry.get('exit_code') == code, f'{uri}: --batch entry exit {entry.get("exit_code")}, URI form {code}'
        assert batch_code == code, f'{uri}: --batch exited {batch_code} for a {expected!r} entry, the URI form {code}'


def test_the_batch_invariant_bites(harness):
    """Positive control: invariant 9 compares successes, failures and a not-applicable
    answer, and the fixture answers are not empty, so equal answers are not vacuous."""
    statuses = {}
    for scheme in sorted(FIXTURE_URIS):
        for uri in _batch_uris(harness, scheme):
            code, payload, _, _ = harness.run_batch(uri)
            statuses.setdefault(_expected_batch_status(code, payload), []).append(uri)
    assert {'success', 'error', 'not_applicable'} <= set(statuses), statuses
    *_, ast_entry = harness.run_batch(harness.fixture_uri('ast'))
    assert ast_entry['data']['results'], 'ast://proj found nothing: the fixture answer is empty'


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
    for path, sentence in expected['fields'].items():
        assert _rule_value(payload, path) == sentence, f'full JSON rule changed: {path}'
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
# Retired nouns keep their full rule text until the cut deletes them; each replacement carries the pointer.
_RULE_BUDGET_RETIRED = {
    'deps': 'retired; imports --circular/--external/--unused carry the pointer (edge_rule.text)',
    'depends': 'retired; imports --importers carries the pointer (edge_rule.text); its known_limits and edge rule '
               'print in full until the cut, as deps and hotspots do',
}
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


@pytest.mark.parametrize('noun', sorted(set(FIXTURE_URIS) - set(_RULE_BUDGET_RETIRED)))
def test_rule_budget_every_default_answer_points_or_prints_no_rule(harness, noun):
    uri = FIXTURE_URIS[noun]
    _, payload, _ = harness.run(uri)
    _, text, err = harness.run_raw(uri)
    if not isinstance(payload, dict):
        pytest.skip(f'{uri}: no JSON answer on this host')
    _assert_rule_budget(payload, text, err)


@pytest.mark.parametrize('noun', sorted(_RULE_BUDGET_RETIRED))
def test_rule_budget_retired_nouns_are_still_retired(noun):
    """An exemption lasts only while its noun retires: a noun that stops retiring loses it."""
    from reveal.cli.invocation import RETIREMENTS
    assert f'scheme:{noun}' in RETIREMENTS, f'{noun} is exempt from the rule budget only as a retiring noun'


@pytest.mark.parametrize('damage', ['full-sentence', 'no-pointer', 'stray-pointer', 'wrong-field'])
def test_rule_budget_negative_check_bites(harness, damage):
    """Positive control: the check fails each way an answer can break the budget."""
    _, payload, _ = harness.answer(['surface', 'proj'])
    _, text, err = harness.text(['surface', 'proj'])
    _assert_rule_budget(payload, text, err)
    if damage == 'full-sentence':
        text += payload['_meta']['known_limits'][0] + '\n'
    elif damage == 'no-pointer':
        text = '\n'.join(line for line in text.splitlines() if not line.startswith('Rules: '))
    elif damage == 'stray-pointer':
        payload = {'meta': {'warnings': []}}
    else:
        text = text.replace('_meta.known_limits', '_meta.elsewhere')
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
    for sentence in list(expected['fields'].values()) + expected['standing']:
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
    for sentence in list(expected['fields'].values()) + expected['standing']:
        assert sentence in text, f'detail lost the full standing rule: {sentence}'


@pytest.mark.parametrize('damage', ['drop-pointer', 'drop-json-rule', 'rename-json-rule'])
def test_rule_budget_guard_bites(harness, damage):
    expected = _RULE_BUDGET_CASES['calls']['callers']
    _, text, _ = harness.text(expected['argv'])
    _, payload, _ = harness.answer(expected['argv'])
    fields = ('walk_rule.text', 'meta.warnings')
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


@pytest.mark.parametrize('scheme', sorted(FIXTURE_URIS))
def test_reserved_envelope_field_types_on_uri(harness, scheme):
    _, payload, _ = harness.run_fixture(scheme)
    _assert_reserved_field_types(payload, f'uri:{scheme}')


@pytest.mark.parametrize('name', sorted(SUBCOMMAND_ARGV))
def test_reserved_envelope_field_types_on_subcommand(harness, name):
    _, _, _, results = harness.run_subcommand(name)
    for idx, result in enumerate(results):
        if isinstance(result, dict):
            _assert_reserved_field_types(result, f'subcommand:{name}[{idx}]')


def test_reserved_envelope_field_types_on_search_answers(harness):
    """Search/filter answers that set `query` directly (not reached by default fixture URIs)."""
    for label, uri in (
        ('help_search', 'help://search?match=calls'),
        ('ast_where', 'ast://proj?where=kind==function'),
        ('markdown_where', 'markdown://proj?where=title~=Doc'),
    ):
        _, payload, _ = harness.run(uri)
        _assert_reserved_field_types(payload, label)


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
