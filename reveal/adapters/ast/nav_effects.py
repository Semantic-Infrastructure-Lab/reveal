"""Side-effect taxonomy classifier: collect_effects, render_effects."""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import AbstractSet, Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from ...core import node_children as _children
from ...core.callees.elixir import calls_nothing as _elixir_calls_nothing
from ...core.callees.swift import is_subscript as _is_swift_subscript
from .nav_calls import range_calls
from .node_taxonomy import MEMBER_ACCESS_NODES as _MEMBER_ACCESS_NODES
from reveal.utils.lines import split_lines
from ...utils.path_utils import as_spelled, to_posix
from ...reveal_types import PathFailure

# Each entry: (kind_label, list_of_patterns).
#
# Matching model (BACK-283): patterns and callees are tokenized into segments
# on the delimiters `.`, `->`, `::`, and whitespace. A pattern matches if its
# segment sequence appears consecutively in the callee's segment sequence
# (sliding-window equality, case-insensitive). This is segment-boundary
# matching, not substring containment, so `header` no longer matches
# `printHeader` and `mail` no longer matches `gmail`.
#
# Order matters — first match wins.
#
# BACK-431 Issue D: patterns that are only meaningful for one language/runtime
# (a builtin function name, a stdlib module path) live in _TAXONOMY_BY_LANG,
# keyed by the analyzer's `language` attribute (aliased via _LANG_GROUP for
# JS/TS variants). Patterns with no single-language home (generic verbs like
# `db_query`, receiver-shape callees like `->execute`) stay in _TAXONOMY_COMMON
# and apply everywhere. classify_call()/collect_effects() take an optional
# `language` — when given, only common + that language's patterns are checked,
# so (e.g.) a Go file can no longer be tagged 'session' by a PHP builtin named
# `session_start`. When omitted, behavior is unchanged from before this split:
# common + every language's patterns are checked (see _COMPILED_ALL).
_HARD_STOP_NAMES: frozenset = frozenset({'die', 'exit', 'abort', 'halt'})
_TAXONOMY_COMMON: List[Tuple[str, List[str]]] = [
    ('hard_stop', sorted(_HARD_STOP_NAMES)),
    ('db', [
        'pg_query', 'pg_fetch', 'sqlite_query',
        # BACK-635: `->update`/`->delete` were removed from the COMMON table and
        # moved to PHP-only (_TAXONOMY_BY_LANG['php']). The tokenizer strips the
        # `->`/`::` sigil, so these arrow patterns collapse to the collision-prone
        # BARE verbs `update`/`delete` — which then wrongly matched any language's
        # ordinary `dict.update()` / `list`-ish `.update()` (corpus: 12 db FPs on
        # Home Assistant, incl. 2/60 negative-control FPs) and stole Python's
        # `requests.delete(url)` from http (kind-order db<http let bare `delete`
        # win over the explicit python `requests.delete`->http). `->fetch` was
        # REMOVED (TS sideeffects-recall-oracle pre-flight check, BACK-547 fifth
        # loop): its bare form ('fetch') collided with JS/TS's global `fetch()`
        # — the dominant modern HTTP call idiom — stealing it from the
        # js-language http bucket's own explicit 'fetch(' entry, since db
        # precedes http in _KIND_ORDER. Confirmed via corpus grep (samples/python)
        # that bare `.fetch(` has zero real occurrences in Python — only PHP's
        # `$stmt->fetch()` needs it (see _TAXONOMY_BY_LANG['php']).
        #
        # BACK-636/BACK-633: `->query`/`->execute`/`->select`/`->insert` also
        # moved out of COMMON to python+php-only (same shape as the update/delete
        # move above). Corpus-wide grep (samples/, full trees not just the
        # original single-subtree findings) showed these bare verbs are NOT
        # collision-safe: `.execute(` has 8,301 Java call sites (dominant idiom
        # is `java.util.concurrent.Executor.execute`, not db — corpus-confirmed
        # on Elasticsearch's `clusterCoordinationExecutor.execute(...)`), `.select`
        # has 980 Ruby call sites (dominant idiom is `Enumerable#select`, corpus-
        # confirmed on Discourse), `->insert(` has 70 C++ STL-container sites
        # (`HashMap::insert`/`Vector::insert`, corpus-confirmed on Godot) and
        # `.Insert(` has 1,210 Go sites (corpus-confirmed on client-go). Recall
        # is preserved: python/php get these verbs back via their own
        # per-language tables below (python's `cursor.execute`/`session.query`,
        # php's `$stmt->execute()`/`DB::table(...)->insert(...)`), the two
        # languages the original comment identified these bare forms as
        # load-bearing for.
        'db_query', 'db_insert', 'db_update', 'db_delete',
    ]),
    ('http', [
        'http_get', 'http_post',
        # BACK-1406: bare 'header' moved to PHP as an exact call ('^header').
        # Segment matching still hit any receiver named `header`, in every
        # language: `header.lower()` (Python), `header.substr(1)` (Godot C++,
        # whose real network calls in HTTPClientTCP::poll were then the only
        # thing NOT reported).
    ]),
    ('cache', [
        'redis->', 'redis::',
        'cache.get', 'cache.set', 'cache.delete',
    ]),
    ('file', [
        'fopen', 'fwrite', 'fread', 'fclose', 'fputs',
        # BACK-635: bare `copy` moved to PHP-only (PHP's `copy($src,$dst)`
        # builtin). As a bare, undotted verb it matched every language's ordinary
        # value-copy idiom — `dict.copy()`, `x.copy()`, `os.environ.copy()`
        # (corpus: 4 file FPs on Home Assistant) — none of which is filesystem
        # I/O. `rename`/`unlink`/`mkdir`/`rmdir` stay: they have negligible
        # non-file collision risk (values don't carry `.rename()`/`.unlink()`
        # methods) and produced no corpus FPs.
        'rename', 'unlink', 'mkdir', 'rmdir',
        'readfile', 'tmpfile', 'open(',
    ]),
    ('env', [
        'getenv', 'putenv',
    ]),
    ('log', [
        'syslog', 'write_log', 'logger.', 'log.', 'app.logger',
    ]),
    ('sleep', [
        'sleep', 'usleep',
    ]),
]

# Ecto.Repo's callbacks that reach the database.
_ECTO_REPO_VERBS: Tuple[str, ...] = (
    'aggregate', 'all', 'delete', 'delete!', 'delete_all', 'exists?', 'get', 'get!', 'get_by', 'get_by!',
    'insert', 'insert!', 'insert_all', 'insert_or_update', 'insert_or_update!', 'one', 'one!',
    'preload', 'query', 'query!', 'reload', 'reload!', 'rollback', 'stream', 'transaction',
    'update', 'update!', 'update_all',
)

# Elixir `File` functions that touch the filesystem.
_ELIXIR_FILE_VERBS: Tuple[str, ...] = (
    'chmod', 'chmod!', 'chown', 'chown!', 'close', 'copy', 'copy!', 'cp', 'cp!', 'cp_r', 'cp_r!',
    'dir?', 'exists?', 'ln', 'ln!', 'ln_s', 'ln_s!', 'ls', 'ls!', 'lstat', 'lstat!', 'mkdir', 'mkdir!',
    'mkdir_p', 'mkdir_p!', 'open', 'open!', 'read', 'read!', 'regular?', 'rename', 'rename!', 'rm',
    'rm!', 'rm_rf', 'rm_rf!', 'rmdir', 'rmdir!', 'stat', 'stat!', 'stream!', 'touch', 'touch!',
    'write', 'write!',
)

_TAXONOMY_BY_LANG: Dict[str, List[Tuple[str, List[str]]]] = {
    'php': [
        ('db', [
            'mysql_query', 'mysql_fetch', 'mysqli_query', 'mysqli_fetch',
            'wpdb', '$wpdb', 'pdo->', 'pdo::', 'new pdo',
            # BACK-635: moved here from _TAXONOMY_COMMON. `$obj->update(...)` /
            # `$obj->delete(...)` are legitimate PHP ActiveRecord/query-builder
            # db idioms, but as bare verbs they over-fired on other languages'
            # `.update()`/`.delete()` — so they are now PHP-scoped. (In unscoped
            # `_COMPILED_ALL` mode every language's patterns merge, so this move
            # is behavior-preserving there; it only tightens the per-language
            # scoped tables.)
            '->update', '->delete',
            # Moved from _TAXONOMY_COMMON (TS sideeffects-recall-oracle,
            # BACK-547 fifth loop): bare 'fetch' collided with JS/TS's global
            # `fetch()` HTTP call. PHP's `$stmt->fetch()` (PDOStatement/
            # mysqli_result row fetch) is the only real, corpus-confirmed user.
            '->fetch',
            # BACK-636/BACK-633: moved here from _TAXONOMY_COMMON, same shape
            # as the ->update/->delete move above. `$pdo->query()`/
            # `$stmt->execute()` (raw PDO) and Laravel's fluent query builder
            # (`DB::table(...)->select(...)`, `->insert(...)`) are the real PHP
            # users; as bare verbs they over-fired elsewhere (see COMMON's db
            # bucket comment for the corpus numbers: Java .execute, Ruby
            # .select, C++/Go .insert).
            '->query', '->execute', '->select', '->insert',
            '::query', '::execute',
        ]),
        ('http', [
            'curl_exec', 'curl_setopt', 'curl_init',
            'file_get_contents',
            'wp_remote_get', 'wp_remote_post', 'wp_remote_request',
            'setcookie', 'setrawcookie', 'mail',
            # The `header('Location: ...')` builtin, and only that exact call:
            # `^` = the whole callee, so `$header->x()` and `header.lower()` miss.
            '^header',
            # BACK-649 (sideeffects-recall-oracle/php, seventh language):
            # raw-socket HTTP idiom used by hand-rolled protocol clients
            # (POP3, FTP, WP_Http's streams transport) predating cURL/
            # wp_remote_*. Real miss: class-pop3.php:connect ->
            # `fsockopen("$server", $port, ...)`. Bare stdlib builtin, no
            # corpus redefinitions, negligible collision risk.
            'fsockopen',
        ]),
        ('cache', [
            'memcache_get', 'memcache_set', 'memcache_delete', 'memcache_add',
            'apc_store', 'apcu_store', 'apcu_fetch',
            'apc_fetch', 'apc_delete', 'apcu_delete',
            'wp_cache_get', 'wp_cache_set', 'wp_cache_delete',
        ]),
        ('session', [
            'session_start', 'session_destroy', 'session_regenerate_id',
            'session_unset', 'session_write_close', 'session_id',
        ]),
        ('file', [
            'file_put_contents', 'file_get_contents',
            # BACK-635: PHP's `copy($src, $dst)` filesystem builtin — moved here
            # from _TAXONOMY_COMMON, where the bare verb wrongly matched every
            # language's value-copy `.copy()` (dict/list/os.environ).
            'copy',
        ]),
        ('log', [
            'error_log', 'trigger_error', 'var_dump', 'phpinfo',
            # BACK-649 (sideeffects-recall-oracle/php, seventh language):
            # error_reporting() reads/sets PHP's runtime error-diagnostic
            # level -- real corpus misses: load.php:wp_debug_mode,
            # class-wpdb.php:check_connection,
            # class-wp-http-streams.php:request,
            # class-wp-customize-selective-refresh.php:handle_render_partials_request.
            # Bare stdlib builtin, no corpus redefinitions.
            'error_reporting',
        ]),
    ],
    'python': [
        ('hard_stop', ['sys.exit', 'os._exit']),
        # BACK-594: SQLAlchemy ORM operations on a `session` receiver. These
        # replace the language-UNSCOPED `session`/`connection` -> db receiver
        # heuristic that was dropped from _RECEIVER_TAXONOMY (it tagged aiohttp
        # `session.get(url)` / OAuth `session.async_ensure_token_valid()` /
        # websocket `connection.send_result(...)` as db — `session`/`connection`
        # are extremely common non-db variable names). Each verb here is an
        # unambiguous SQLAlchemy Session method with no aiohttp/websocket
        # counterpart (aiohttp ClientSession has none of add/flush/commit/…),
        # so it classifies the real db call without the cross-domain FP.
        # `session.query`/`session.execute` are caught by the bare 'query'/
        # 'execute' patterns below; `session.get`/`session.delete` are
        # deliberately OMITTED — they are genuinely ambiguous (SQLAlchemy 2.0
        # db read vs aiohttp http verb), so per the conservative philosophy we
        # DECLINE.
        ('db', [
            'session.add', 'session.add_all', 'session.flush', 'session.commit',
            'session.rollback', 'session.refresh', 'session.expunge',
            'session.expunge_all', 'session.merge', 'session.connection',
            'session.scalar', 'session.scalars',
            # BACK-636/BACK-633: moved here from _TAXONOMY_COMMON's db bucket.
            # Bare 'query'/'execute'/'select'/'insert' are load-bearing for
            # Python DB-API/SQLAlchemy recall (`cursor.execute`,
            # `session.query`, SQLAlchemy Core's `select(...)`/`insert(...)`
            # constructs) but over-fired cross-language when common (see
            # COMMON's db bucket comment for corpus numbers). Scoping here is
            # behavior-preserving for Python: these bare forms already applied
            # to Python under the old unscoped-common table, including the
            # pre-existing `list.insert()`/`iterable.select()`-shaped FPs that
            # existed before this move too — not a new regression, just now
            # contained to python+php instead of every language.
            # BACK-1402: as the METHOD called (`session.query`, `cursor.execute`,
            # bare `select(...)`), never as a receiver name -- `query.get("k")` on
            # a dict named `query` and `select.split(",")` were db.
            '.query', '.execute', '.select', '.insert',
        ]),
        ('http', [
            'requests.get', 'requests.post', 'requests.put', 'requests.delete',
            'urllib.request', 'httpx.', 'aiohttp.',
        ]),
        ('file', [
            'os.rename', 'os.unlink', 'os.mkdir', 'shutil.',
            # BACK-634 (sideeffects-recall-oracle/python, real-corpus
            # measurement on Home Assistant): os.remove / os.makedirs are the
            # exact stdlib twins of the already-present os.unlink / os.mkdir
            # (os.remove == unlink for files, os.makedirs == recursive mkdir)
            # and were silently unclassified — os.remove is the single most
            # common file-deletion idiom in the corpus. Real misses:
            # `os.remove(filename)` (nest/media_source.py:async_remove_media,
            # verisure/camera.py:delete_image), `os.makedirs(...)`
            # (helpers/storage.py:_write_prepared_data, knx/telegrams.py).
            # Dotted `os.` prefix => zero collision risk.
            'os.remove', 'os.makedirs',
            # BACK-851 (dogfooding find, reveal's own core/disk_cache.py):
            # os.fdopen / os.replace are the atomic-write idiom's other two
            # legs — `with os.fdopen(fd, 'wb') as fh: pickle.dump(...)` (the
            # actual write) and `os.replace(tmp, target)` (the atomic
            # rename-into-place) — and were both silently unclassified even
            # though `os.rename`/`os.unlink`/`os.mkdir` right above already
            # cover the exact same "dotted os.* verb" shape. Real miss:
            # `--sideeffects` on disk_cache.py's own `put()` reported the
            # read-only `open()` and `mkdir()` calls but neither of the two
            # calls that actually persist data to disk. Dotted `os.` prefix
            # => zero collision risk, same reasoning as os.remove/os.makedirs.
            'os.fdopen', 'os.replace',
            # 'pathlib' (module) stays; the bare 'Path(' constructor pattern
            # was removed (BACK-416) — it tokenizes to just ['path'] and so
            # matched any segment named `path` (e.g. a local var in
            # `path.resolveIndex()`), and constructing a Path is not itself a
            # filesystem side effect anyway.
            'pathlib',
            # BACK-634: pathlib's file-I/O methods are invoked on Path *values*
            # (`self._path.write_text(...)`, `file_path.read_bytes()`), so the
            # 'pathlib' module pattern never sees them — the receiver is a local
            # var, not the `pathlib` module. These four method names are
            # pathlib-specific I/O verbs with negligible non-file collision risk
            # — the exact same shape BACK-477 added for Kotlin's kotlin.io
            # (writeText/readText/writeBytes/readBytes). Real misses:
            # `self._path.write_text(ics_content)` (local_calendar/store.py),
            # `file_path.read_bytes()` (llama_cpp/entity.py). mkdir/unlink are
            # already bare in _TAXONOMY_COMMON, so Path.mkdir()/Path.unlink()
            # were already caught.
            'write_text', 'read_text', 'write_bytes', 'read_bytes',
        ]),
        ('env', ['os.environ', 'os.getenv']),
        ('log', ['logging.']),
        ('sleep', ['time.sleep', 'asyncio.sleep', 'gevent.sleep']),
    ],
    'js': [
        # BACK-547 (sideeffects-recall-oracle, fifth loop, real-corpus
        # measurement on VS Code's src/vs + extensions, 65,008 functions):
        # this bucket previously had ZERO db/file/env entries — only http/
        # log/sleep — despite js/ts being the language most-tested by the
        # program's own dogfooding (never actually corpus-validated before).
        ('db', [
            # Browser IndexedDB API — the dominant client-side db idiom with
            # no server/db process. Real miss: `indexedDB.deleteDatabase(...)`
            # (src/vs/base/browser/indexedDB.ts:deleteDatabase). Dotted /
            # specific-verb forms => negligible collision risk.
            'indexeddb.open', 'indexeddb.deletedatabase', 'createobjectstore',
            # BACK-718/BACK-726 (sideeffects-recall-oracle/tsx): browser
            # localStorage -- the OTHER dominant client-side storage idiom
            # alongside IndexedDB, simpler key/value form. Real corpus misses:
            # `localStorage.getItem(...)` (excalidraw-app/
            # ExcalidrawPlusIframeExport.tsx), `localStorage.setItem(...)`/
            # `localStorage.getItem(...)` (excalidraw-app/components/
            # DebugCanvas.tsx), `localStorage.clear()` (excalidraw-app/
            # components/TopErrorBoundary.tsx) -- 5 real non-test call sites.
            # Dotted `localstorage.` prefix (browser-global-specific) =>
            # negligible collision risk.
            'localstorage.getitem', 'localstorage.setitem',
            'localstorage.removeitem', 'localstorage.clear',
        ]),
        ('http', [
            'fetch(',
            # Node stdlib http/https modules — real miss: `https.get(...)`
            # (extensions/vscode-test-resolver/src/download.ts:
            # downloadVSCodeServerArchive). Dotted => zero collision risk.
            # NOT added: VS Code's own `requestService.request(...)`
            # wrapper (3 real misses) — a single-repo internal abstraction
            # name, same declined shape as the Python loop's
            # `async_get_clientsession` (BACK-634) and Go's `client.Do`
            # (BACK-633): not a public stdlib/ecosystem idiom, belongs in
            # `.reveal.yaml` project-scoping (BACK-238) if ever addressed.
            'http.get', 'http.request', 'https.get', 'https.request',
        ]),
        # BACK-718/BACK-726 (sideeffects-recall-oracle/tsx, eighteenth
        # language): console.info/debug/trace were missing entirely --
        # verified real corpus miss (Excalidraw's examples/with-script-in-
        # browser/components/ExampleApp.tsx:ExampleApp calls
        # `console.info("Elements :", ...)` twice, unclassified before this
        # fix). Dotted `console.` prefix => zero collision risk, same shape
        # as the three verbs already listed.
        ('log', [
            'console.log', 'console.error', 'console.warn',
            'console.info', 'console.debug', 'console.trace',
        ]),
        ('sleep', ['setTimeout', 'setInterval']),
        # NO env bucket, deliberately (BACK-644, fixed): Node's dominant
        # env-read idiom is `process.env.FOO` / `process.env['FOO']` — a plain
        # property/index READ, not a call. classify_call() only ever sees callee
        # text from range_calls()'s call_expression extraction (nav_calls.py),
        # so no *call*-taxonomy pattern can classify this shape; an
        # ('env', ['process.env']) entry here would be dead code (verified:
        # 0/26 real corpus hits with the pattern present). JS/TS env reads ARE
        # classified now — by collect_effects()'s separate property channel
        # (_ENV_BASES_BY_LANG below), not from this table.
    ],
    'go': [
        ('file', [
            'os.open', 'os.openfile', 'os.create', 'os.remove', 'os.mkdirall',
            'ioutil.readfile', 'ioutil.writefile',
            # BACK-2259: Go 1.16 moved ioutil's file calls into `os`; `os.ReadFile`
            # matched the common bare 'readfile' but `os.WriteFile` matched nothing
            # (6 of the 8 oracle `file` lines missed on client-go). The rest of the
            # `os` file-tree calls with them: the other ioutil replacements, RemoveAll
            # beside Remove, and the permission/link/truncate verbs the Node `fs` verb
            # list (_RECEIVER_VERB_FILTER) already counts. Directory walks read the
            # tree the way ReadDir does. Not added: os.Stat/Lstat/Readlink (metadata
            # lookups, like Python's unlisted os.stat), os.DirFS (no I/O),
            # ioutil.ReadAll (any io.Reader, mostly HTTP bodies). Dotted => no
            # cross-language collision.
            'os.writefile', 'os.removeall', 'os.createtemp', 'os.mkdirtemp', 'os.readdir',
            'os.truncate', 'os.chmod', 'os.chown', 'os.lchown', 'os.chtimes',
            'os.symlink', 'os.link', 'os.copyfs',
            'ioutil.readdir', 'ioutil.tempfile', 'ioutil.tempdir',
            'filepath.walk', 'filepath.walkdir',
        ]),
        # BACK-629 (sideeffects-recall-oracle, real-corpus measurement on
        # k8s.io/client-go): Go had NO http bucket at all — every idiomatic
        # net/http call (`http.Get`, `.RoundTrip(req)` on an http.RoundTripper,
        # the dominant transport-layer idiom in client-go) was silently
        # unclassified. `http_get`/`http_post` in _TAXONOMY_COMMON are
        # snake_case literals (tokenize to one segment, `['http_get']`) and so
        # never matched Go's dotted `http.Get(` (`['http', 'get']`) — a
        # segment-count mismatch, not a missing verb. 'roundtrip' is bare
        # (matches any receiver, e.g. `rt.RoundTrip(req)`, `transport.RoundTrip`)
        # since RoundTripper is the canonical Go net/http transport interface
        # method name and not collision-prone with unrelated domain verbs.
        ('http', [
            'http.get', 'http.post', 'http.head', 'http.postform',
            'http.newrequest', 'http.newrequestwithcontext',
            'roundtrip',
            # BACK-2269: net/http's `req.Header.Get(...)` family. BACK-1406 removed the bare
            # `header` pattern (it matched `header.lower()` in every language); Go's field
            # receiver `Header` followed by its method is unambiguous, and Go-only. Restores
            # the client-go http recall of 15/18 (BACK-2261). `w.Header().Set` (a call
            # receiver, tokenized `header()`) was never matched and still is not.
            'header.get', 'header.set', 'header.add', 'header.values', 'header.del',
        ]),
        # BACK-629: klog (k8s.io/klog, the dominant structured logger across
        # the entire Kubernetes ecosystem) and glog/logrus were silently
        # unclassified — the common bare 'log' pattern only matches a segment
        # that is EXACTLY 'log' (e.g. Go stdlib `log.Println`), and 'klog' is
        # a distinct token, not a substring match, under segment-boundary
        # tokenization. Real miss: `klog.Fatalf(...)` in client-go's azure
        # auth plugin `init()` was unclassified before this fix.
        ('log', ['klog', 'glog', 'logrus']),
        # BACK-629: `os.LookupEnv` (the idiomatic Go form for an optional env
        # read, used throughout client-go's feature-gate machinery) had no
        # pattern at all — only bare 'getenv'/'putenv' exist in
        # _TAXONOMY_COMMON, and 'lookupenv' is a distinct token. Real miss:
        # `os.LookupEnv(...)` in client-go's `envvar.go` feature-gate reader
        # was unclassified before this fix. `os.Setenv`/`os.Unsetenv`/
        # `os.Environ` added for the same reason (all in `os`, none matched).
        ('env', ['os.lookupenv', 'os.setenv', 'os.unsetenv', 'os.environ']),
    ],
    'rust': [
        ('hard_stop', ['std::process::exit']),
        ('file', ['std::fs']),
        ('env', [
            'std::env',
            # BACK-547 ninth loop: `use std::env;` then bare `env::var(...)`/
            # `env::var_os(...)` is the idiomatic form once imported (milli
            # corpus: env_var_or in vector/store.rs) -- the fully-qualified
            # `std::env` entry above never matches this since the `std`
            # segment is absent. 'env::' scoped to rust is unambiguous (not
            # a generic English word like 'debug'/'error' below).
            'env::var', 'env::var_os', 'env::set_var', 'env::remove_var',
        ]),
        # BACK-547 ninth loop: heed (LMDB binding, this corpus's dominant
        # db layer) transactions are acquired via `.read_txn()`/
        # `.write_txn()` -- often the ONLY db-shaped call in a function
        # whose real database access happens through an opaque already-open
        # `&rtxn` parameter with no further textual signal. Not in
        # _TAXONOMY_COMMON at all (no prior language needed them).
        # Deliberately does NOT include a bare `.commit` entry: since
        # per-language tables are merged into BOTH the scoped `rust` table
        # AND the fully-unscoped `_COMPILED_ALL` table (there is no
        # "visible only when scoped" tier), a bare `.commit` pattern
        # regressed the existing BACK-594 `conn`/`connection` precedent
        # live in this loop's own test run --
        # `classify_call('conn.commit')` (unscoped) started returning 'db'
        # again, the same cross-language receiver-name collision BACK-594
        # already declined. `RwTxn`/`RoTxn` are TYPE annotations, never
        # callee text, so a bare-name pattern for them could never actually
        # match anyway. `read_txn`/`write_txn` are safe: compound,
        # heed-specific method names with no found collision.
        ('db', ['read_txn', 'write_txn']),
        # BACK-547 ninth loop (sideeffects-recall-oracle/rust, real-corpus
        # measurement on Meilisearch's milli engine): Rust logging is done
        # almost exclusively via the `tracing`/`log` crates' macros
        # (`tracing::debug!(...)`, or bare `debug!(...)` after a `use
        # tracing::debug` import) -- these were the dominant 'log' miss
        # category once BACK-547's companion fix (macro_invocation added to
        # CALL_NODE_TYPES) made the calls visible at all. Scoped to 'rust'
        # (not common) because bare 'info'/'warn'/'error'/'debug'/'trace'
        # are generic English words with real non-log collision risk in
        # other languages (e.g. Python's `logging.info` already covered by
        # the common `log.` prefix pattern; a bare unscoped 'error' would
        # falsely tag ordinary error-handling calls named `.error()`
        # unrelated to logging).
        ('log', [
            'tracing::info', 'tracing::warn', 'tracing::error',
            'tracing::debug', 'tracing::trace',
            'log::info', 'log::warn', 'log::error', 'log::debug', 'log::trace',
        ]),
    ],
    'java': [
        # BACK-639 (sideeffects-recall-oracle/java, real-corpus measurement on
        # Elasticsearch server): `System.getProperty` is Java's dominant
        # env-config-read idiom (JVM system properties, e.g. `-Des.foo=bar`)
        # and was entirely unclassified — 12/13 real env misses in the
        # stratified sample traced to it (`System.getProperty("es.logs.base_path")`
        # in bootstrap/Bootstrap.java, `System.getProperty("es.index.max_number_of_shards", ...)`
        # in IndexMetadata.java, and 10 more). Dotted `system.` prefix => zero
        # collision risk, same shape as the existing `system.getenv` entry.
        ('env', ['system.getenv', 'system.getproperty']),
    ],
    # BACK-477: Kotlin's kotlin.io File extension functions — none of these
    # match any existing pattern (verified: 'writeText'/'appendText'/etc are
    # single camelCase tokens, tokenizing to e.g. 'writetext', not 'write').
    'kotlin': [
        ('file', [
            'writetext', 'appendtext', 'readtext',
            'writebytes', 'appendbytes', 'readbytes',
            'copyto', 'deleterecursively', 'mkdirs', 'createnewfile',
        ]),
        # BACK-547 (sideeffects-recall-oracle/kotlin, tenth language): SQLDelight's
        # query-execution/transaction idiom is a single camelCase token
        # ('executeAsOne' etc.) — same tokenizer gap as C#'s 'savechangesasync'
        # (BACK-547 8th loop, eighth language). Corpus (Tivi's data/ module, 252
        # files): 68 executeAs*() calls + 4 transactionWithResult() calls across
        # 17 files, 0 unclassified before this fix.
        ('db', [
            'executeasone', 'executeaslist', 'executeasoneornull',
            'transactionwithresult',
        ]),
        # BACK-727 (sideeffects-recall-oracle/kotlin, six-category widening):
        # corpus (full samples/kotlin, not just data/) real http idioms once
        # scope widened past the db-only loop's data/-only survey. Both are
        # two-segment (receiver-scoped), not bare verbs — `create`/`Builder`
        # alone would be catastrophically collision-prone (generic factory-
        # method/builder-pattern names used everywhere), but the full dotted
        # form is this corpus's actual, specific http-client-CONSTRUCTION
        # idiom (Tivi's TiviTrakt.kt / SharedPlatformApplicationComponent.kt):
        # `HttpClientFactory.create(...)` (Ktorfit-adjacent client factory)
        # and `OkHttpClient.Builder()...build()` (OkHttp's fluent builder).
        ('http', [
            'httpclientfactory.create', 'okhttpclient.builder',
        ]),
        # BACK-727: Kotlin coroutines' `delay(...)` is this corpus's entire
        # sleep idiom (2/2 real occurrences, both `ui/` Compose presenters) —
        # `_TAXONOMY_COMMON`'s existing 'sleep'/'usleep' bare words never
        # match it (different verb entirely). Corpus-wide grep (samples/kotlin,
        # ALL directories including test/build) found exactly these same 2
        # call sites and zero non-coroutine collisions within Kotlin itself.
        # `scripts/check_taxonomy_collisions.py` flagged real cross-language
        # exposure in the unscoped `_COMPILED_ALL` fallback (java 122,
        # typescript 90, go 52, csharp 38, ruby 14, swift 8, ...) -- accepted
        # anyway, same conscious trade-off already baselined for `js:http:fetch`
        # (java 759, ruby 442, typescript 485 hits) and `swift:http:perform`
        # (ruby 261 hits): spot-checking typescript's hits shows most are the
        # SAME real async-sleep idiom (`await delay(300)`, a hand-rolled
        # setTimeout-Promise wrapper) rather than a false positive; java's
        # `listener.delay(...)` (an ActionListener combinator, Elasticsearch)
        # is the one real non-sleep meaning found, concentrated in a single
        # class's usage -- a residual miss risk confined to the unscoped
        # fallback path, which real per-file analysis never takes (always
        # passes language='kotlin' for a .kt file). Written to
        # tests/fixtures/taxonomy_collision_baseline.json.
        ('sleep', ['delay']),
    ],
    # BACK-477: Swift's dominant file-write idiom is `"...".write(toFile:...)`
    # / `data.write(to: url)` — the argument label carrying the file-specific
    # meaning isn't visible to classify_call (callee text only), but a bare
    # `write` callee is Swift-specific enough here (scoped via `language`) to
    # not collide with other 'write' meanings the way an unscoped common
    # pattern would.
    'swift': [
        # BACK-547 Swift sideeffects-recall-oracle (eleventh/final language):
        # Apollo GraphQL's `client.fetch(query:)` / `client.perform(mutation:)`
        # (plus the completion-handler/async overloads `fetchWithResult` /
        # `performWithResult`) are the dominant network idiom in Kickstarter's
        # KsApi service layer — 100+ call sites across Service.swift and its
        # ApolloClient extensions, all unclassified before this fix. The
        # tokenizer doesn't split camelCase (same shape as C#'s
        # `SaveChangesAsync`), so `fetchwithresult`/`performwithresult` need
        # their own entries alongside the bare `fetch`/`perform` forms.
        # Receiver names vary too much (apiService/client/asyncClient/
        # sharedClient/self) for a receiver-suffix mechanism, so this is a
        # bare-verb bucket entry instead — scoped to `swift` only, so it can
        # never fire for Ruby's unrelated `reviewable.perform(...)` (Discourse
        # action dispatch, 230 corpus hits) or similar per-language verbs.
        # Corpus-wide collision check (samples/swift, all 5,327 files): the
        # only non-network `.perform(` is a local, project-specific
        # `UIView.perform(animated:closure:)` static helper (2 call sites in
        # one file) — accepted, same conservative trade-off as Kotlin's
        # declined `Store` receiver but inverted: here the network reading
        # overwhelmingly dominates (65+ sites) rather than the reverse.
        # `dataTask` (URLSession's raw completion-handler API, NSURLSession.swift)
        # is rarer (3 corpus hits) but unambiguous.
        ('http', [
            'fetch', 'perform', 'fetchwithresult', 'performwithresult', 'datatask',
            # BACK-728: `session.downloadTask(with:completionHandler:)` --
            # URLSession's download-to-disk sibling of `dataTask`, found
            # widening scope past KsApi/ to RichPushNotifications' push-
            # notification-attachment fetch (the only corpus occurrence,
            # in `NotificationService.swift`; zero non-swift hits anywhere
            # in samples/).
            'downloadtask',
        ]),
        # BACK-728 (sideeffects-recall-oracle/swift, six-category widening):
        # widened corpus scope (full samples/swift, not just KsApi/) surfaced
        # a real db idiom the original http-only loop never scoped past:
        # Kickstarter's OAuth-token storage wraps the Security framework's
        # raw C API (`Library/Sources/Library/Library/Keychain.swift`) —
        # `SecItemAdd`/`SecItemUpdate`/`SecItemDelete`/`SecItemCopyMatching`
        # are bare, receiverless calls (unambiguous Apple Security-framework
        # names, zero corpus-wide collision — verified against every
        # language's samples/ tree, the only hits are this same Keychain.swift
        # file). Callers reach the wrapper via a dotted `Keychain.<verb>`
        # receiver (`AppEnvironment.swift`'s `storeOAuthTokenToKeychain`/
        # `fetchOAuthTokenFromKeychain`/`removeOAuthTokenFromKeychain`, plus
        # `Library-Keychain-iOSTests/KeychainTests.swift`), a project-specific
        # type name with no cross-language collision risk.
        ('db', [
            'secitemadd', 'secitemupdate', 'secitemdelete', 'secitemcopymatching',
            'keychain.storepassword', 'keychain.fetchpassword',
            'keychain.deletepassword', 'keychain.haspassword',
            'keychain.deleteallpasswords',
            # `UserDefaults`/`userDefaults` (a `KeyValueStoreType`-typed
            # variable, same lowercase-tokenized receiver either way) local
            # key-value persistence — same "local persisted store" category
            # TSX/JS's own loop already classifies as db for browser
            # localStorage (BACK-718/BACK-726). Two-segment, receiver-scoped:
            # `userdefaults.set`/`.dictionary`/`.register` cover
            # `AppEnvironment.swift`'s `saveEnvironment`/`fromStorage` and
            # `AppDelegate.swift`/`OnboardingView.swift`'s
            # `userDefaults.set(true, forKey:...)`. `UserDefaults.standard
            # .register(defaults:...)` (Service.swift) is a three-segment
            # chain the two-segment pattern can't reach (sliding-window
            # matching requires the pattern's segments to be CONSECUTIVE, and
            # `standard` sits between `userdefaults` and `register`) — added
            # as its own exact three-segment entry rather than a bare
            # `register` (a generic, collision-prone verb on its own).
            'userdefaults.set', 'userdefaults.dictionary',
            'userdefaults.standard.register',
        ]),
        ('file', [
            'write',
            # BACK-728: `FileManager.default.moveItem(at:to:)` — the widened
            # corpus's one real non-`write` file idiom
            # (RichPushNotifications/NotificationService.swift's push-
            # notification-attachment handling). Exact three-segment match
            # (not a bare `moveitem` or `filemanager` receiver-shape
            # heuristic): corpus-wide check found `FileManager` alone is a
            # common enough type/receiver name (6 other swift files, plus
            # unrelated hits in go/java/js/kt/ts/tsx samples for their own
            # `FileManager`-ish types) that only the full dotted chain is a
            # safe, precise scope.
            'filemanager.default.moveitem',
        ]),
        # BACK-728: `Bundle.main.infoDictionary` (`ServiceType.userAgent`'s
        # app-version/bundle-metadata read, `MFMailComposeViewController
        # .support`'s support-email diagnostics) is Kickstarter's dominant
        # build-metadata/env-config read once scope widened past KsApi/. Its
        # subscript form `Bundle.main.infoDictionary?[...]` is call-shaped in
        # this grammar but is not a call (BACK-2074), so that read now comes
        # through the property channel (_ENV_BASES_BY_LANG['swift']); this
        # entry still names the dotted form when it is a real callee.
        ('env', ['bundle.main.infodictionary']),
        # BACK-498 quick win: NSLog/os_log are Swift/Cocoa's logging calls —
        # bare `print` deliberately stays unclassified (matches tier1 Java/C#/
        # Python treatment of stdout writes as non-log), but NSLog/os_log are
        # unambiguous logging APIs, not print wrappers.
        #
        # BACK-728: Firebase Crashlytics' `Crashlytics.crashlytics()` factory
        # call (Kickstarter's crash-reporting/log idiom, `AppEnvironment
        # .swift`/`OAuth.swift`/`AppDelegate.swift`, 6 real corpus sites) is
        # always immediately chained into `.log(format:...)` or
        # `.record(error:...)` — but nav_calls' fluent-chain callee collapse
        # (BACK-415) means classify_call() only ever sees the FINAL segment
        # of that chain (bare `log`/`record`), and bare `record` is a
        # catastrophically generic English verb unsafe to add on its own
        # (recording state, tape/audio recording, etc). Matching the
        # `Crashlytics.crashlytics` FACTORY call instead — its own distinct
        # call node, visible separately from the chained `.log`/`.record` --
        # captures every real corpus site through one precise, zero-collision
        # two-segment pattern (verified corpus-wide: `Crashlytics.crashlytics(`
        # has zero non-swift hits in any language's samples/ tree) without
        # ever touching the dangerous bare-verb form.
        ('log', ['nslog', 'os_log', 'crashlytics.crashlytics']),
        # BACK-728: `DispatchQueue.<queue>.asyncAfter(deadline:...)` is this
        # corpus's dominant non-test sleep/delay idiom (GCD's callback-based
        # timer, 5 real sites: UIRefreshControl+StartRefreshing.swift,
        # MessageBannerView.swift, VideoFeedToastContainerView.swift,
        # VideoFeedVideoPlayer.swift x2, AppDelegate.swift) — `Task.sleep`/
        # `Thread.sleep` already recall via `_TAXONOMY_COMMON`'s pre-existing
        # bare `'sleep'` pattern (a single-segment match against any segment
        # named `sleep`, already firing on `Task.sleep(...)` before this
        # loop). `asyncAfter` is a distinct compound word the tokenizer
        # cannot decompose into `sleep`. Bare (not receiver-scoped): the
        # queue variable varies (`.main`, `.global()`, custom serial queues),
        # so a fixed receiver chain like `dispatchqueue.main.asyncafter`
        # would miss real corpus variants. Corpus-wide collision check
        # (samples/*, all languages): every `asyncAfter` hit outside
        # `samples/swift` is itself a `.swift` file under
        # `samples/zig/ghostty/macos` (Ghostty's embedded native macOS Swift
        # UI, gated the same way as this table by the FILE's own detected
        # language, not the sample directory name) — the same real GCD idiom,
        # not a collision.
        ('sleep', ['asyncafter']),
    ],
    # csharp/ruby/cpp: --sideeffects/--boundary classify_call() was never
    # actually gated to Python/TS (the docs claiming that were stale — these
    # three already worked via _TAXONOMY_COMMON alone); this adds their
    # dominant per-language idioms for parity with the other 8 languages that
    # already have a dedicated bucket (php/python/js/go/rust/java/kotlin/swift).
    'csharp': [
        ('db', [
            'executereader', 'executenonquery', 'executescalar', 'savechanges',
            # BACK-547 C# sideeffects-recall-oracle (eighth language): the
            # tokenizer doesn't split camelCase, so 'savechanges' never
            # matched EF Core's async overload as its own segment. Dominant
            # real corpus miss: 10/15 pre-fix recall misses, all
            # `await dbContext.SaveChangesAsync(...)` -- the standard EF
            # Core save idiom used throughout Jellyfin's repository layer
            # (DeviceManager, UserManager, KeyframeRepository,
            # ChapterRepository, and 3 migration routines). 37 corpus
            # occurrences across 16 files, 0 non-EF collisions found.
            'savechangesasync',
        ]),
        ('http', [
            'getasync', 'postasync', 'putasync', 'deleteasync', 'sendasync',
        ]),
        ('file', [
            'writealltext', 'readalltext', 'writealllines', 'readalllines',
            'createdirectory', 'streamwriter', 'filestream',
            # BACK-547 C# recall-oracle: StreamReader is StreamWriter's
            # equally-common read-side counterpart (already listed above)
            # but was entirely absent. Real corpus misses:
            # EncodedRecorder.StartStreamingLog, M3uParser.Parse (both
            # `new StreamReader(...)`).
            'streamreader',
        ]),
        ('env', ['getenvironmentvariable']),
        ('log', [
            'loginformation', 'logerror', 'logwarning', 'logdebug', 'logcritical',
        ]),
        # 'task.delay' kept 2-segment (not bare 'delay') to avoid colliding
        # with unrelated domain uses of a generic word like a UI/animation delay.
        ('sleep', ['task.delay']),
    ],
    'ruby': [
        ('file', [
            'file.write', 'file.read', 'file.delete',
            'fileutils.rm', 'fileutils.mkdir_p',
            # BACK-547 sixth loop (Ruby sideeffects-recall-oracle, Discourse
            # corpus): 'rm_f'/'rm_rf' are distinct tokens from 'rm' under
            # segment-boundary matching (`FileUtils.rm_rf(...)` doesn't
            # contain 'rm' as its own segment). Real corpus misses:
            # lib/socket_server.rb:stop, lib/directory_helper.rb:remove_tmp_directory.
            'fileutils.rm_f', 'fileutils.rm_rf',
        ]),
        ('db', [
            # BACK-547 sixth loop: ActiveRecord CRUD/query verbs, previously
            # declined here as "too collision-prone" without corpus evidence.
            # Measured instead: Discourse's real `.where(`/`.pluck(`/
            # `.find_by(`/`.update_all(`/`.delete_all(`/`.destroy_all(` call
            # sites are overwhelmingly on Model-constant or relation-shaped
            # receivers (`User.where`, `posts.where`, `scope.pluck`, ...);
            # grepping the whole corpus for a custom `def where`/`def pluck`/
            # `def update_all`/`def delete_all`/`def destroy_all` found only
            # 4 total, all themselves DB/cache-adjacent helpers (a preloader
            # shim, a cached-view class) — no unrelated-domain collision
            # found. Oracle recall on this bucket: 13.5% -> majority of the
            # remaining db miss category once these land (37 oracle db
            # instances in the sample, only 5 hit pre-fix).
            'where', 'pluck', 'find_by', 'find_by!',
            'update_all', 'delete_all', 'destroy_all',
            # Raw `pg` gem usage (bypassing ActiveRecord entirely) -- corpus:
            # 8 real occurrences, all `PG.connect(...)` (import/migration
            # tooling that opens its own connection). Dotted two-segment
            # pattern, negligible collision risk.
            'pg.connect',
        ]),
        ('http', [
            'net::http', 'httparty', 'faraday',
            # BACK-547 sixth loop: 'net::http' alone only matched
            # `Net::HTTP.get`/`.post`/`.start`-shaped calls; real corpus
            # traffic also constructs a request object directly
            # (`Net::HTTP::Post.new(uri)`) before `.request(...)`-ing it on an
            # instance -- the instance `.request(` call itself stays
            # unclassified (same collision-prone bare-verb shape as Go's
            # `client.Do`, deliberately declined), but the construction step
            # is real signal and corpus-safe (`Net::HTTP::Get`/`Post`/`Put`/
            # `Delete`/`Head` are not generic class names).
            'net::http::get', 'net::http::post', 'net::http::put',
            'net::http::delete', 'net::http::head',
        ]),
    ],
    'c': [
        # BACK-718/BACK-721 (sideeffects-recall-oracle loop, Redis `src/`
        # corpus): plain C has no dotted-receiver syntax, so classify_call()'s
        # segment-subsequence matching can only ever equal a bare call's
        # WHOLE fused identifier as one token -- there is no prefix/suffix
        # matching for camelCase-fused names (same limitation noted for C#'s
        # SaveChangesAsync/Kotlin's executeAsOne). C had zero language-scoped
        # entries before this loop (fell back to _TAXONOMY_COMMON only), and
        # _TAXONOMY_COMMON's generic verbs never matched any of Redis's three
        # dominant idioms below -- pre-fix corpus recall was 41.03% (log 0%,
        # http 0%, file 50%).
        #
        # log: serverLog/serverLogRaw (server.c) is the project's own
        # structured-logging wrapper around vsnprintf+write, used at 800+
        # call sites -- the single largest miss in the corpus (log 0%->near
        # total). serverPanic/_serverAssert/serverAssertWithInfo are the
        # fatal-error counterparts (also log a message before aborting).
        ('log', [
            'serverlog', 'serverlograw', 'serverpanic',
            '_serverassert', 'serverassertwithinfo',
        ]),
        # http: Redis has no HTTP client/server (it IS a database) -- the
        # corpus's real network boundary is the POSIX socket API, wrapped by
        # its own `anet*` helpers (anet.c). Only the anet* compound names are
        # added: bare 'connect'/'accept'/'listen'/'socket'/'send'/'recv' were
        # tried first and REVERTED after scripts/check_taxonomy_collisions.py
        # (run against every language's real corpus, not just C's) found they
        # are catastrophically overloaded generic English verbs elsewhere --
        # 'accept' alone hits 3,947 Java call sites, 'connect' 3,557 C++ and
        # 194 Go, 'send' hits every language from Swift to Ruby -- and two
        # existing hard invariants broke in _COMPILED_ALL (unscoped) mode:
        # `engine.connect` silently stopped classifying as 'db' (the existing
        # _RECEIVER_TAXONOMY fallback never got a chance to run once a verb
        # match short-circuited it) and `mailer.send` started wrongly
        # classifying as 'http'. Plain C's lack of receiver/dot syntax means
        # there is no way to scope these six verbs narrower than "the whole
        # call", so -- like Go's declined bare `Do` and C++'s declined bare
        # `Do`-shaped verbs -- they are declined outright rather than fixed.
        # The residual http miss this leaves (raw POSIX accept/connect/send/
        # recv calls not wrapped by an anet* helper) is real and open.
        ('http', ['anettcpconnect', 'anetunixconnect', 'anettcpgenericconnect']),
        # file: fopen/fwrite/fread/fclose (_TAXONOMY_COMMON) already cover
        # Redis's plain stdio use, but its RDB/AOF persistence subsystem is
        # built on its own `rio` (redis I/O) abstraction (rio.c) -- rioWrite/
        # rioRead and the rioWriteBulk* family are the actual byte-level
        # primitives; rdbWriteRaw (rdb.c) is the one-hop wrapper every
        # rdbSave*() helper bottoms out through. (rdbSave*/rdbLoad* themselves
        # were deliberately NOT added: they're a multi-level call chain
        # calling each other, not a flat idiom family, and reveal only
        # classifies direct calls -- adding the whole family would just move
        # the miss one level down, not fix it. See the oracle's
        # build_oracle.py for the corpus evidence this was checked against.)
        # fflush is a standard C stdio primitive missing from
        # _TAXONOMY_COMMON's file bucket entirely (only fopen/fwrite/fread/
        # fclose/fputs are listed) -- real corpus misses: rio.c's
        # rioFileFlush() wraps it directly, and redis-cli.c's interactive
        # output path calls it 5+ times. Scoped to 'c' rather than promoted
        # to common, matching this loop's discipline of only fixing what the
        # corpus confirmed (same choice Go's loop made for os.Setenv/
        # os.Environ rather than generalizing to _TAXONOMY_COMMON).
        ('file', [
            'riowrite', 'rioread', 'rdbwriteraw', 'fflush',
            'riowritebulkcount', 'riowritebulkstring',
            'riowritebulklonglong', 'riowritebulkdouble',
        ]),
        # setenv/unsetenv: same gap as Go's os.Setenv/os.Unsetenv miss
        # (BACK-629) -- _TAXONOMY_COMMON only has bare getenv/putenv. Real
        # miss: setproctitle.c's spt_copyenv() calls setenv() directly while
        # rebuilding the environment array after clearenv().
        ('env', ['setenv', 'unsetenv']),
        # nanosleep: _TAXONOMY_COMMON's sleep bucket only has 'sleep'/
        # 'usleep' -- POSIX's higher-resolution nanosleep() (used by
        # `debug sleep` in debug.c) was unclassified.
        ('sleep', ['nanosleep']),
    ],
    'cpp': [
        # BACK-547 fourth language (C++ sideeffects-recall-oracle loop,
        # Godot engine `core/` corpus): 'ofstream'/'ifstream'/etc. above are
        # generic-stdlib C++ file I/O, but a codebase built on a
        # cross-platform engine abstraction almost never calls them
        # directly — `FileAccess::open`/`->store_*`/`->get_*` is the idiom
        # actually used (verified: every real `get_buffer`/`store_buffer`
        # call site across core/servers/drivers is on a FileAccess-derived
        # receiver, no collision found). 'fileaccess' catches the static
        # factory (`FileAccess::open(...)`); the verbs catch instance calls.
        ('file', [
            'ofstream', 'ifstream', 'fstream', 'freopen',
            'fileaccess', 'diraccess',
            'store_line', 'store_string', 'store_buffer',
            'store_8', 'store_16', 'store_32', 'store_64',
            'get_as_text', 'get_buffer',
        ]),
        ('http', [
            'curl_easy_perform', 'curl_easy_setopt', 'curl_easy_init',
        ]),
        # bare 'sleep'/'exit'/'abort'/'getenv' already covered by
        # _TAXONOMY_COMMON; 'sleep_for' (std::this_thread::sleep_for) is the
        # one idiom common doesn't reach, since it doesn't contain 'sleep' as
        # its own segment.
        # 'delay_usec'/'delay_msec' are the same OS-singleton-wrapper idiom
        # as the 'env' additions below (`OS::get_singleton()->delay_usec(...)`)
        # — verified real, unambiguous call sites (core_bind.cpp:OS::delay_usec/
        # delay_msec).
        ('sleep', ['sleep_for', 'delay_usec', 'delay_msec']),
        # Same recall-oracle loop: bare 'getenv'/'putenv' (_TAXONOMY_COMMON)
        # never matches the cross-platform-engine OS-singleton wrapper idiom
        # (`OS::get_singleton()->get_environment(...)`) — verified real,
        # unambiguous call sites (core_bind.cpp:OS::get_environment/
        # set_environment/has_environment/unset_environment).
        ('env', ['get_environment', 'set_environment', 'has_environment', 'unset_environment']),
        # 'print_line'/'print_error'/'print_verbose' and the WARN_PRINT/
        # ERR_PRINT macros (case-insensitive segment match) are the
        # dominant logging idiom in engine code built this way — distinct
        # enough spellings that they don't collide with unrelated C++
        # (same shape as Go's klog/glog/logrus addition, BACK-629).
        ('log', [
            'spdlog::info', 'spdlog::warn', 'spdlog::error',
            'print_line', 'print_error', 'print_verbose',
            'warn_print', 'err_print',
        ]),
    ],
    # BACK-722 (sideeffects-recall-oracle, thirteenth language, first
    # BACK-718 slice after C): Kong API Gateway `kong/` (samples/lua/kong,
    # 605 files). Lua had NO entry at all before this loop -- every .lua
    # file fell all the way through to the fully-unscoped _COMPILED_ALL
    # table (see _COMPILED_COMMON_ONLY's comment, the loop's single biggest
    # finding: this silently classified ordinary `table.insert(t, x)` /
    # bare `select('#', ...)` as 'db' via Python/PHP's scoped bare verbs
    # leaking through). Kong's dominant idiom throughout its DAO/connector
    # layer is Lua's own colon method-call syntax (`conn:query(sql)`,
    # `self.connector:escape_literal(x)`, `httpc:request_uri(url)`) --
    # `classify_call`'s tokenizer (_DELIM_RE) didn't split on `:` at all
    # before this loop, so every colon call collapsed to ONE opaque glued
    # segment (`"self:query"`) that could never match ANY pattern regardless
    # of taxonomy content -- fixed at the tokenizer level (_DELIM_RE), the
    # single biggest recall driver this loop (61.62%->86%+ alone), same
    # shape as Rust's macro_invocation node-type gap.
    #
    # Bare 'insert'/'select'/'update'/'delete' (Python/PHP's own scoped db
    # verbs, BACK-636) were corpus-checked and DECLINED for Lua, not just
    # skipped: `table.insert`/`table.remove` (Lua stdlib, ~80/4 corpus call
    # sites) and bare `select(...)` (Lua's builtin vararg-count idiom) use
    # 'insert'/'select' for something completely unrelated to a database;
    # `digest:update(chunk)` (OpenSSL streaming hash update,
    # plugins/basic-auth/crypto.lua) and `dict:delete(...)`/`lru:delete(...)`/
    # `kong_shm:delete(...)` (ngx.shared.DICT / mlcache in-memory cache
    # eviction, not postgres/cassandra) corpus-confirm 'update'/'delete' the
    # same way -- the exact BACK-633/636 collision-prone-generic-verb class,
    # corroborated in a Lua-specific idiom pair.
    'lua': [
        ('db', [
            # Kong's own postgres/cassandra DAO+connector verbs -- checked
            # bare-colon-call receivers corpus-wide (self/connector/
            # connection/conn/r/lconn for query; self/connector for
            # escape_literal; DAO-shaped names for upsert), zero non-db hits
            # found (unlike insert/select/update/delete above). 'query' was
            # already an accepted cross-language _COMPILED_ALL exposure via
            # python/php's own pre-existing bare 'query' entry (BACK-636) --
            # this addition changes nothing about that exposure, only adds
            # lua-scoped matching. 'upsert' is a genuinely new token
            # (scripts/check_taxonomy_collisions.py: Java 32 / Zig 31 /
            # Kotlin 30 / Ruby 16 / TS 11 hits) but kept -- "upsert" carries
            # no OTHER common meaning in any of those languages (unlike
            # 'truncate' below), so even an unscoped hit is overwhelmingly
            # likely to be a real db upsert operation, not a collision.
            'query', 'escape_literal', 'upsert',
            # pgmoon (lua-postgres driver) / cassandra: bare module-name
            # words, corpus-checked (16 / 2 files respectively), no
            # collision risk -- distinctive enough not to appear as an
            # ordinary identifier anywhere else.
            'pgmoon', 'cassandra',
            # DECLINED: bare 'truncate', despite 10/10 clean DAO-shaped
            # corpus evidence in Lua itself (db/dao/init.lua's DAO:truncate,
            # connector:truncate). check_taxonomy_collisions.py found real,
            # ambiguous cross-language exposure via _COMPILED_ALL (unscoped
            # mode): Java 572, Go 217, Zig 98, Ruby 179, TS 94, Rust 39,
            # C++ 32 hits -- unlike 'upsert', 'truncate' has a completely
            # unrelated, common, non-db meaning in most of those languages
            # (POSIX ftruncate/Windows SetEndOfFile-shaped FILE truncation:
            # C's ftruncate, .NET Stream.SetLength-adjacent truncate
            # wrappers, Go's os.Truncate). Same declined-bare-verb shape as
            # the C loop's POSIX connect/accept/send/recv and every prior
            # loop's BACK-633/636 class -- one residual Lua 'db' miss left
            # open (db/strategies/postgres/connector.lua:truncate) rather
            # than risk a file-vs-db false positive elsewhere.
        ]),
        ('file', [
            # io.popen: COMMON's bare 'open(' pattern already catches
            # `io.open(...)` (tokenizes to a segment 'open', matching the
            # common pattern directly) but NOT `io.popen(...)` -- 'popen' is
            # a distinct segment, not a substring match (by design, see
            # module docstring). io.write/io.read: receiver-scoped to the
            # literal 'io' module (two-segment, not a bare 'write'/'read'
            # verb -- those stay unscoped everywhere per the conservative
            # philosophy, same reasoning as declining bare 'request' above).
            # os.remove: Lua/POSIX file deletion, unambiguous, corpus-
            # confirmed (cmd/start.lua's cleanup_dangling_unix_sockets).
            'io.popen', 'io.write', 'io.read', 'os.remove',
            # DECLINED: `pl_file.write(...)` (cmd/hybrid.lua:generate_cert,
            # Penlight's file module) -- `pl_file` is a local require()
            # alias, not a fixed stdlib name; same class as Python's
            # declined `async_get_clientsession` (project-specific idiom
            # tied to a variable name a taxonomy pattern can't reach
            # generically). One residual 'file' miss left open.
        ]),
        ('http', [
            # `local http = require("resty.http"); local httpc = http.new()`
            # -- OpenResty's cosocket-based HTTP client, the dominant (only)
            # outbound-HTTP idiom in this corpus; Kong has no raw POSIX
            # socket idiom the way Redis/C did (C loop's declined bare
            # connect/accept/send/recv class doesn't apply the same way
            # here -- OpenResty wraps it all behind resty.http/ngx.socket).
            'http.new', 'request_uri',
            # ngx.location.capture: nginx subrequest (init.lua's buffered-
            # proxy path) -- three-segment, unambiguous.
            'ngx.location.capture',
            # ngx.socket.{tcp,udp,connect,stream}: raw cosocket creation,
            # used by the unix-domain-socket plugin-server RPC transport
            # and a handful of DNS/stream modules. Two-segment prefix
            # (trailing-delimiter convention, same shape as COMMON's
            # 'redis->') matches all four verbs via one pattern.
            'ngx.socket.',
        ]),
        # NOTE: bare `httpc:request(`/`httpc:connect(`/`ngx.socket.connect`'s
        # own verb 'connect' was considered and DECLINED as its own separate
        # bare pattern -- same finding as the C loop's declined POSIX
        # connect/accept/send/recv (scripts/check_taxonomy_collisions.py:
        # 'connect' is a catastrophic cross-language collision, 3,557 C++
        # hits, 194 Go hits, from that loop's own measurement). 'request'
        # bare was also considered and declined: it would wrongly tag every
        # `kong.request.get_headers()`/`kong.request.get_method()`/etc PDK
        # accessor call (Kong's OWN incoming-request API, used constantly
        # in every plugin) as an outbound 'http' effect -- `kong.request.*`
        # contains the segment 'request' as a contiguous subsequence match.
        # request_uri (above) is unaffected -- distinctive enough that no
        # kong.request.* accessor is named exactly that.
    ],
    # BACK-718/BACK-725 (Zig, fourteenth side-effect-recall language). Corpus:
    # TigerBeetle (samples/zig/tigerbeetle/src, distributed financial db) --
    # a distinctive shape for a receiverless-verb-poor language: Zig has real
    # dot-receiver syntax (unlike C/Lua-without-`:`), but its dominant io
    # boundary is TigerBeetle's OWN thin storage/network wrapper object
    # (`io.read`/`io.write`/`io.connect`/etc, not a stdlib call), so the same
    # "scope a two-segment `io.<verb>` pattern instead of a bare verb"
    # technique the Lua loop used for `io.write`/`io.read` (file) applies
    # again here, plus its network counterpart (`io.connect`/`io.accept`/
    # `io.listen`/`io.recv`/`io.send`) -- corpus-confirmed the dominant,
    # in fact ONLY, network-boundary idiom in this corpus (message_bus.zig,
    # cdc/amqp.zig, testing/vortex/faulty_network.zig). Two-/three-segment
    # scoped patterns carry the same "can't cross-language-collide" safety
    # property check_taxonomy_collisions.py's own docstring describes for
    # `_TAXONOMY_BY_LANG` entries -- checked anyway (see the module's own
    # zig-scoped bare additions below for the ones that DO need the corpus
    # check, since they're single-segment).
    'zig': [
        ('file', [
            # TigerBeetle's storage abstraction (storage.zig/io.zig):
            # `grid.superblock.storage.read_sectors(...)`/
            # `client_replies.storage.write_sectors(...)` -- corpus-wide the
            # ONLY two call sites for on-disk sector I/O in the whole
            # codebase (io/linux.zig's own io_uring `prep_read`/`prep_write`
            # submission-queue setup is a single internal call site each,
            # not a corpus-wide idiom worth a pattern). Distinctive compound
            # names, no cross-language collision risk (checked below).
            'read_sectors', 'write_sectors',
            # Two-segment `io.<verb>`, scoped narrower than a bare
            # 'read'/'write' verb (which would be a catastrophic collision,
            # same class as the C/Lua loops' declined bare send/recv) --
            # same technique as Lua's `io.write`/`io.read` file-bucket
            # entry (this table's 'lua' key above), unrelated module
            # despite the identical receiver name (Lua's `io` is the
            # stdlib file module; TigerBeetle's `io` is its own IO/event
            # loop object) -- coincidence, not a shared mechanism.
            'io.write', 'io.read', 'io.fsync', 'io.open_data_file',
            # Zig stdlib file/dir idioms -- camelCase compounds, tokenizer
            # doesn't split camelCase so each is its own distinct segment
            # (same shape as C#'s SaveChangesAsync miss): `std.fs.cwd().
            # openDir(...)`/`project_root.openDir(...)` (stdx/shell.zig,
            # the dominant file-tree-walk idiom), `std.fs.cwd().
            # openFile(...)`, `std.fs.cwd().makeOpenPath(...)`/`.deleteTree
            # (...)` (build_multiversion.zig temp-dir lifecycle),
            # `std.fs.selfExePath(...)`/`std.fs.cwd().statFile(...)`
            # (multiversion.zig's self-executable-path resolution).
            'opendir', 'openfile', 'makeopenpath', 'deletetree',
            'selfexepath', 'statfile',
            # Second measurement pass (post first taxonomy cut, 81.48% file
            # recall): `std.fs.copyFileAbsolute(...)` (testing/vortex/
            # supervisor.zig replica_install), `std.fs.cwd().
            # realpathAlloc(...)` (multiversion.zig print_information) --
            # both distinctive camelCase compounds, same shape as the first
            # batch. `posix.pwrite(...)`/`posix.fsync(...)` (io/linux.zig's
            # own io_uring completion-path fallback and directory-fsync-
            # after-write durability call) -- bare POSIX syscall names,
            # corpus-collision-checked below (universally file-I/O-only
            # across every language's corpus, unlike e.g. 'read'/'write'
            # alone -- 'fsync'/'pwrite' carry no other common meaning).
            'copyfileabsolute', 'realpathalloc', 'pwrite', 'fsync',
            # DECLINED: `std.fs.File{ .handle = fd }` (io/common.zig
            # aof_blocking_close) -- a STRUCT LITERAL construction, not a
            # call node at all; classify_call only ever sees callee text
            # from an actual call expression, so there is no mechanism to
            # attribute this without a new struct-literal-effects channel
            # (same class of structural gap as TypeScript's BACK-644
            # property-read miss, out of scope for a taxonomy-only fix).
            # One residual 'file' miss left open for this reason.
        ]),
        ('http', [
            # TigerBeetle has no HTTP client; the network-boundary
            # equivalent is its own IO object's connection-lifecycle verbs
            # (message_bus.zig's `bus.io.connect/.accept/.listen/.recv/
            # .send/.send_now`, cdc/amqp.zig's own `connect`/`send`/
            # `receive` AMQP-transport methods, testing/vortex/
            # faulty_network.zig's fault-injection proxy). Two-segment
            # `io.<verb>` scoping is the load-bearing safety property here:
            # bare 'connect'/'accept'/'listen'/'send'/'recv' were the C
            # loop's declined POSIX-socket class (catastrophic collision,
            # 3,947 Java `accept` hits alone) and Lua's declined
            # `httpc:connect`/bare `request` class -- scoping to the
            # two-segment 'io.<verb>' shape avoids that exposure entirely
            # (a bare 'io' RECEIVER is comparatively rare and, per
            # `_RECEIVER_TAXONOMY`'s existing conservative design, still
            # only ever a receiver-fallback signal, not a verb match).
            'io.connect', 'io.accept', 'io.listen', 'io.recv',
            'io.send', 'io.send_now',
            # cdc/amqp.zig's own AMQP wire-protocol methods reuse the same
            # 'connect'/'send'/'receive' verbs but on a DIFFERENT receiver
            # shape (`self.connect(...)`/`amqp.send(...)`) -- not narrowed
            # to 'io.' there, so NOT separately added as a bare pattern
            # (would reintroduce the declined-bare-verb exposure); the
            # cdc/amqp.zig hits in this loop's sample all happen to ALSO
            # route through `self.io.*` internally one level down in the
            # same function body, so `io.<verb>` still catches them at
            # function-body granularity without a bare-verb addition.
            #
            # Second measurement pass: some corpus call sites go straight to
            # POSIX/`std.net` without going through the `io` wrapper at all
            # (`trace/statsd.zig:init_udp`'s `std.posix.connect(...)`,
            # `stdx/unshare.zig:linux_ip_link_loopback`'s
            # `std.posix.socket(...)`, `scripts/devhub.zig:devhub_metrics`'s
            # `std.net.tcpConnectToAddress(...)`). Two-segment
            # 'posix.<verb>' (matches both the fully-qualified `std.posix.X`
            # form and the common local-alias `const posix = std.posix;`
            # form via subsequence matching) is scoped exactly like `io.
            # <verb>` above -- NOT the declined bare 'connect'/'socket'
            # alone. `std.net.` (trailing-delimiter prefix convention,
            # same shape as Lua's `ngx.socket.` entry) catches any
            # `std.net.*` call regardless of the specific verb.
            'posix.connect', 'posix.accept', 'posix.socket', 'std.net.',
        ]),
        ('env', [
            # `std.process.getEnvVarOwned(...)` -- Zig's actual
            # env-var-read API (distinct from the older/simpler
            # `std.posix.getenv`, already covered by COMMON's bare
            # 'getenv'). CamelCase compound, tokenizer doesn't split it,
            # distinct token from COMMON's 'getenv'. `std.process.
            # getEnvMap(...)` -- the whole-environment-map variant
            # (stdx/shell.zig's Shell.create).
            'getenvvarowned', 'getenvmap',
        ]),
        ('log', [
            # `std.debug.print(...)` -- Zig's raw stdout/stderr debug-print
            # primitive, used corpus-wide for benchmark/test-harness output
            # where `std.log` would be too heavyweight (`stdx/testing/
            # bench.zig:report`, `lsm/binary_search.zig:random_search`
            # (gated by a LOCAL bool parameter confusingly also named
            # `log`, unrelated to std.log), `stdx/shell.zig:close`'s timing
            # report). Two-segment `debug.print` -- NOT bare 'print' (that
            # would be the same catastrophic collision class as Python's
            # print()/JS's console.log, declined everywhere this program
            # has touched a receiverless print idiom). 'debug' as a
            # receiver-like segment paired specifically with 'print' is a
            # safe, narrow pair no other corpus language's own hits
            # (checked: zero cross-language `debug.print(` hits in any
            # `samples/<lang>` tree).
            'debug.print',
        ]),
    ],
    # BACK-718/BACK-720 (sideeffects-recall-oracle, fifteenth language, after
    # C/Lua/Zig closed BACK-718's first three slices): GitBucket
    # (samples/scala, a real production Scala/Scalatra Git-hosting web app --
    # see scala/SCALA.md for the full corpus/methodology writeup). Two
    # candidate bare verbs considered and DECLINED here, kept only as a
    # documented finding (see SCALA.md): GitBucket's own Slick blocking-API
    # persistence layer (`Priorities.filter(...).firstOption`,
    # `query.insert(...)`, `query.update(...)`, `query.delete()`) is
    # syntactically INDISTINGUISHABLE from Scala's own built-in
    # collection/Option methods (`List.filter`, `Option.filter`) -- the
    # exact same already-declined bare-verb collision class as Lua's
    # insert/select/update/delete (BACK-636/BACK-633), just with NO
    # distinguishing receiver-name/dotted-prefix at all (unlike Python's
    # `session.query`, PHP's `$wpdb->query`, or Lua's `connector:query`).
    # `check_taxonomy_collisions.py` confirmed catastrophic cross-language
    # exposure for a scala-scoped `filter`/`insert`/`update`/`delete` (every
    # other corpus language's own collection/map methods use the identical
    # names) -- declined, `db` recall stays structurally low for this corpus.
    'scala': [
        ('db', [
            # Slick's blocking-API TERMINAL methods -- distinctive camelCase
            # compounds (tokenizer doesn't split camelCase, same shape as
            # C#'s SaveChangesAsync/Zig's openFile), NOT the bare
            # `filter`/`insert`/`update`/`delete`/`list`/`first`/`result`
            # verbs Slick chains them onto (see this table's own header
            # comment for why those are declined). `firstOption` alone is
            # GitBucket's single most common Slick terminal call (31 corpus
            # sites, e.g. `Priorities.filter(...).firstOption`) and, unlike
            # bare `first`, has no non-Slick meaning in any corpus language.
            'firstoption', 'withsession',
            # Slick 2.x-style DB handle acquisition -- dotted, GitBucket's
            # own `Database.forDataSource`/`Database.forURL` bootstrap
            # calls (servlet/InitializeListener.scala). Zero collision risk
            # (fully-qualified, Slick-specific).
            'database.fordatasource', 'database.forurl',
        ]),
        ('file', [
            # `new File(...)`/`new FileOutputStream(...)`/
            # `new FileInputStream(...)`/`new FileWriter(...)` -- java.io
            # interop, GitBucket's dominant non-JGit file-I/O idiom (100+
            # corpus call sites). Only visible at all after this loop's
            # `instance_expression` CALL_NODE_TYPES fix (see treesitter.py) --
            # the "new <Name>" callee-text convention already established for
            # PHP/C#'s `object_creation_expression` (e.g. PHP's 'new pdo').
            'new file', 'new fileoutputstream', 'new fileinputstream',
            'new filewriter',
            # Apache Commons `FileUtils.*` -- a single bare, distinctive
            # compound-noun receiver (dotted-prefix-equivalent via sliding-
            # window subsequence matching: `FileUtils.deleteDirectory`
            # tokenizes to ['fileutils','deletedirectory'], and the single
            # pattern token 'fileutils' matches regardless of trailing verb)
            # -- same "namespaced receiver, no bare verb" safety shape as
            # Zig's `std.net.`/Lua's `ngx.socket.` prefix entries. 18
            # deleteDirectory + 4 moveDirectory + 3 writeByteArrayToFile + 3
            # copyFile + 2 write + 2 readFileToString + 2 forceDelete + 1
            # each of readFileToByteArray/forceMkdirParent/forceMkdir/
            # deleteQuietly/copyDirectory corpus call sites, zero
            # non-file-I/O meaning.
            'fileutils',
            # java.io.File instance methods -- `.mkdirs()`/`.createNewFile()`
            # are compound (not bare 'mkdir'/'create') so carry negligible
            # collision risk versus the bare single-verb forms COMMON
            # already declines; corpus-checked, no non-file-I/O hits in any
            # other language's corpus.
            'mkdirs', 'createnewfile',
        ]),
        ('http', [
            # Apache HttpClient webhook-delivery idiom (WebHookService.scala
            # callWebHook): `new HttpPost(url)`/`new HttpGet(url)` --
            # constructor calls, only visible after the instance_expression
            # fix above. `httpClient.execute(httpPost)` itself was ALREADY
            # classified pre-fix via the pre-existing language-UNSCOPED
            # `_RECEIVER_TAXONOMY` 'httpclient' receiver entry (shared with
            # Python's httpx/aiohttp) -- no new pattern needed for that call.
            'new httppost', 'new httpget',
            # `HttpClientBuilder.create(...)...build()` (HttpClientUtil.scala
            # withHttpClient) -- client CONSTRUCTION/configuration, not the
            # request itself; added anyway since it's a distinctive compound
            # receiver name with zero collision risk and genuinely marks a
            # function that participates in this corpus's one real outbound-
            # HTTP code path.
            'httpclientbuilder',
        ]),
        ('env', [
            # `System.getProperty`/`System.getenv` — Scala interops directly
            # with java.lang.System, and language-scoping means Java's OWN
            # existing `_TAXONOMY_BY_LANG['java']` entry for this exact verb
            # (added BACK-639) does NOT extend to Scala files even though
            # both compile to the same JVM class — classify_call() only
            # merges COMMON + the file's OWN language bucket. Duplicated
            # here rather than shared, mirroring the java entry exactly
            # (`system.getenv` is redundant with COMMON's bare 'getenv' via
            # subsequence match, kept for symmetry/documentation).
            'system.getenv', 'system.getproperty',
        ]),
    ],
    'dart': [
        ('file', [
            # dart:io's File/Directory constructors -- `File(path)`/
            # `Directory(path)` -- AppFlowy's dominant file-I/O idiom (73
            # corpus call sites) -- TRIED AND DECLINED. Only visible as a
            # call at all via the `_extract_dart_selector_calls` mechanism
            # (BACK-431), which renders a bare constructor call's callee as
            # JUST the class name -- there is no way to scope this any
            # narrower than the bare token 'file'/'directory' (no receiver,
            # no dotted prefix). `scripts/check_taxonomy_collisions.py`
            # found this would be catastrophic even language-scoped-only:
            # bare 'file' has 311 hits in dart's OWN corpus alone (mostly
            # local variables/parameters literally named `file`, e.g.
            # `for (final file in files) { ... file.something() ... }`,
            # which would ALL misclassify as file-effects regardless of
            # what `.something()` actually is) plus catastrophic
            # cross-language exposure in _COMPILED_ALL mode (typescript
            # 11,331; java 4,915; ruby 2,560; go 2,967 hits) -- same
            # "generic English noun, no receiver to scope against" shape as
            # C's declined bare connect/accept/socket. `directory` shows
            # the identical pattern (dart=71, java=1,003, typescript=369).
            # Declined, not fixed -- `file` bucket residual miss, same
            # class as C's declined `http` bucket.
            #
            # dart:io File/FileSystemEntity instance methods -- distinctive
            # camelCase compounds (tokenizer doesn't split camelCase, same
            # shape as C#'s SaveChangesAsync/Zig's openFile), not the bare
            # `read`/`write` verbs.
            'readasstring', 'readasbytes', 'writeasstring', 'writeasbytes',
            'readasstringsync', 'readasbytessync', 'writeasstringsync',
            'writeasbytessync',
            # path_provider's directory-lookup idiom -- AppFlowy's own
            # sandbox/app-data-dir resolution (7 corpus call sites), always
            # a prelude to real File/Directory I/O on the returned path.
            'getapplicationdocumentsdirectory', 'gettemporarydirectory',
            'getapplicationsupportdirectory',
        ]),
        ('http', [
            # package:http's top-level request functions -- two-segment,
            # scoped like Zig's `io.connect`/Lua's `ngx.socket.` entries
            # (not a bare verb): AppFlowy's only real HTTP client usage in
            # this module (member_http_service.dart, password_http_service.dart,
            # version_checker.dart, several editor-plugin link/image
            # previewers).
            'http.get', 'http.post', 'http.put', 'http.delete', 'http.patch',
            'http.head', 'http.client',
        ]),
        ('sleep', [
            # `Future.delayed(...)` -- Dart/Flutter's dominant "pause
            # execution" idiom (UI debounce/animation timing, 64 corpus call
            # sites) -- COMMON's bare 'sleep'/'usleep' never matches
            # 'delayed'. Scoped two-segment (not bare 'delayed') since a
            # bare verb this generic ("delayed" as an adjective/property
            # name) would be corpus-collision-prone in other languages;
            # `Future.delayed` as an exact dotted pair is Dart-specific
            # (no other reveal-supported language has a `Future` type with
            # a `delayed` static constructor).
            'future.delayed',
        ]),
    ],
    # BACK-718/BACK-724 (seventeenth side-effect-recall language, GDScript,
    # samples/gdscript_pixelorama -- Pixelorama, a real production Godot 4
    # pixel-art editor). GDScript had zero _TAXONOMY_BY_LANG entries before
    # this loop; every .gd file's classification fell back to
    # _COMPILED_COMMON_ONLY (BACK-722).
    'gdscript': [
        ('file', [
            # Godot 4's FileAccess/DirAccess static-factory + lookup API
            # (replaces Godot 3's `File.new()`/`Directory.new()`) -- dotted,
            # scoped two-segment, same shape as Dart's 'http.get'/Zig's
            # 'io.connect' entries. Dominant corpus idiom: 36 FileAccess.open
            # + 15 file_exists + 25 DirAccess.remove_absolute + 21
            # DirAccess.open call sites (src/Autoload/OpenSave.gd,
            # src/Autoload/Palettes.gd, src/Classes/SoftwareParsers/*).
            'fileaccess.open', 'fileaccess.open_compressed',
            'fileaccess.open_encrypted', 'fileaccess.open_encrypted_with_pass',
            'fileaccess.create_temp', 'fileaccess.get_file_as_string',
            'fileaccess.get_file_as_bytes', 'fileaccess.get_sha256',
            'fileaccess.get_md5', 'fileaccess.file_exists',
            'diraccess.open', 'diraccess.make_dir_absolute',
            'diraccess.make_dir_recursive_absolute', 'diraccess.remove_absolute',
            'diraccess.rename_absolute', 'diraccess.copy_absolute',
            'diraccess.dir_exists_absolute', 'diraccess.get_files_at',
            'diraccess.get_directories_at',
            'resourcesaver.save', 'resourceloader.load',
            # FileAccess/StreamPeer instance methods -- bare verbs, since the
            # receiver is a local variable holding the return of
            # `FileAccess.open(...)` (e.g. `file`, `ase_file`, `palette_file`
            # -- no fixed receiver name to scope against, same "instance
            # method with no dot-prefix to anchor on" shape as Kotlin's
            # SQLDelight executeAsOne/executeAsList). Corpus-checked via
            # scripts/check_taxonomy_collisions.py before landing: every
            # non-zero cross-language hit (cpp: store_line 273, store_buffer
            # 220, store_string 103, get_as_text 87, get_line 501, get_var 25,
            # get_buffer 295, get_csv_line 10, store_csv_line 12,
            # store_pascal_string 6, store_8/16/32/64 40/74/335/41,
            # store_float 15, store_double 6, store_var 4) is
            # samples/cpp == Godot ENGINE source itself (core/io/file_access.h
            # -- the literal C++ implementation these GDScript bindings call
            # into) -- the identical real-world meaning, not a collision.
            # php's get_var (112 hits, $wpdb->get_var()) is real but harmless:
            # 'wpdb'/'$wpdb' is a php db-bucket pattern that matches first
            # (db precedes file in _KIND_ORDER), so wpdb->get_var() resolves
            # 'db' before this file pattern is even checked. c's get_line/
            # get_buffer (2/3 hits, curl's local static helpers) and scala's
            # get_buffer (1 hit, a vendored JS comment) are single-digit,
            # below the collision-check threshold.
            'store_line', 'store_string', 'store_var', 'store_buffer',
            'store_8', 'store_16', 'store_32', 'store_64', 'store_float',
            'store_double', 'store_csv_line', 'store_pascal_string',
            'get_line', 'get_as_text', 'get_buffer', 'get_var', 'get_csv_line',
        ]),
        ('env', [
            # OS's process-environment accessors -- dotted, scoped two-
            # segment. Real corpus users: src/Classes/SteamManager.gd:_init,
            # src/Autoload/Global.gd:get_system_info,
            # src/Main.gd:_handle_cmdline_arguments.
            'os.get_environment', 'os.set_environment', 'os.has_environment',
            'os.get_environment_or_default',
        ]),
        ('log', [
            # Godot's push_error/push_warning (structured warning/error log,
            # surfaces in the editor's Debugger panel) and printerr/
            # print_rich (stderr / BBCode-formatted print) -- bare verbs,
            # since GDScript's print family is always called receiverless
            # (no dot-prefix to scope against, same "no receiver at all"
            # shape as C's declined bare connect/accept -- except here the
            # corpus-check comes back CLEAN). check_taxonomy_collisions.py:
            # the only non-zero cross-language hits for push_error (474)/
            # push_warning (108)/printerr (43) are samples/cpp == Godot's own
            # C++ engine implementation of these exact builtins
            # (core/variant/variant_utility.cpp:VariantUtilityFunctions::
            # push_error/push_warning/printerr) -- the identical function,
            # not a collision; rust's 5 printerr hits are a local CLI tool's
            # own same-named helper (harmless, single-digit). print_rich is
            # zero-collision everywhere checked.
            #
            # Bare 'print' was TRIED AND DECLINED (see module note below) --
            # GDScript's single dominant log-idiom call (59 corpus sites,
            # more than push_error/push_warning/printerr/print_rich
            # combined) but far too collision-prone: 7,976 cpp / 1,829 zig /
            # 1,152 typescript / 352 lua / 282 c hits, the overwhelming
            # majority genuine unrelated `print(...)` calls in those
            # languages' own corpora -- would misclassify them as 'log' in
            # classify_call's unscoped _COMPILED_ALL fallback mode. Same
            # class of finding as the Swift loop's own declined bare
            # `print` (SWIFT.md: "log was almost entirely bare print which
            # reveal deliberately leaves unclassified").
            'push_error', 'push_warning', 'printerr', 'print_rich',
        ]),
        ('sleep', [
            # OS.delay_msec/delay_usec -- Godot's blocking-sleep primitive
            # (dotted, scoped two-segment).
            'os.delay_msec', 'os.delay_usec',
            # `get_tree().create_timer(...).timeout` (paired with `await`) is
            # GDScript's dominant non-blocking "pause execution" idiom (UI/
            # animation timing) -- COMMON's bare 'sleep'/'usleep' never
            # matches 'create_timer'. Bare verb (the receiver is always
            # `get_tree()`'s return value, a SceneTree instance -- no fixed
            # dotted prefix to scope narrower against, same shape as the
            # file bucket's store_*/get_* verbs above). check_taxonomy_
            # collisions.py: cpp 68 hits (Godot's own SceneTree::
            # create_timer implementation, not a collision) and lua 3 hits
            # (Kong's own periodic-ping `create_timer` wrapper --
            # semantically timer/scheduling-adjacent too, not a real
            # miscategorization, and well under the 20-hit review
            # threshold).
            'create_timer',
        ]),
        # http bucket intentionally has NO entries this loop -- see the
        # module-level note below (declined bare 'request').
    ],
    # BACK-2863: Elixir's standard library and its dominant HTTP clients and Ecto repo. Module
    # calls are matched whole (`^file.write!`), so a user's `MyApp.File.write!` is not the
    # stdlib; a repo is any receiver's `Repo` (`MyApp.Repo.insert`). This is Elixir's whole
    # table (_OWN_TAXONOMY_ONLY). `Application.get_env` is app config, not the process
    # environment.
    'elixir': [
        ('db', ['.repo.' + verb for verb in _ECTO_REPO_VERBS]
               + ['^ecto.adapters.sql.query', '^ecto.adapters.sql.query!']),
        ('http', [f'^{client}.{verb}{bang}' for client in ('httpoison', 'req', 'tesla')
                  for verb in ('get', 'post', 'put', 'patch', 'delete', 'head', 'request')
                  for bang in ('', '!')]
                 + ['^finch.request', '^finch.request!', '^finch.stream', '^httpc.request']),
        ('file', ['^file.' + verb for verb in _ELIXIR_FILE_VERBS]),
        ('env', ['^system.get_env', '^system.fetch_env', '^system.fetch_env!',
                 '^system.put_env', '^system.delete_env']),
        ('hard_stop', ['^system.halt', '^exit']),
        ('log', ['^logger.' + level for level in (
            'alert', 'critical', 'debug', 'emergency', 'error', 'info', 'log', 'notice', 'warn', 'warning')]),
        ('sleep', ['^process.sleep', '^timer.sleep']),
    ],
}

# BACK-718/BACK-724 (GDScript): bare 'request' -- the ONLY verb the corpus's
# 5 real HTTPRequest.request(...)/HTTPClient call sites share -- was TRIED
# AND DECLINED for the 'http' bucket. Every real corpus call site uses a
# locally-typed instance variable as the receiver (`http_request.request(...)`,
# `image_request.request(...)`, `thumbnail_request.request(...)`,
# `extension_downloader.request(...)`, `store_info_downloader.request(...)`)
# -- there is no fixed class-name/module prefix (like Dart's `http.get` or
# Zig's `io.connect`) to scope a dotted pattern against, so the only way to
# catch these is the bare, receiver-blind verb 'request'. Corpus-checked via
# scripts/check_taxonomy_collisions.py: catastrophic exposure in unscoped
# mode -- java 785 hits (`RestClient.request`/servlet `HttpServletRequest`-
# shaped receivers), php 422 (`$request->request(...)`-shaped WordPress/
# framework code), lua 308 (OpenResty's own `ngx.location.capture`-adjacent
# request wrappers -- the SAME idiom the Lua loop already declined a bare
# `request` pattern for), typescript 138, zig 134, cpp 56, ruby 44 -- same
# shape and same verdict as the Go loop's declined bare `client.Do` and the
# C loop's declined `http` bucket entirely. Declined, not fixed -- GDScript's
# `http` bucket stays unclassified this loop, an honest, corroborated
# residual miss (5/5 oracle positives, see GDSCRIPT.md).

# Analyzer `language` values that share one _TAXONOMY_BY_LANG bucket.
_LANG_GROUP: Dict[str, str] = {
    'javascript': 'js', 'typescript': 'js', 'tsx': 'js', 'jsx': 'js',
}

# classify_call()'s kind-priority order (first match wins) — preserved from
# the original flat _TAXONOMY so merging common + per-language tables can't
# silently reorder which kind a dual-matching callee resolves to.
_KIND_ORDER = ['hard_stop', 'db', 'http', 'cache', 'session', 'file', 'env', 'log', 'sleep']


def _merge_by_kind(*taxonomies: List[Tuple[str, List[str]]]) -> List[Tuple[str, List[str]]]:
    """Merge (kind, patterns) tables, concatenating patterns per kind and
    ordering kinds by _KIND_ORDER regardless of input order."""
    merged: Dict[str, List[str]] = {}
    for taxonomy in taxonomies:
        for kind, patterns in taxonomy:
            merged.setdefault(kind, []).extend(patterns)
    return [(kind, merged[kind]) for kind in _KIND_ORDER if kind in merged]


_DELIM_RE = re.compile(r'->|::|\.|:|\s+')


def _tokenize(s: str) -> List[str]:
    """Lowercase, strip PHP `$` sigil and trailing `(`, split on delimiters."""
    s = s.lower().strip()
    if s.endswith('('):
        s = s[:-1].rstrip()
    s = s.lstrip('$')
    parts = _DELIM_RE.split(s)
    return [p for p in parts if p]


_EXACT = '^'
# A leading `.` (BACK-1402): the pattern must be the callee's final segments -- the
# method actually called, never a receiver or intermediate name.
_CALLED = '.'


def _compile_pattern(pattern: str) -> List[str]:
    """Segments of *pattern*; a leading `^` (an exact, whole-callee match) is kept
    as a first segment `_segments_contain` recognizes."""
    if pattern.startswith(_EXACT):
        return [_EXACT] + _tokenize(pattern[1:])
    if pattern.startswith(_CALLED):
        return [_CALLED] + _tokenize(pattern[1:])
    return _tokenize(pattern)


def _compile(taxonomy: List[Tuple[str, List[str]]]) -> List[Tuple[str, List[List[str]]]]:
    return [(kind, [_compile_pattern(p) for p in patterns]) for kind, patterns in taxonomy]


# Pre-compiled once at module load: the "no language given" table (identical
# match set to the pre-BACK-431-Issue-D flat _TAXONOMY) and one table per
# known language (common + that language's patterns only).
_COMPILED_ALL: List[Tuple[str, List[List[str]]]] = _compile(
    _merge_by_kind(_TAXONOMY_COMMON, *_TAXONOMY_BY_LANG.values())
)
# Languages matched by their own table alone -- none of _TAXONOMY_COMMON's bare verbs and none of
# the receiver-name heuristics. In Elixir, whose I/O is always module-qualified, those name
# other things (`halt(conn)` ends a Plug pipeline, `Modal.open` opens a dialog,
# `HTTPClient.impl()` returns a module) -- BACK-2863.
_OWN_TAXONOMY_ONLY: frozenset = frozenset({'elixir'})
_COMPILED_BY_LANG: Dict[str, List[Tuple[str, List[List[str]]]]] = {
    lang: _compile(_merge_by_kind([] if lang in _OWN_TAXONOMY_ONLY else _TAXONOMY_COMMON, patterns))
    for lang, patterns in _TAXONOMY_BY_LANG.items()
}
# BACK-722 (Lua sideeffects-recall-oracle pre-flight): classify_call()'s
# `_COMPILED_BY_LANG.get(lang, _COMPILED_ALL)` fallback conflated two
# different situations that should not share a default. When `language` is
# genuinely omitted (None), unscoped-everywhere IS the documented, correct
# behavior. But when a REAL, known language name is passed and that language
# simply has no _TAXONOMY_BY_LANG entry YET (every language below the
# original eleven — at time of writing: lua, scala, dart, gdscript, zig, sql,
# elixir, hcl, graphql, dockerfile, powershell, bash, ...), `.get()` silently
# fell through to the SAME fully-unscoped _COMPILED_ALL table as the
# language=None case — the exact opposite of every entry's whole purpose
# (BACK-431 Issue D: "a Go file can no longer be tagged 'session' by a PHP
# builtin"). Confirmed live and corpus-verified on real Kong Lua source
# (samples/lua/kong) before this fix: `table.insert(t, x)` — ordinary Lua
# stdlib array-append, ubiquitous, ~80 corpus call sites — classified as
# 'db' (matching Python/PHP's scoped bare 'insert' verb through the unscoped
# fallback), and `select('#', ...)` — Lua's builtin vararg-count idiom —
# likewise classified as 'db' (Python/PHP's bare 'select' verb). Every
# not-yet-measured language was silently exposed to every OTHER language's
# collision-prone bare verbs with zero scoping protection. Fixed: an unknown-
# but-named language now falls back to COMMON-only (this language's real,
# intended scope until it gets its own _TAXONOMY_BY_LANG entry), not ALL.
_COMPILED_COMMON_ONLY: List[Tuple[str, List[List[str]]]] = _compile(_TAXONOMY_COMMON)


# BACK-285a: receiver-shape heuristics. After full-pattern matching fails,
# fall back to matching on a non-final segment of the callee. Catches calls
# like `cursor.execute`, `_log.warning`, `redis.get` where the verb varies
# but the receiver name is canonical. Non-final-only — `dict.get` (where
# `dict` is final-prefix and `get` is the trailing verb) does not match,
# and bare `cursor` (single segment) does not match. Project-specific
# receivers (tsx, evlog, services.trade_db, ...) belong in BACK-238's
# `.reveal.yaml` extension, not here.
# BACK-594: `conn`/`connection`/`session` (db) and bare `cache` (cache) were
# REMOVED — this fallback is language-unscoped and these are extremely common
# non-db/non-cache variable/package names, so they produced corpus-confirmed
# cross-language false positives: Go `conn.Close()`/`conn.Subprotocol()` -> db,
# Go `cache.NewListWatchFromClient(...)` -> cache (the k8s package literally
# named `cache`), Python aiohttp `session.get(url)` -> db, websocket
# `connection.send_result(...)` -> db. Real SQLAlchemy db calls that used to
# rely on the `session`/`connection` receiver are now caught precisely by the
# explicit `session.<orm-verb>` patterns in _TAXONOMY_BY_LANG['python'] and by
# the common `->execute`/`->query` verbs (`connection.execute`, `cursor.execute`).
# `cursor` (db) and `redis`/`memcache` (cache) are kept: they are specific
# enough to not collide with ordinary variable names.
_RECEIVER_TAXONOMY: List[Tuple[str, List[str]]] = [
    ('db', ['cursor', 'db', 'engine']),
    ('cache', ['redis', 'memcache']),
    ('log', ['logger', '_log', 'log', '_logger', 'ilogger', 'slf4j']),
    # BACK-640 (sideeffects-recall-oracle/java): 'requests' (Python's requests
    # library alias) removed — as a bare English plural noun it collided with
    # Java's `request.requests.get(i)` field access (a TermVectorsRequest
    # list, not HTTP), same class as BACK-594's conn/session/cache drop.
    # Redundant with explicit python http patterns (requests.get/post/put/
    # delete already in _TAXONOMY_BY_LANG['python']), so no recall loss.
    ('http', ['httpx', 'aiohttp', 'httpclient', '_httpclient']),
    # BACK-401: .NET BCL / JVM stdlib receivers for File/Directory/Path-style
    # I/O and env access — safe as non-final-only receiver matches (see
    # module docstring caution on why these aren't bare _TAXONOMY patterns).
    # 'path' (singular) removed BACK-416: it's an extremely common local-var
    # name and a Path object's methods (`path.resolveIndex()`, `path.getParent()`,
    # C# `Path.Combine`) are string/path manipulation, not I/O — real filesystem
    # work goes through the File/Directory/Files/Paths static classes (kept).
    # 'fs' added BACK-416: Node's filesystem module (`fs.writeFileSync`,
    # `fs.readFileSync`, `fs.promises.writeFile`) and Rust's aliased `fs::read`
    # — both were previously unclassified despite being clear file I/O.
    ('file', ['file', 'directory', 'files', 'paths', 'fs']),
    ('env', ['environment']),
]


# BACK-637: per-kind verb allowlist applied on top of _RECEIVER_TAXONOMY's
# receiver-name match. A receiver name alone is ambiguous when it's also a
# common local-variable name — `files.iterator()`/`.size()`/`.forEach()` is a
# `Stream<Path> files`/`List<Path> files` local var (Collection/Stream ops),
# not the JVM `Files` static class, but `_classify_by_receiver` couldn't tell
# them apart since matching is case-insensitive and receiver-only. Corpus-wide
# (samples/java, 44K files): `Files.<verb>` (the real static-class idiom,
# 3,120 call sites) and lowercase `files.<verb>` (the FP local-var idiom, 212
# call sites) have COMPLETELY disjoint verb sets — Files.* verbs below are
# I/O-shaped, the FP verbs are Collection/Stream-shaped (get/stream/size/
# contains/add/put/isEmpty/filter/addAll/iterator/toArray/map/clear/forEach/
# toList/putAll/merge). 'size' is deliberately EXCLUDED even though
# `Files.size(path)` is real NIO API: it was the #3 FP verb in the corpus
# (21 local-var `.size()` calls) and per the conservative-classification
# philosophy (see BACK-644 property-channel comment), a miss is cheaper than
# a false positive. Only the 'file' kind has a filter — db/cache/log/http/env
# receiver matches are unaffected (no filter entry = no behavior change).
# Verbs also include the Node `fs.*`/`.NET Directory/Path` static-method
# idioms already relied upon by other languages' 'file' receiver matches, so
# this filter can't regress them.
# BACK-1406: a verb allowlist for one receiver name, taking precedence over its
# kind's. `cursor` is DB-API's cursor in Python, but across the pinned corpora
# most `cursor.<verb>()` calls are not database I/O: tree-sitter cursors
# (TS `cursor.gotoFirstChild()`), text/UI cursors (excalidraw
# `this.cursor.reset()`), byte and search cursors (Java `cursor.remaining()`),
# Rust iterators (`cursor.move_on_next()`). Only the DB-API verbs count.
_RECEIVER_NAME_VERB_FILTER: Dict[str, frozenset] = {
    'cursor': frozenset({
        'execute', 'executemany', 'executescript', 'fetchone', 'fetchall',
        'fetchmany', 'fetchval', 'callproc', 'nextset', 'mogrify', 'scroll',
        'copy_from', 'copy_to', 'copy_expert',
    }),
}


_RECEIVER_VERB_FILTER: Dict[str, frozenset] = {
    'file': frozenset({
        # JVM NIO `Files`/`Directory` static class (corpus histogram)
        'exists', 'notexists', 'createdirectories', 'createdirectory',
        'writestring', 'copy', 'write', 'deleteifexists', 'delete',
        'createfile', 'newinputstream', 'newoutputstream', 'readalllines',
        'isdirectory', 'move', 'newdirectorystream', 'list', 'readallbytes',
        'readstring', 'newbufferedwriter', 'newbufferedreader',
        'isregularfile', 'isreadable', 'iswritable', 'isexecutable',
        'issamefile', 'issymboliclink', 'createsymboliclink', 'createlink',
        'readsymboliclink', 'walkfiletree', 'walk', 'lines', 'find',
        'mismatch', 'readattributes', 'setattribute', 'getattribute',
        'newbytechannel', 'getlastmodifiedtime', 'setlastmodifiedtime',
        'probecontenttype',
        # Node `fs`/.NET `Directory`/`Path` static-method idioms
        'writefilesync', 'readfilesync', 'existssync', 'mkdirsync',
        'unlinksync', 'renamesync', 'rmsync', 'appendfilesync',
        'copyfilesync', 'readdirsync', 'writefile', 'readfile', 'mkdir',
        'unlink', 'rename', 'rm', 'appendfile', 'copyfile', 'readdir',
        'getfiles', 'enumeratefiles', 'metadata', 'read', 'openread',
        'openwrite', 'create', 'appendalltext', 'appendalllines',
        'appendtext',
        # BACK-1468: the list above missed the rest of Node `fs` (+`fs.promises`)
        # and VS Code `workspace.fs`, so TS sideeffects 'file' recall fell 29 ->
        # 24/31 when this filter landed. Taken from the JS/TS corpora's verb
        # histogram on fs-like receivers (stat 142, statsync 41, mkdtemp 28,
        # access 27, readdirectory 21, create*stream 41, realpath 21, ...);
        # every one has ZERO `file|files|directory|paths|fs.<verb>(` sites in
        # samples/java (44K files), so none reopens BACK-637's local-var FP.
        # The collection verbs that dominate `files.*` there (push/map/includes/
        # get/filter) stay out, and so does fs.watch (observes, doesn't do I/O).
        'stat', 'statsync', 'lstat', 'lstatsync', 'fstat', 'fstatsync',
        'access', 'accesssync', 'realpath', 'realpathsync',
        'readdirectory', 'opendir', 'opendirsync',
        'rmdir', 'rmdirsync', 'mkdtemp', 'mkdtempsync', 'cp', 'cpsync',
        'createreadstream', 'createwritestream', 'open', 'opensync',
        'chmod', 'chmodsync', 'chown', 'chownsync', 'truncate',
        'truncatesync', 'symlink', 'symlinksync', 'readlink',
        'readlinksync', 'utimes', 'utimessync',
    }),
}


def _segments_contain(callee_segs: List[str], pattern_segs: List[str]) -> bool:
    """True if pattern_segs appears as a consecutive sub-sequence of callee_segs,
    or, for an exact (`^`) pattern, is the whole callee, or, for a called (`.`)
    pattern, ends it."""
    if pattern_segs and pattern_segs[0] == _EXACT:
        return callee_segs == pattern_segs[1:]
    if pattern_segs and pattern_segs[0] == _CALLED:
        tail = pattern_segs[1:]
        return bool(tail) and callee_segs[-len(tail):] == tail
    n = len(pattern_segs)
    if n == 0 or n > len(callee_segs):
        return False
    for i in range(len(callee_segs) - n + 1):
        if callee_segs[i:i + n] == pattern_segs:
            return True
    return False


def _classify_by_receiver(callee_segs: List[str]) -> Optional[str]:
    """Classify by matching a non-final segment against receiver names.

    BACK-637: if the matched kind has a verb allowlist in
    _RECEIVER_VERB_FILTER, the final segment (the verb) must also be in it —
    a receiver-name match alone isn't enough for kinds where the receiver
    name collides with common local-variable names (e.g. `files`).
    """
    if len(callee_segs) < 2:
        return None
    non_final = callee_segs[:-1]
    verb = callee_segs[-1]
    for kind, receivers in _RECEIVER_TAXONOMY:
        for receiver in receivers:
            if receiver in non_final:
                allowed_verbs = _RECEIVER_NAME_VERB_FILTER.get(receiver, _RECEIVER_VERB_FILTER.get(kind))
                if allowed_verbs is not None and verb not in allowed_verbs:
                    continue
                return kind
    return None


# BACK-547 (sideeffects-recall-oracle/kotlin, tenth language): Java/Kotlin's
# `xxxDao`/`XxxDao` naming convention (Data Access Object — Android's Room,
# Spring's DAO layer, Tivi's SQLDelight-backed daos) is the dominant db-access
# receiver, but the generated/hand-written method names carry no consistent
# verb (`showDao.getShowWithIdOrThrow(...)`, `seasonsDao.seasonWithId(...)`,
# `episodeWatchEntryDao.entriesForShowIdWithSendPendingActions(...)`) — an
# open-ended vocabulary no fixed pattern list can enumerate. Corpus (Tivi
# data/, 252 files): 27 files, 100+ call sites, all unclassified before this
# fix. Suffix match (not exact-segment, unlike `_RECEIVER_TAXONOMY`) because
# the receiver is a whole identifier like `showdao`/`seasonsdao`, never the
# bare word `dao` alone. Checked for collisions across every language's
# sample corpus (samples/): zero non-db `*dao` identifiers used as a call
# receiver.
_RECEIVER_SUFFIX_TAXONOMY: List[Tuple[str, List[str]]] = [
    ('db', ['dao']),
]


def _classify_by_receiver_suffix(callee_segs: List[str]) -> Optional[str]:
    """Classify by a non-final segment ENDING WITH a known receiver suffix."""
    if len(callee_segs) < 2:
        return None
    non_final = callee_segs[:-1]
    for kind, suffixes in _RECEIVER_SUFFIX_TAXONOMY:
        for suffix in suffixes:
            if any(seg.endswith(suffix) for seg in non_final):
                return kind
    return None


# BACK-1481: Go methods on a logger that hand back a logger, a level gate or its context and write nothing
# (klog/logr, logrus, zap). The write is the chained call: `logger.V(2).Info(...)`, `log.WithFields(f).Warn(...)`.
_GO_LOG_BUILDERS: frozenset = frozenset({
    'v', 'withvalues', 'withname', 'withcalldepth', 'withsink', 'getsink', 'enabled', 'fromcontext',
    'fromcontextordiscard', 'newcontext', 'background', 'todo', 'loggerwithname',
    'loggerwithvalues', 'withfield', 'withfields', 'witherror', 'withcontext', 'withtime', 'with', 'named', 'sugar',
    'desugar', 'withoptions',
})


def _classify_chained(callee: str, chain_root: Optional[str], language: Optional[str]) -> Optional[str]:
    """The kind of a Go chain's last call (`.Info`) read on its first call's receiver (`logger.V` -> `logger.Info`)."""
    receiver, dot, builder = (chain_root or '').rpartition('.')
    if language != 'go' or not dot or builder.lower() not in _GO_LOG_BUILDERS:
        return None
    return 'log' if classify_call(f'{receiver}{callee}', language) == 'log' else None


def classify_call(callee: str, language: Optional[str] = None) -> Optional[str]:
    """Return the taxonomy kind for a callee string, or None if unclassified (a Go logger builder included).

    *language* scopes matching to common + that language's patterns (e.g. a
    PHP-only builtin like `session_start` won't fire for a Go file). Omit it
    to match against common + every known language's patterns (unscoped).
    """
    callee_segs = _tokenize(callee) if callee else []
    if not callee_segs:
        return None
    lang = _LANG_GROUP.get(language, language) if language else None
    kind = _taxonomy_kind(callee_segs, lang)
    return None if kind == 'log' and lang == 'go' and callee_segs[-1] in _GO_LOG_BUILDERS else kind


def _taxonomy_kind(callee_segs: List[str], lang: Optional[str]) -> Optional[str]:
    # BACK-722: a known-but-unmapped language (e.g. lua, scala, dart, zig —
    # any language with no _TAXONOMY_BY_LANG entry yet) scopes to COMMON
    # only, never the fully-unscoped ALL table (see _COMPILED_COMMON_ONLY's
    # comment). Only a genuinely omitted language (None) is unscoped.
    if lang:
        taxonomy = _COMPILED_BY_LANG.get(lang, _COMPILED_COMMON_ONLY)
    else:
        taxonomy = _COMPILED_ALL
    for kind, pattern_list in taxonomy:
        for pattern_segs in pattern_list:
            if _segments_contain(callee_segs, pattern_segs):
                return kind
    if lang in _OWN_TAXONOMY_ONLY:
        return None
    return _classify_by_receiver(callee_segs) or _classify_by_receiver_suffix(callee_segs)


# ---------------------------------------------------------------------------
# Property-access channel (BACK-644)
# ---------------------------------------------------------------------------
# classify_call() can only ever see callee text, because its sole input is
# range_calls() (nav_calls.py), which walks call nodes exclusively. An env read
# that is a bare property/subscript access — Node's `process.env.FOO`, Ruby's
# `ENV['FOO']`, Python's `os.environ['FOO']` — contains no call node anywhere,
# so it never becomes a callee string and no taxonomy entry can match it: an
# ('env', ['process.env']) entry was verified permanently dead (0/26 corpus
# hits) before being reverted. This second channel walks member-access and
# subscript nodes instead.
#
# It is deliberately far narrower than the call taxonomy. A call *name* is
# strong evidence of an effect; a property read is not (`config.env`, `a.b.c`
# are ordinary reads), so this matches an explicit allowlist of env bases only
# and never classifies by shape — per the conservative-classification law, a
# wrong classification is worse than an unclassified read.
#
# Corpus scale, all invisible before this: 760 `process.env` reads in VS Code,
# 534 `ENV[` reads in Discourse, 8 `os.environ[` reads in Home Assistant.
_PROPERTY_SUBSCRIPT_NODES: frozenset = frozenset({
    'subscript',             # Python: os.environ['FOO']
    'subscript_expression',  # JS/TS:  process.env['FOO']
    'element_reference',     # Ruby:   ENV['FOO']
})

_PROPERTY_NODES: frozenset = _MEMBER_ACCESS_NODES | _PROPERTY_SUBSCRIPT_NODES

# Env bases, matched CASE-SENSITIVELY against the base's exact source text —
# NOT tokenized through _tokenize() like the call taxonomy.
#
# Case is load-bearing: Ruby's `ENV['X']` is the process environment, but
# `env['X']` is Rack's request hash — an unrelated thing, and Discourse has 199
# of them against 534 real `ENV[` reads. _tokenize() lowercases, so the call
# taxonomy structurally cannot tell those apart; that is also why Ruby's
# `ENV.fetch(...)` call form is left unclassified rather than given an
# ('env', ['env.fetch']) entry that would equally match Rack's `env.fetch(...)`
# (8 occurrences in Discourse — a miss, but a miss is cheaper than 199 FPs).
#
# PHP ($_ENV) is deliberately absent: WordPress has 1 occurrence across 5,291
# files, so there is no corpus evidence to justify a pattern. PHP's real idiom
# is `getenv()`, already classified by the call channel.
_ENV_BASES_BY_LANG: Dict[str, Tuple[str, ...]] = {
    'js': ('process.env',),
    'python': ('os.environ',),
    'ruby': ('ENV',),
    # BACK-727 (sideeffects-recall-oracle/kotlin, six-category widening):
    # Android/KMP's generated `BuildConfig.X` (build-time constants, incl.
    # this corpus's API keys — `BuildConfig.TMDB_API_KEY`/
    # `BuildConfig.TRAKT_CLIENT_ID`) is a bare property read with no call
    # node anywhere, the exact same invisible-to-classify_call shape as
    # JS's `process.env.X` (BACK-644) -- 2 real corpus misses
    # (TmdbComponent.provideTmdbApiKey, TraktComponent.provideTraktOAuthInfo)
    # were both otherwise-uncatchable expression-bodied property reads.
    # Cross-corpus check before adding: the same `BuildConfig.` idiom also
    # appears in OTHER languages' sample trees' own embedded .kt files
    # (samples/cpp's Godot Android platform layer, Godot.kt/
    # BenchmarkUtils.kt) -- not a collision, the SAME real idiom, since
    # this channel is gated on the FILE's detected language, not the
    # corpus directory name. samples/dart_drift's unrelated
    # `BuildConfig.fromPackageDir(...)`/`.parse(...)` (a `build_config`
    # pub package, nothing env-related) is the one real false-positive
    # risk, but only in the fully-unscoped `language=None` fallback (every
    # real per-file analysis passes language='kotlin' explicitly) --
    # same residual-risk shape every other entry in this table already
    # accepts.
    'kotlin': ('BuildConfig',),
    # BACK-728's `Bundle.main.infoDictionary?[...]` read reached the call channel only
    # because a Swift subscript parses as `call_expression`. Subscripts are not calls
    # (BACK-2074), so the read comes through this channel, like Python's
    # `os.environ['X']`.
    'swift': ('Bundle.main.infoDictionary',),
}


def effect_kinds(language: Optional[str] = None) -> Tuple[str, ...]:
    """The kinds ``classify_call`` can assign in *language*, sorted: what "no effects" was checked against (BACK-2969).
    A call none of them matches (a process start, a project's own wrapper) is not classified, so an answer with no
    effect names these kinds and never reads as "no side effects"."""
    lang = _LANG_GROUP.get(language, language) if language else None
    taxonomy = (_COMPILED_BY_LANG.get(lang, _COMPILED_COMMON_ONLY) if lang else _COMPILED_ALL)
    kinds = {kind for kind, _ in taxonomy}
    if lang not in _OWN_TAXONOMY_ONLY:
        kinds |= {kind for kind, _ in _RECEIVER_TAXONOMY} | {kind for kind, _ in _RECEIVER_SUFFIX_TAXONOMY}
    return tuple(sorted(kinds))


def unclassified_calls(effects: Sequence[Dict[str, Any]]) -> int:
    """The call sites no kind matched: calls the view did not judge, which an empty answer counts (BACK-2969)."""
    return sum(1 for e in effects if e.get('kind') is None and e.get('via', 'call') == 'call')


def no_effects_text(language: Optional[str], where: str, unclassified: Optional[int] = None) -> str:
    """The one wording of an answer with no classified effect: the kinds checked, *where*, and the calls left
    unclassified when counted (BACK-2969). Begins lowercase: 'none of the classified kinds (...) in L3-L4'."""
    text = f"none of the classified kinds ({', '.join(effect_kinds(language))}) {where}"
    if unclassified:
        text += f"; {unclassified} other call{'' if unclassified == 1 else 's'} not classified"
    return text


def _env_property_bases(language: Optional[str]) -> Tuple[str, ...]:
    """Env bases for *language*, or every known base when unscoped.

    Mirrors classify_call()'s unscoped fallback (_COMPILED_ALL): omitting the
    language checks every language's bases.
    """
    if language:
        lang = _LANG_GROUP.get(language, language)
        return _ENV_BASES_BY_LANG.get(lang, ())
    return tuple(base for bases in _ENV_BASES_BY_LANG.values() for base in bases)


def _node_channel(node: Any, call_kinds: AbstractSet[str]) -> Optional[str]:
    """'call' for a call node, 'property' for a member access or subscript, else None.

    Swift's subscript `x?["k"]` is a `call_expression` that calls nothing (BACK-2074): it is
    a subscript here, its base being child(0) as for the other subscript kinds.
    """
    kind = node.type
    if kind == 'call_expression' and _is_swift_subscript(node):
        return 'property'
    if kind in call_kinds:
        return 'call'
    return 'property' if kind in _PROPERTY_NODES else None


def _collect_property_effects(
    func_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    language: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return env property/subscript accesses in a line range (BACK-644).

    Reads dominate, but an env assignment *target* (`os.environ['X'] = '1'`) is
    an env effect too and is reported here — note --statewrites merges only the
    call channel, since its own assignment walk already owns that write.
    """
    bases = _env_property_bases(language)
    if not bases:
        return []
    from ...treesitter import CALL_NODE_TYPES  # noqa: PLC0415

    results: List[Dict[str, Any]] = []
    callee_spans = set()
    stack = [func_node]
    while stack:
        node = stack.pop()
        line = node.start_point.row + 1
        if node.end_point.row + 1 < from_line or line > to_line:
            continue
        channel = _node_channel(node, CALL_NODE_TYPES)
        if channel == 'call':
            # A call's own callee belongs to the call channel: `os.environ.get`
            # is an `attribute` whose base text is exactly `os.environ`, so
            # without this it would be reported a second time here, on the very
            # line classify_call() already tagged 'env'. Only the callee node
            # itself is suppressed, never its subtree — in
            # `process.env.FOO.trim()` the receiver `process.env.FOO` is a real
            # env read that must still be found.
            #
            # 'function' is the callee field wherever the callee is a single
            # node (Python `call`, JS `call_expression`). Ruby's `call` instead
            # exposes 'receiver'/'method' separately, with no node spanning
            # `receiver.method` at all (see _extract_callee) — there child(0) is
            # the RECEIVER, so the generic fallback would suppress the very
            # reads we want: `ENV["X"]` in `ENV["X"].blank?`. That cost 80 real
            # Discourse reads (85.5% -> 99.6% recall) in BACK-644 corpus
            # validation. A receiver-less Ruby call (`puts(x)`) has no receiver
            # field and correctly falls through to child(0).
            callee = node.child_by_field_name('function')
            if callee is None and node.child_by_field_name('receiver') is None:
                callee = node.child(0)
            if callee is not None:
                callee_spans.add((callee.start_byte, callee.end_byte))
        elif channel == 'property' and (node.start_byte, node.end_byte) not in callee_spans:
            # child(0) is the base in every shape this matches: the receiver of
            # a member access (`process.env` in `process.env.FOO`) and the
            # subject of a subscript (`os.environ` in `os.environ['FOO']`).
            # Requiring the base to be the *whole* match keeps a bare
            # `process.env` (no key read) unclassified — passing env around is
            # not itself an env read.
            base = node.child(0)
            if base is not None and from_line <= line <= to_line and get_text(base) in bases:
                results.append({
                    'line': line, 'callee': get_text(node), 'first_arg': None,
                    'has_more_args': False, 'kind': 'env', 'via': 'property',
                })
        stack.extend(reversed(_children(node)))
    return results


# Languages whose grammar gives non-calls a call node.
_CALLS_NOTHING: Dict[Optional[str], Callable[[Any, Callable], bool]] = {'elixir': _elixir_calls_nothing}


def collect_effects(
    func_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    language: Optional[str] = None,
    implicit_nodes: Sequence[Any] = (),
) -> List[Dict[str, Any]]:
    """Return classified side-effect sites in a line range, in line order.

    Three independent channels feed this:
        call      -- range_calls() call sites, classified by classify_call()
        property  -- bare env property/subscript reads, which contain no call
                     node and so can never be classified from callee text (BACK-644)
        statement -- PHP process exits with no call node: `exit;` / `exit(1)`
                     (an exit_statement) and a bare `die;` (BACK-1406)

    Each item is a dict:
        line      -- 1-indexed line of the site
        callee    -- callee name, or full expression text for a property read
        first_arg -- first argument text (always None for a property read)
        kind      -- taxonomy label, or None if unclassified
        via       -- 'call' or 'property'
        chain_root -- only on a chained log write: the chain's first callee (`logger.V` for `.Info`)
    """
    results = []
    for call in range_calls(func_node, from_line, to_line, get_text,
                            implicit_nodes=implicit_nodes, calls_nothing=_CALLS_NOTHING.get(language),
                            chain_roots=language == 'go'):
        kind = classify_call(call.get('callee') or '', language)
        chain_root = call.pop('chain_root', None)
        if kind is None and (kind := _classify_chained(call['callee'], chain_root, language)):
            call['chain_root'] = chain_root
        results.append({**call, 'kind': kind, 'via': 'call'})
    results.extend(
        _collect_property_effects(func_node, from_line, to_line, get_text, language)
    )
    results.extend(_collect_statement_exits(func_node, from_line, to_line, get_text))
    results.sort(key=lambda r: r['line'])
    return results


def _collect_statement_exits(func_node: Any, from_line: int, to_line: int,
                             get_text: Callable) -> List[Dict[str, Any]]:
    """PHP hard_stop sites that are not calls (BACK-1406): `exit;` / `exit(1)`
    parse to an exit_statement, and `die;` to a bare name."""
    from .nav_exits import bare_exit_name  # noqa: PLC0415 -- nav_exits imports nav_calls
    results = []
    stack = list(_children(func_node))
    while stack:
        node = stack.pop()
        line = node.start_point.row + 1
        if node.end_point.row + 1 < from_line or line > to_line:
            continue
        kind = node.type
        # Ruby's bare `exit` is already a call site (range_calls); only PHP's
        # statement forms have no call node.
        if kind == 'exit_statement' or (
                kind == 'name' and bare_exit_name(node, get_text) in _HARD_STOP_NAMES):
            if from_line <= line <= to_line:
                results.append({
                    'line': line, 'callee': split_lines(get_text(node))[0].strip().rstrip(';'),
                    'first_arg': None, 'has_more_args': False, 'kind': 'hard_stop',
                    'via': 'statement',
                })
            continue
        stack.extend(_children(node))
    return results


def format_effect_target(effect: Dict[str, Any]) -> str:
    """Render an effect's target the way it appears in source.

    A call renders with its first argument (`os.getenv(HOME)`); a property read
    (BACK-644) is not a call and must not get the `()` suffix that would imply
    one — it renders bare (`process.env.FOO`).
    """
    target = effect['callee'] or '(unknown)'
    if effect.get('chain_root'):
        target = f"{effect['chain_root']}(...){target}"
    if effect.get('via') in ('property', 'statement', 'assignment'):  # as written: no call parens
        return target
    first_arg = effect.get('first_arg')
    if not first_arg:
        return f'{target}()'
    return f'{target}({first_arg}{"..." if effect.get("has_more_args") else ""})'


def _resolve_definition_node(file_path: str, name: str, analyzer_cache: Dict[str, Any]):
    """Best-effort: find *name*'s function node in *file_path*, caching the analyzer.

    Returns (node, start_line, end_line, get_text, language) or None if the
    file isn't tree-sitter analysable or the name can't be located — callers
    should skip that hop rather than treat it as fatal (this walk is a
    best-effort blast-radius read, not a correctness-critical resolution).
    """
    from ...file_handler import _find_element_node  # noqa: I006 — deferred, avoids cli/adapters cycle
    from ...registry import get_analyzer  # noqa: I006
    from ...treesitter import TreeSitterAnalyzer  # noqa: I006

    analyzer = analyzer_cache.get(file_path)
    if analyzer is None:
        analyzer_class = get_analyzer(file_path, allow_fallback=True)
        if analyzer_class is None:
            analyzer_cache[file_path] = False
        else:
            analyzer = analyzer_class(file_path)
            analyzer_cache[file_path] = analyzer
    if not analyzer or not isinstance(analyzer, TreeSitterAnalyzer) or not analyzer.tree:
        return None

    node = _find_element_node(analyzer, name)
    if node is None:
        return None
    start = node.start_point.row + 1
    end_node = getattr(analyzer, '_function_end_node', lambda n: n)(node)
    end = end_node.end_point.row + 1
    return end_node, start, end, analyzer._get_node_text, getattr(analyzer, 'language', None)


class AmbiguousHop(NamedTuple):
    """A call site in a walked definition that stays ambiguous after the resolver's
    same-file and import rules: the caller's chain label, the call text, and the
    ``(file, line)`` of every candidate definition."""
    caller: str
    call: str
    candidates: List[Tuple[str, int]]


class EffectList(List[Dict[str, Any]]):
    """The effects ``collect_effects_transitive`` found, plus ``skipped``: ``(file, cause)``
    for every file whose structure analysis raised. Directory enumeration failures
    are retained separately in ``traversal_failures``; their missing file population
    is unknown. Either loss may hide effects behind an omitted definition."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.skipped: List[Tuple[str, str]] = []
        self.traversal_failures: List[PathFailure] = []
        self.ambiguous: List[AmbiguousHop] = []


def ambiguous_hops_note(hops: Sequence[AmbiguousHop]) -> Optional[str]:
    """The disclosure line for calls a --transitive walk did not follow because the name
    stays ambiguous (the same decline calls:// makes); None if there are none."""
    if not hops:
        return None
    # Group by the called name: on a real tree most hops are `.get`/`.update` on local dicts,
    # and one entry per receiver repeats the same candidate list (17 entries, 2.7 KB on
    # reveal's own _nav_boundary).
    groups: 'OrderedDict[str, List[AmbiguousHop]]' = OrderedDict()
    for hop in hops:
        groups.setdefault(hop.call.rsplit('.', 1)[-1], []).append(hop)
    shown = '; '.join(_ambiguous_group_phrase(name, members) for name, members in groups.items())
    return (f'{len(hops)} call(s) not followed, the name is ambiguous (several project definitions, '
            f'none named by this file or its imports): {shown}; effects behind them are not listed')


def _ambiguous_group_phrase(name: str, members: Sequence[AmbiguousHop]) -> str:
    first = members[0]
    if len(members) == 1:
        return f'{first.call} in {first.caller} ({_candidates_phrase(first.candidates)})'
    return (f'{name} x{len(members)} ({_candidates_phrase(first.candidates)}; '
            f'e.g. {first.call} in {first.caller})')


def _candidates_phrase(candidates: Sequence[Tuple[str, int]], shown: int = 3) -> str:
    listed = ', '.join(f'{file}:{line}' for file, line in candidates[:shown])
    more = len(candidates) - shown
    return f'{len(candidates)} candidates: {listed}' + (f' +{more} more' if more > 0 else '')


def skipped_files_note(skipped: Sequence[Tuple[str, str]]) -> Optional[str]:
    """The disclosure line for files a --transitive walk could not analyze; None if none."""
    from .analysis import analysis_skipped_warning  # noqa: I006
    warning = analysis_skipped_warning(
        list(skipped), consequence="analysis is incomplete; some calls may not have been followed and some effects may be missing")
    return warning['message'] if warning else None


def _traversal_note(failures: Sequence[PathFailure]) -> Optional[str]:
    """Share the existing directory-loss disclosure across transitive nav consumers."""
    from ...utils.path_utils import traversal_failed_warning  # noqa: I006
    warning = traversal_failed_warning(failures)
    return warning['message'] if warning else None


def collect_effects_transitive(
    path: str,
    root_name: str,
    root_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    language: Optional[str] = None,
    depth: int = 2,
) -> EffectList:
    """Follow calls into project-local helpers, classifying effects across hops.

    Hop 0 is the entry function's own body (identical to collect_effects). Each
    subsequent hop is a definition the shared callee walk (``calls.index.walk_callees``,
    rooted at ``FILE:NAME``) reached at that level: call sites resolve through
    ``CallResolver`` (same file, imports, language family), definitions are placed by
    (file, line, name) and expanded once at their shallowest level, and that
    definition's own body is classified too. An external or cross-language call ends
    that branch: it is already covered by collect_effects's direct name-pattern match at
    the hop that made it (BACK-545 design doc). A call the resolver cannot pin to one
    definition is not followed, as in calls://; it is listed in ``EffectList.ambiguous``
    and disclosed, never guessed (BACK-2098).

    Each returned effect carries 'hop' (0-indexed) and 'chain' (the call path
    that reached it, e.g. ['handle_request', '_save', 'db_execute']).
    """
    from ..calls.index import walk_callees  # noqa: I006

    hop0 = collect_effects(root_node, from_line, to_line, get_text, language)
    for e in hop0:
        e['hop'] = 0
        e['chain'] = [root_name]
    results = EffectList(hop0)

    walk = walk_callees(path, f'{path}:{root_name}', depth=depth)
    results.skipped = list(walk.skipped)
    results.traversal_failures = list(walk.traversal_failures)

    analyzer_cache: Dict[str, Any] = {}
    seen_ambiguous: Set[Tuple[str, str]] = set()
    frontier = [(node, [root_name]) for node in walk.roots]
    while frontier:
        next_frontier: List[Tuple[Any, List[str]]] = []
        for node, chain in frontier:
            for edge, child in node.edges:
                if edge.get('ambiguous') and (node.name, edge['call_expr']) not in seen_ambiguous:
                    seen_ambiguous.add((node.name, edge['call_expr']))
                    results.ambiguous.append(AmbiguousHop(
                        chain[-1], edge['call_expr'], [(c['file'], c['line']) for c in edge['candidates']]))
                if child is None:
                    continue
                resolved = _resolve_definition_node(child.file, child.record['name'], analyzer_cache)
                if resolved is None:
                    continue
                def_node, start, end, callee_get_text, callee_language = resolved
                # A scope that only renders the component runs it without calling it
                # (BACK-1834): the hop stays, labelled `<Name/>` in the chain.
                renders = edge['call_expr'] in node.record['reference_only_calls']
                new_chain = chain + [f"<{edge['call_expr']}/>" if renders else edge['callee']]
                callee_file = as_spelled(child.file, path)
                for e in collect_effects(def_node, start, end, callee_get_text, callee_language):
                    e['hop'] = child.level
                    e['chain'] = new_chain
                    e['file'] = callee_file
                    results.append(e)
                next_frontier.append((child, new_chain))
        frontier = next_frontier

    return results


def render_effects(
    effects: List[Dict[str, Any]],
    from_line: int,
    to_line: int,
    include_unclassified: bool = False,
    language: Optional[str] = None,
) -> str:
    """Render collect_effects output as text (flat, in line order)."""
    visible = [e for e in effects if e['kind'] is not None or include_unclassified]
    if not visible:
        return 'Side effects: ' + no_effects_text(language, f'in lines {from_line}–{to_line}', unclassified_calls(effects))

    kind_width = max(len(e['kind'] or '?') for e in visible)
    lines = []
    for e in visible:
        kind = e['kind'] or '?'
        lines.append(f'L{e["line"]:<6}  {kind:<{kind_width}}  {format_effect_target(e)}')
    return '\n'.join(lines)


def render_effects_transitive(
    effects: List[Dict[str, Any]],
    root_name: str,
    depth: int,
    include_unclassified: bool = False,
    language: Optional[str] = None,
) -> str:
    """Render collect_effects_transitive output, grouped by hop/call chain."""
    note = _traversal_note(getattr(effects, 'traversal_failures', ()))
    ambiguous = ambiguous_hops_note(getattr(effects, 'ambiguous', ()))
    visible = [e for e in effects if e['kind'] is not None or include_unclassified]
    if visible:
        body = _render_transitive_groups(visible, root_name)
    elif note or ambiguous:
        body = ('Side effects: ' + no_effects_text(
            language, f'observed in the analyzed portion of {root_name} or its callees (--transitive, depth={depth})')
            + '; analysis is incomplete')
    else:
        body = 'Side effects: ' + no_effects_text(
            language, f'in {root_name} or its callees (--transitive, depth={depth})')
    return (body + (f'\n\nWarning: {note}' if note else '')
            + (f'\n\nWarning: {ambiguous}' if ambiguous else ''))


def _render_transitive_groups(visible: List[Dict[str, Any]], root_name: str) -> str:
    """Render the observed effect groups without changing their display order."""
    kind_width = max(len(e['kind'] or '?') for e in visible)
    groups: Dict[Tuple[str, ...], List[Dict[str, Any]]] = OrderedDict()
    for e in visible:
        key = tuple(e.get('chain') or [root_name])
        groups.setdefault(key, []).append(e)

    blocks = []
    for chain, group_effects in groups.items():
        hop = group_effects[0].get('hop', 0)
        if hop == 0:
            header = f'[hop 0] {root_name} (own body)'
        else:
            header = f"[hop {hop}] via {' → '.join(chain)}"
            if chain[-1].startswith('<') and chain[-1].endswith('/>'):
                header += ' (JSX render)'
        lines = [header]
        for e in group_effects:
            kind = e['kind'] or '?'
            location = f' [{to_posix(e["file"])}:{e["line"]}]' if e.get("hop", 0) > 0 else ''
            lines.append(f'  L{e["line"]:<6}  {kind:<{kind_width}}  {format_effect_target(e)}{location}')
        blocks.append('\n'.join(lines))
    return '\n'.join(blocks)
