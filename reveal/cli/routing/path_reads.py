"""Which answer reads which option (BACK-3046, BACK-3191).

``reveal PATH FLAG`` answers one of a few views (a directory listing, the file view, an element, ``--grep``, a mode such
as ``--show-ast``), and ``reveal://`` takes the same parser's flags. Each reads some of them; one it does not read exits
2 before anything is read, naming what does read it, as every noun does (COMMAND_MODEL "Applicability", Scott
2026-12-18: consistency over past consumers). It used to print "has no effect" and exit 0, which an agent reading the
exit code never saw.

``PATH_READERS`` declares, per flag, which targets read it. An option another table owns (an adapter's guarded flags, the
element views' controls) is read from there; an option with no row at all is refused, so a new one cannot be noted
and dropped. ``tests/test_every_option_is_read_or_refused_back3191.py`` runs every parser option against every answer.
Only the presentation options (``--max-items``, ``--max-snippet-chars``, ``--breadcrumbs``) are taken by an answer that has
nothing for them to shape; the flag ledger says so (BACK-2744).
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Union

from ...registry import get_analyzer_mapping, get_markdown_extensions, language_extensions
from ..defaults import _option_names, _parser_defaults
from ..invocation import typed_spelling

HTML_EXTENSIONS = frozenset({'.html', '.htm'})
# The modes of the main command that answer beside a path read: they print text, and read next to nothing.
MODES = {'show_ast': '--show-ast', 'decorator_stats': '--decorator-stats', 'agent_help': '--agent-help',
         'disable_breadcrumbs': '--disable-breadcrumbs'}
# The reports on one file that an option asks for: an answer of its own, which reads its own companions only.
NGINX_REPORTS = ('extract', 'check_acl', 'validate_nginx_acme', 'global_audit', 'check_conflicts', 'cpanel_certs', 'diagnose')
JSON_REPORTS = ('validate_nginx_acme', 'global_audit')  # the others print text only
REPORTS = {dest: '--' + dest.replace('_', '-') for dest in (*NGINX_REPORTS, 'validate_schema')}
# Each view as a refusal names it.
VIEW_NAMES = {'ast': 'a --name/--type/--sort query', 'element': 'an element read', 'meta': 'a summary (--meta)',
              'grep': '--grep', 'files': 'a file list (--files)', 'tree': 'a directory listing', 'file': 'the file view',
              **REPORTS, **MODES}


@dataclass(frozen=True)
class PathTarget:
    """What is being answered: its view (``tree``, ``files``, ``meta``, ``grep`` and ``ast`` over a directory or a file,
    ``file`` for the whole-file structure view, ``element`` for one element, a report's or a mode's dest, ``uri`` for
    ``reveal://``),
    the file's suffix, and the flags that pick a variant of the view."""
    view: str
    is_dir: bool = False
    suffix: str = ''
    typed: bool = False
    viewed: bool = False  # an element read bound to an element view (--view, --transitive, ...): it reads --depth
    json: bool = False

    @property
    def markdown(self) -> bool:
        return self.view == 'file' and self.suffix in get_markdown_extensions()

    @property
    def html(self) -> bool:
        return self.view == 'file' and self.suffix in HTML_EXTENSIONS

    @property
    def nginx(self) -> bool:
        return self.view == 'file' and self.suffix == '.conf'

    @property
    def walks(self) -> bool:
        return self.is_dir and self.view not in MODES


def target_of(path: Path, view: str, element: Optional[str] = None, args=None, request=None) -> PathTarget:
    """The target of this request: *view* is the one ``selected_answers`` picked, an element read overriding it;
    *request* the bound element request (``_element_request``), None when no element control was given."""
    return PathTarget(view='element' if element and view == 'file' else view, is_dir=path.is_dir(),
                      suffix=path.suffix.lower(), typed=bool(getattr(args, 'typed', False)),
                      viewed=request is not None, json=getattr(args, 'format', None) == 'json')


@dataclass(frozen=True)
class Reader:
    """Who reads a flag: ``where`` says whether this target does (given the flags too); ``readers`` names what does,
    for the refusal, or says what to do instead: after ``nothing: ``, or given the target and its path as a shell word."""
    where: Callable[[PathTarget, Any], bool]
    readers: Union[str, Callable[[PathTarget, str], str]]

    def instead(self, target: PathTarget, word: str) -> str:
        if not isinstance(self.readers, str):
            return self.readers(target, word)
        return self.readers.removeprefix('nothing: ') if self.readers.startswith('nothing: ') else f'it reads {self.readers}'


def _view(*views: str) -> Callable[[PathTarget, Any], bool]:
    return lambda t, a: t.view in views


def _nowhere(target: PathTarget, args: Any) -> bool:
    return False


def _anywhere(target: PathTarget, args: Any) -> bool:
    return True


def _marked_up(target: PathTarget, args: Any) -> bool:
    return target.markdown or target.html


def _slices(target: PathTarget, args: Any) -> bool:
    """Whether --head/--tail/--range has lines or rows to slice: a file's, an element's, a search's hits."""
    return target.view in ('grep', 'element') or (target.view == 'file' and not target.html)


def _slice_instead(target: PathTarget, word: str) -> str:
    if target.is_dir:
        return 'slice a file with it; cap a listing with --max-entries N (or --depth N)'
    return 'it reads the file view (not of an HTML file), an element and --grep'


def _limit_instead(target: PathTarget, word: str) -> str:
    if target.view == 'grep':
        return '--max-items N caps the hits, --all shows every one'
    if target.is_dir:
        return f'cap it with --max-entries N (or --depth N); reveal ast {word} --limit N caps element rows'
    return f'slice the file with --head N, --tail N or :N-M; reveal ast {word} --limit N caps element rows'


def _history(flag: str) -> Reader:
    return Reader(_nowhere, lambda t, word: f'for history, use reveal git {word} --view history {flag} DATE')


def _orders(target: PathTarget, args: Any) -> bool:
    return target.view == 'files' or (target.view in ('tree', 'ast') and bool(getattr(args, 'sort', None)))


def _orders_up(target: PathTarget, args: Any) -> bool:
    """--asc beside a descending order asks for both directions."""
    return _orders(target, args) and not getattr(args, 'desc', False) and not (getattr(args, 'sort', None) or '').startswith('-')


def _order_instead(target: PathTarget, word: str) -> str:
    return 'it orders a sort: add --sort FIELD (or --files, which lists newest first)'


def _order_up_instead(target: PathTarget, word: str) -> str:
    return 'it orders an ascending sort: add --sort FIELD (or --files), without --desc or --sort=-FIELD'


def _reads_depth(target: PathTarget, args: Any) -> bool:
    if target.view == 'file':
        return not target.typed and not target.json  # JSON holds the whole outline
    return target.view == 'tree' or target.viewed or (target.view == 'element' and bool(getattr(args, 'outline', False)))


def _related(target: PathTarget, args: Any) -> bool:
    return target.markdown and bool(getattr(args, 'related', False) or getattr(args, 'related_all', False))


def _picks_rules(target: PathTarget, args: Any) -> bool:
    return target.view == 'validate_schema' or (target.view == 'uri' and bool(getattr(args, 'check', False)))


_NGINX = 'an nginx configuration file (reveal nginx.conf FLAG) or an nginx:// URI (reveal help://nginx)'
_LISTING = 'a directory listing'
_MARKUP = 'the file view of a Markdown or HTML file'
_MARKDOWN = 'the file view of a Markdown file'
_NOTHING = 'nothing a path read answers (reveal help://nginx lists the nginx options)'
_RELATED_DOCS = 'a Markdown file (reveal doc.md --related)'
_WITH_RELATED = 'a Markdown file read with --related (reveal doc.md --related FLAG)'
_CHECK = 'reveal check PATH'

# dest -> Reader. Grouped by who reads it.
PATH_READERS: Dict[str, Reader] = {
    # Every answer: how it is printed and where it goes. A format or file an answer does not write is refused by
    # formats.require_supported_format and reject_unhonored_also_json.
    'format': Reader(_anywhere, 'every answer'),
    'output': Reader(lambda t, a: t.view not in MODES, 'an answer with a file to write (reveal help://output)'),
    'copy': Reader(_anywhere, 'every answer'),
    'provenance': Reader(_anywhere, 'every answer'),
    'perf': Reader(_anywhere, 'every answer'),
    'breadcrumbs': Reader(_anywhere, 'every answer'),
    'max_items': Reader(_anywhere, 'every answer'),
    'max_snippet_chars': Reader(_anywhere, 'every answer'),
    'all': Reader(_anywhere, 'every answer'),
    'verbose': Reader(_nowhere, 'an answer with detail levels (--detail)'),
    'fail_on': Reader(_nowhere, 'reveal check, and the nouns whose help lists it'),
    # What picks the answer (SELECTORS), read by the answer it picks.
    'meta': Reader(_view('meta'), 'a whole file or directory (reveal PATH --meta)'),
    'grep': Reader(_view('grep'), 'a whole file or directory (reveal PATH --grep PATTERN)'),
    'files': Reader(_view('files'), 'a directory (reveal DIR --files)'),
    'name': Reader(_view('ast'), 'a whole file or directory (reveal PATH --name PATTERN)'),
    'type': Reader(_view('ast', 'tree', 'files'), 'a directory listing (--type LANGUAGE) or the elements of a file or '
                                                  'directory (--type KIND)'),
    'sort': Reader(_view('ast', 'tree', 'files'), 'a directory listing, --files and a --name/--type query'),
    **{dest: Reader(_view(dest), 'nothing: it is an answer of its own') for dest in (*MODES, 'stdin')},
    # Rows: how many, which, in what order.
    'limit': Reader(_view('ast'), _limit_instead),
    'since': _history('--since'),
    'until': _history('--until'),
    'head': Reader(_slices, _slice_instead),
    'tail': Reader(_slices, _slice_instead),
    'range': Reader(_slices, _slice_instead),
    'desc': Reader(_orders, _order_instead),
    'asc': Reader(_orders_up, _order_up_instead),
    # Directory views.
    'exclude': Reader(lambda t, a: t.walks, _LISTING),
    'respect_gitignore': Reader(lambda t, a: t.walks or (t.view == 'decorator_stats' and t.is_dir)
                                or (t.viewed and bool(getattr(a, 'transitive', False))),
                                'a directory, and an element view that follows calls (--transitive)'),
    'ext': Reader(lambda t, a: t.is_dir and t.view in ('tree', 'files', 'grep', 'ast'),
                  'a directory tree, --files, --grep or a --name/--type query'),
    'fast': Reader(_view('tree'), 'the directory tree'),
    'dir_limit': Reader(_view('tree'), 'the directory tree'),
    'max_entries': Reader(_view('tree', 'files'), 'the directory tree and --files'),
    'depth': Reader(_reads_depth, 'the directory tree, the text file view and an element view '
                                  '(--view boundary --transitive --depth N)'),
    'fields': Reader(lambda t, a: t.view == 'ast' or (t.view == 'uri' and not getattr(a, 'check', False)),
                     'a --name/--type query or a URI answer (reveal ast PATH --fields a,b)'),
    # The file view, a whole file at a time.
    'fallback': Reader(_view('file', 'element', *REPORTS), 'the file view and an element read'),
    'outline': Reader(_view('file', 'element'), 'the file view and a Markdown section (reveal FILE --outline)'),
    'frontmatter': Reader(lambda t, a: t.markdown and not t.typed, 'the file view of a Markdown file (reveal FILE.md --frontmatter)'),
    'typed': Reader(_view('file'), 'the file view (reveal FILE --typed)'),
    'filter': Reader(lambda t, a: t.view == 'file' and t.typed and not t.json,
                     'the typed file view in text (reveal FILE --typed --filter CATEGORY)'),
    # --grep.
    'ignore_case': Reader(_view('grep'), 'a --grep search'),
    # Markdown and HTML files.
    'links': Reader(_marked_up, _MARKUP),
    'link_type': Reader(_marked_up, _MARKUP),
    'broken_only': Reader(_marked_up, _MARKUP),
    'domain': Reader(_marked_up, _MARKUP),
    'code': Reader(lambda t, a: t.markdown, _MARKDOWN),
    'language': Reader(lambda t, a: t.markdown, _MARKDOWN),
    'inline': Reader(lambda t, a: t.markdown, _MARKDOWN),
    'related': Reader(lambda t, a: t.markdown, _RELATED_DOCS),
    'related_all': Reader(lambda t, a: t.markdown, _RELATED_DOCS),
    'related_flat': Reader(_related, _WITH_RELATED),
    'related_limit': Reader(_related, _WITH_RELATED),
    'related_depth': Reader(lambda t, a: _related(t, a) and not getattr(a, 'related_all', False),
                            _WITH_RELATED + '; --related-all has no depth limit'),
    'section': Reader(lambda t, a: t.markdown, 'a Markdown file (reveal FILE.md --section NAME)'),
    'validate_schema': Reader(_view('validate_schema'), 'a Markdown file (reveal FILE.md --validate-schema SCHEMA)'),
    'metadata': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'semantic': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'scripts': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'styles': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    # nginx files.
    'server_name': Reader(lambda t, a: t.nginx, _NGINX),
    'extract': Reader(_view('extract'), _NGINX),
    'canonical_only': Reader(_view('extract'), 'an nginx configuration file read with --extract domains (reveal nginx.conf --extract domains)'),
    'log_path': Reader(_view('diagnose'), 'an nginx configuration file read with --diagnose (reveal nginx.conf --diagnose --log-path PATH)'),
    'audit': Reader(_nowhere, _NOTHING),
    'probe': Reader(_nowhere, _NOTHING),
    # Other commands' options.
    'check': Reader(_view('uri'), f'a URI; for files, {_CHECK}'),
    'select': Reader(_picks_rules, f'{_CHECK} --select RULES, --validate-schema and reveal:// --check'),
    'ignore': Reader(_picks_rules, f'{_CHECK} --ignore RULES, --validate-schema and reveal:// --check'),
    'severity': Reader(_nowhere, f'{_CHECK} --severity LEVEL'),
    'group': Reader(_nowhere, f'{_CHECK} --group off'),
    'recursive': Reader(_nowhere, 'reveal check DIR --recursive'),
    'config': Reader(_nowhere, f'nothing: name the config file in a variable, REVEAL_CONFIG=FILE {_CHECK}'),
    'hotspots': Reader(_nowhere, 'nothing: the ranking is reveal metrics PATH --view hotspots'),
    'summary': Reader(_nowhere, 'reveal health TARGET --summary and a list (reveal --stdin --format json --summary)'),
    'advanced': Reader(_nowhere, 'a URI health check (reveal ssl://HOST --check --advanced; '
                                 'reveal domain://HOST --check --advanced)'),
    # The three nginx file audits whose handlers filter their rows by it (BACK-3363: it was refused on all of them).
    'only_failures': Reader(_view('validate_nginx_acme', 'global_audit', 'cpanel_certs'),
                            'reveal health (reveal health --stdin --only-failures), an ops URI that reports health '
                            'checks (reveal ssl://HOST --check --only-failures) and the nginx file audits '
                            '--validate-nginx-acme, --global-audit and --cpanel-certs'),
    'base_path': Reader(_nowhere, 'claude:// and codex:// (reveal claude:// --base-path PATH)'),
    'with_stats': Reader(_nowhere, 'claude:// session lists (reveal claude:// --with-stats)'),
    'code_only': Reader(_nowhere, 'reveal stats and reveal metrics (--code-only)'),
}
_UNDECLARED = Reader(_nowhere, lambda t, word: 'reveal help://flags lists every option')


def _owned_elsewhere() -> Dict[str, Reader]:
    """The rows other declarations own: the flags an operations adapter guards, and the element views' controls."""
    from ...adapters.registry import get_adapter_class, list_supported_schemes
    from ...nav_params import ELEMENT_VIEW_SPECS
    from ...utils.query_binding import legacy_flag_dests
    rows: Dict[str, Reader] = {}
    for scheme in list_supported_schemes():
        adapter = get_adapter_class(scheme)
        for flag in getattr(adapter, 'GUARDED_FLAGS', ()):
            rows[flag.attr] = Reader(_view(flag.attr), getattr(adapter, 'GUARDED_FLAG_CONTEXT', '') or f'{scheme}://')
    for spec in ELEMENT_VIEW_SPECS:
        for dest in ((spec.cli.dest if spec.cli else None) or spec.name, *legacy_flag_dests(spec)):
            rows[dest] = Reader(lambda t, a: t.viewed, 'a view of a code element (reveal FILE ELEMENT --view VIEW)')
    return rows


def reader_of(dest: str) -> Reader:
    """Who reads *dest*; an option no table declares is read by nothing."""
    return PATH_READERS.get(dest) or _owned_elsewhere().get(dest) or _UNDECLARED


def unread_option(target: PathTarget, args, word: str, answer: Optional[str] = None) -> Optional[str]:
    """The refusal of the first option the command line gave that *target* does not read, or None. A given option is
    one whose value is not the parser's default. *word* is the target as a shell word, *answer* what to call it when
    its view's name does not."""
    return first_unread(dict.fromkeys((*PATH_READERS, *_option_names())), reader_of, target, args, word,
                        answer or VIEW_NAMES[target.view], _parser_defaults(), _option_names())


def first_unread(dests: Iterable[str], reader_of: Callable[[str], Reader], target: PathTarget, args, word: str, answer: str,
                 defaults: Dict[str, Any], names: Dict[str, str]) -> Optional[str]:
    """The one judge behind every table of readers: a path read's here, a command's in ``command_reads``. The refusal of the
    first of *dests* that *args* gives (*defaults*: the parser's) and *target* does not read, or None. *names*: each
    option's spelling."""
    for dest in dests:
        value = getattr(args, dest, None)
        if value is None or value == defaults.get(dest):
            continue
        reader = reader_of(dest)
        if not reader.where(target, args):
            flag = typed_spelling(dest, names.get(dest, '--' + dest.replace('_', '-')))
            return f'{flag} is not read by {answer}: {reader.instead(target, word)}'
    return None


# The options that each pick the answer, and the view they pick, in the order a refusal names them. --name, --type KIND
# and --sort are one query.
SELECTORS = {'show_ast': 'show_ast', 'decorator_stats': 'decorator_stats', **{dest: dest for dest in REPORTS}, 'meta': 'meta', 'grep': 'grep', 'files': 'files',
             'name': 'ast', 'type': 'ast', 'sort': 'ast'}


def _reports_on(dest: str, path: Path) -> bool:
    """Whether *path* is a file the report option *dest* reads; on any other it picks nothing and is refused as unread."""
    return path.suffix.lower() == '.conf' if dest in NGINX_REPORTS else path.suffix.lower() in get_markdown_extensions()


def _names_a_kind(word: str) -> bool:
    """Whether *word* is what ``ast --kind`` calls an element: a kind ast itself names, or a category an analyzer declares."""
    from ...adapters.ast.filtering import KIND_CATEGORIES, normalize_type_condition
    declared = {category for analyzer in get_analyzer_mapping().values()
                for category in (*getattr(analyzer, 'DECLARATION_CATEGORIES', ()), *getattr(analyzer, 'KINDS', ()))}
    return not declared.union(KIND_CATEGORIES.values()).isdisjoint(normalize_type_condition({'op': '==', 'value': word})['value'])


def listed_language(word: Optional[str]) -> List[str]:
    """The extensions of the language ``--type WORD`` names on a directory; empty when the word is an element kind. A word
    that is both is the kind (``service``: a .proto's services, and an extension), and ``--ext`` names the files."""
    extensions = language_extensions(word) if word else []
    return [] if extensions and _names_a_kind(word or '') else extensions


def selected_answers(path: Path, args) -> Dict[str, str]:
    """view -> the option that picked it, for every answer the request chose. On a directory --sort and --type LANGUAGE
    order and filter the listing; on a file --files picks nothing."""
    picked: Dict[str, str] = {}
    is_dir = path.is_dir()
    for dest, view in SELECTORS.items():
        value = getattr(args, dest, None)
        if not value or (dest == 'files' and not is_dir) or (is_dir and dest == 'sort'):
            continue
        if dest in REPORTS and (is_dir or not _reports_on(dest, path)):
            continue
        if is_dir and dest == 'type' and listed_language(value):
            continue
        picked.setdefault(view, typed_spelling(dest, '--' + dest.replace('_', '-')))
    return picked


def two_answers(picked: Dict[str, str]) -> Optional[str]:
    """The refusal of a request that chose two answers (COMMAND_MODEL "One answer per request", BACK-3047), or None."""
    options = list(picked.values())
    return f'{options[0]} and {options[1]} each select the answer: give one of them' if len(options) > 1 else None


def refusal_of(path: Path, path_str: str, args, element: Optional[str] = None, request=None) -> Optional[str]:
    """Why *args*, a read of *path*, is refused for its options, or None: two answers chosen, or an option the answer it
    chose does not read. The one judge of a path read and of a list that answers as one."""
    picked = selected_answers(path, args)
    view = next(iter(picked), 'tree' if path.is_dir() else 'file')
    return two_answers(picked) or two_languages(path, args) or unread_option(target_of(path, view, element, args, request), args,
                                                                             shlex.quote(path_str))


def two_languages(path: Path, args) -> Optional[str]:
    """The refusal of --type LANGUAGE beside --ext, which says the same thing (R9), or None."""
    word, ext = getattr(args, 'type', None), getattr(args, 'ext', None)
    if not (path.is_dir() and ext and listed_language(word)):
        return None
    return f'--type {word} and --ext {ext} each say which files: give one of them'
