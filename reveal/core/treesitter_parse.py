"""The one place reveal gets a tree-sitter parser or tree (BACK-1045).

Every caller used to import ``tree_sitter_language_pack.get_parser`` and call it
itself: 25 sites, 16 of them in adapters. Only the file analyzer
(``reveal/treesitter.py``) warned when a grammar was missing, so an adapter whose
grammar was missing returned the same empty result as a file with nothing in it.
Here, acquiring a parser either succeeds or raises ``GrammarUnavailable``, and the
warning before a first-use network fetch (BACK-979) is given once per language,
whichever caller hits it first.

The pack's functions are looked up on the module at call time, not imported by name,
so a test that patches ``tree_sitter_language_pack.get_parser`` reaches every caller.
``scripts/check_boundaries.py`` (rule ``tree-sitter-import``) keeps the pack's imports
in ``reveal/core/treesitter*.py``.
"""

import functools
import logging
import threading
import time
from typing import Any, Callable, Dict, Iterable, Optional, Set, Tuple, Type

from .swift_unit_values import normalize_swift_unit_values
from .treesitter_compat import tree_has_recovery_artifacts, ts_parse
from .ts_import_type_args import blank_ts_import_type_suffixes, normalize_ts_import_type_args
from ..utils.parse_audit import Domain, PathArg, capture_enabled, parse_attempt, parse_request

logger = logging.getLogger(__name__)

# Languages already warned about (not downloaded yet), and languages a parser was
# obtained for -- their grammar is in the local cache, so they need no check.
_warned_uncached: Set[str] = set()
_ready: Set[str] = set()

# reveal's language name -> the pack's, where a pack release spells it differently.
# language-pack 1.21 knows C# only as 'csharp' (1.8.1 shipped 'c_sharp' built in, but its
# download manifest also says 'csharp'); asking 1.21 for 'c_sharp' worked only once some
# other call had downloaded 'csharp'. reveal's own name is tried first, so a pack that
# still accepts it keeps working; _pack_name remembers which spelling answered.
_PACK_ALIASES: Dict[str, str] = {'c_sharp': 'csharp'}
_pack_name: Dict[str, str] = {}


class GrammarUnavailable(RuntimeError):
    """No parser for *language*: the pack isn't installed, doesn't know the
    language, or couldn't fetch its grammar. The caller decides what that means for
    its result; it must not read as "nothing found"."""

    def __init__(self, language: str, cause: BaseException):
        super().__init__(f"no tree-sitter grammar for {language!r}: {cause}")
        self.language = language
        self.cause = cause


def _pack(language: str) -> Any:
    try:
        import tree_sitter_language_pack
    except ImportError as e:
        raise GrammarUnavailable(language, e) from e
    return tree_sitter_language_pack


def _pack_get_parser(pack: Any, name: str) -> Any:
    """Acquire a parser from *pack* across 1.x (`pack.get_parser`) and 2.x (`pack.Pack.default().parser`)."""
    fn = getattr(pack, 'get_parser', None)
    if fn is not None:
        return fn(name)
    return pack.Pack.default().parser(name)


def _pack_default(pack: Any) -> Any:
    """Return the pack object exposing `downloaded_languages`/`download`/`download_all`/`cache_dir`."""
    return pack if hasattr(pack, 'downloaded_languages') else pack.Pack.default()


def cache_dir() -> str:
    """Return the local tree-sitter grammar cache directory across 1.x and 2.x."""
    return str(_pack_default(_pack('*')).cache_dir())


def downloaded_languages() -> Set[str]:
    """Grammars in the local cache: a directory read, never a network fetch.
    Empty when the language pack isn't installed."""
    try:
        return set(_pack_default(_pack('*')).downloaded_languages())
    except GrammarUnavailable:
        return set()


def is_downloaded(language: str) -> bool:
    """Whether *language*'s grammar is in the local cache, under reveal's name or the
    pack's (``c_sharp`` is cached as ``csharp``)."""
    return bool({language, _PACK_ALIASES.get(language, language)} & downloaded_languages())


def get_parser(language: str, *, announce_fetch: bool = True) -> Any:
    """A parser for *language*, or ``GrammarUnavailable``.

    ``tree_sitter_language_pack.get_parser`` downloads a grammar on its first use.
    With *announce_fetch*, say so once per language before that fetch, so an offline
    host learns why the parse is slow or fails (BACK-979). An empty *language* (a file
    reveal has no grammar for, such as a batch file in calls' reference scan) fetches
    nothing, so it is not announced; the pack refuses it as before (BACK-1887)."""
    pack = _pack(language)
    alias = _PACK_ALIASES.get(language)
    first_fetch = False
    if announce_fetch and language and language not in _ready and language not in _warned_uncached:
        if not is_downloaded(language):
            _warned_uncached.add(language)
            first_fetch = True
            logger.warning(
                "tree-sitter grammar for %r not yet downloaded — first parse "
                "will attempt to fetch it from the network (see "
                "INSTALL.md#network-requirements for offline setups)",
                language,
            )
    name = _pack_name.get(language, language)
    try:
        parser = _fetching_parser(pack, name, retry=first_fetch)
    except Exception as e:  # noqa: BLE001 - the pack raises its own types (LookupError, download errors)
        if alias is None or name == alias:
            raise GrammarUnavailable(language, e) from e
        try:
            parser = _pack_get_parser(pack, alias)
        except Exception:  # noqa: BLE001 - report the failure under reveal's own name
            raise GrammarUnavailable(language, e) from e
        _pack_name[language] = alias
    _ready.add(language)
    return parser


# Waits before the 2nd and 3rd attempt of a process's first fetch of a grammar (BACK-2235).
_FETCH_RETRY_DELAYS = (1.0, 3.0)


def _fetching_parser(pack: Any, name: str, *, retry: bool) -> Any:
    """``pack.get_parser(name)``, retrying a transient download failure on the first fetch.

    The pack downloads a grammar from GitHub releases on first use, so a 504 there failed
    every parse of that language for the whole run (CI run 40373822227: 5 of 14 jobs red,
    green on re-run). Only the pack's ``DownloadError`` is retried, and only on the call
    that first fetches the language in this process: a host that is offline pays the
    waits once per language, not once per file.
    """
    error_type = getattr(pack, 'DownloadError', None)
    retryable: Tuple[Type[BaseException], ...] = (
        (error_type,) if isinstance(error_type, type) and issubclass(error_type, BaseException) else ())
    for delay in (_FETCH_RETRY_DELAYS if retry and retryable else ()):
        try:
            return _pack_get_parser(pack, name)
        except retryable as e:
            logger.warning("tree-sitter grammar %r download failed (%s); retrying in %.0f s",
                           name, e, delay)
            time.sleep(delay)
    return _pack_get_parser(pack, name)


def get_tree(language: str, source: str, *, filename: Optional[PathArg] = None,
             domain: Domain = 'fullsource') -> Any:
    """Parse *source* as *language*. Raises ``GrammarUnavailable`` when there is no
    parser; a tree with ERROR nodes is still a tree (see ``tree_has_recovery_artifacts``).

    The last few parses are memoized: the per-file rules (B006, M104, ...) each ask for
    the same file's tree in turn, and every one used to parse it again (BACK-1872: 432
    parses for 216 files on a warm ``stats://``). Trees are never edited, so sharing
    one is safe; a failed lookup raises and is not cached. Optional filename/domain
    attribution is observed only during capture and never enters the cache key.
    """
    if not capture_enabled():
        return _parse_recent(language, source)
    with parse_request(f'treesitter:{language}', source, filename, domain):
        return _parse_recent(language, source)


# Same-width rewrites of source a grammar cannot read, applied to what is parsed only: every offset stays valid and
# callers slice text from their own, unrewritten content.
_PREPARE: Dict[str, Callable[[str], str]] = {
    'swift': normalize_swift_unit_values,
    'typescript': normalize_ts_import_type_args,
    'tsx': normalize_ts_import_type_args,
}
# A second rewrite, tried only on source that did not parse, and kept only if it then does.
_RETRY: Dict[str, Callable[[str], str]] = {
    'typescript': blank_ts_import_type_suffixes,
    'tsx': blank_ts_import_type_suffixes,
}


def _parse_build(language: str, source: str) -> Any:
    parser = get_parser(language)
    prepare = _PREPARE.get(language)
    source = prepare(source) if prepare is not None else source
    tree = _parse_once(parser, source)
    retry = _RETRY.get(language)
    if retry is None or not tree_has_recovery_artifacts(tree):
        return tree
    rewritten = retry(source)
    if rewritten == source:
        return tree
    second = _parse_once(parser, rewritten)
    return tree if tree_has_recovery_artifacts(second) else second


def _parse_once(parser: Any, source: str) -> Any:
    if not capture_enabled():
        return ts_parse(parser, source)
    with parse_attempt(source, 'compatibility-wrapper'):
        return ts_parse(parser, source)


class _ThreadLocalMemo:
    """``functools.lru_cache`` per thread, with its ``__wrapped__``, ``cache_clear`` and
    ``cache_info``. Any memo whose values hold tree-sitter trees or nodes uses it.

    With language-pack 1.8.1 a tree-sitter Node is unsendable: walking a tree another OS
    thread built panics (``PanicException``, not an ``Exception``), and reveal-mcp runs each tool
    call on its own worker thread. A process-global memo handed one call's tree to the next and
    hung the client (BACK-2050, and the rules' kind index, BACK-2115). Each thread keeps and drops
    its own trees, as the parse cache in treesitter.py does; reuse within a thread, which per-file
    rules need, is unchanged."""

    def __init__(self, build: Callable[..., Any], maxsize: int) -> None:
        self.__wrapped__ = build
        self._maxsize = maxsize
        self._local = threading.local()

    def _memo(self) -> Any:
        memo = getattr(self._local, 'memo', None)
        if memo is None:
            memo = self._local.memo = functools.lru_cache(maxsize=self._maxsize)(self.__wrapped__)
        return memo

    def __call__(self, *args: Any) -> Any:
        return self._memo()(*args)

    def cache_clear(self) -> None:
        """Forget this thread's entries (other threads' memos belong to them)."""
        self._memo().cache_clear()

    def cache_info(self) -> Any:
        """This thread's hits, misses and size (``functools`` ``CacheInfo``)."""
        return self._memo().cache_info()


_parse_recent = _ThreadLocalMemo(_parse_build, maxsize=4)


def has_grammar(language: str) -> bool:
    """Whether a parser for *language* can be had, without announcing a fetch."""
    try:
        get_parser(language, announce_fetch=False)
    except GrammarUnavailable:
        return False
    return True


def download(languages: Iterable[str]) -> int:
    """Fetch the named grammars into the local cache; returns how many."""
    return int(_pack_default(_pack('*')).download([_PACK_ALIASES.get(name, name) for name in languages]))


def download_all() -> int:
    """Fetch every grammar the pack knows into the local cache; returns how many."""
    return int(_pack_default(_pack('*')).download_all())
