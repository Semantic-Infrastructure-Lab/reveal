"""What a path read reads (BACK-3046).

``reveal PATH FLAG`` answers one of a few views (a directory listing, the file view, an element, ``--grep``). Each
view reads some of the main parser's flags; one it does not read exits 2 before anything is read, naming what does
read it, as every noun does (COMMAND_MODEL "Applicability", Scott 2026-12-18: consistency over past consumers). It
used to print "has no effect" and exit 0, which an agent reading the exit code never saw.

``PATH_READERS`` declares, per flag, which targets read it. A flag not declared here is either read by every path
read, refused by its own route (a mode, a retired spelling, an adapter guard) or a global that answers quietly;
``tests/test_path_read_declarations_back3046.py`` runs every parser flag against every target shape and fails on a flag
that is none of these, so a new flag has to be classified here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ...registry import get_markdown_extensions

HTML_EXTENSIONS = frozenset({'.html', '.htm'})


@dataclass(frozen=True)
class PathTarget:
    """The path read being answered: its view (``tree``, ``files``, ``meta`` and ``grep`` over a directory or a file,
    ``file`` for the whole-file structure view, ``element`` for one element), the file's suffix, and the flags that
    pick a variant of the view."""
    view: str
    is_dir: bool
    suffix: str
    typed: bool = False
    viewed: bool = False  # an element read bound to an element view (--view, --transitive, ...): it reads --depth

    @property
    def markdown(self) -> bool:
        return self.view == 'file' and self.suffix in get_markdown_extensions()

    @property
    def html(self) -> bool:
        return self.view == 'file' and self.suffix in HTML_EXTENSIONS

    @property
    def nginx(self) -> bool:
        return self.view == 'file' and self.suffix == '.conf'


def target_of(path: Path, view: str, element: Optional[str], args, request=None) -> PathTarget:
    """The target of this path read: *view* is ``file.py``'s ``_path_read_view``, an element read overriding it;
    *request* the bound element request (``_element_request``), None when no element control was given."""
    return PathTarget(view='element' if element and not path.is_dir() else view, is_dir=path.is_dir(),
                      suffix=path.suffix.lower(), typed=bool(getattr(args, 'typed', False)),
                      viewed=request is not None)


@dataclass(frozen=True)
class Reader:
    """Who reads a flag: ``where`` says whether this target does (given the flags too); ``readers`` names what does,
    for the refusal."""
    where: Callable[[PathTarget, object], bool]
    readers: str


def _view(*views: str) -> Callable[[PathTarget, object], bool]:
    return lambda t, a: t.view in views


def _nowhere(target: PathTarget, args: object) -> bool:
    return False


_NGINX = 'an nginx configuration file (reveal nginx.conf FLAG) or an nginx:// URI (reveal help://nginx)'
_LISTING = 'a directory listing'
_NGINX_FAILURE_AUDITS = ('validate_nginx_acme', 'global_audit', 'cpanel_certs')
_MARKUP = 'the file view of a Markdown or HTML file'
_NOTHING = 'nothing a path read answers (reveal help://nginx lists the nginx options)'

# dest -> Reader. Measured: each (flag, view) cell was probed on the code before BACK-3046, and a flag a view
# read without noting it is declared read here; the rest is refused. Grouped by who reads it.
PATH_READERS = {
    # Directory views.
    'exclude': Reader(lambda t, a: t.is_dir, _LISTING),
    'ext': Reader(lambda t, a: t.is_dir and t.view in ('tree', 'files', 'grep', 'ast'),
                  'a directory tree, --files, --grep or a --name/--type query'),
    'fast': Reader(_view('tree'), 'the directory tree'),
    'dir_limit': Reader(_view('tree'), 'the directory tree'),
    'max_entries': Reader(lambda t, a: t.is_dir and t.view in ('tree', 'files'), 'the directory tree and --files'),
    'depth': Reader(lambda t, a: t.view == 'tree' or (t.view == 'file' and not t.typed) or t.viewed
                    or (t.view == 'element' and bool(getattr(a, 'outline', False))),
                    'the directory tree, the file view and an element view (--view boundary --transitive --depth N)'),
    'fields': Reader(_view('ast'), 'a --name/--type query or a URI answer (reveal ast PATH --fields a,b)'),
    # The file view, a whole file at a time.
    'head': Reader(lambda t, a: t.view in ('grep', 'element') or (t.view == 'file' and not t.html),
                   'the file view (not of an HTML file), an element and --grep'),
    'tail': Reader(lambda t, a: t.view in ('grep', 'element') or (t.view == 'file' and not t.html),
                   'the file view (not of an HTML file), an element and --grep'),
    'outline': Reader(_view('file', 'element'), 'the file view and a Markdown section (reveal FILE --outline)'),
    'frontmatter': Reader(_view('file'), 'the file view (reveal FILE --frontmatter)'),
    'typed': Reader(_view('file'), 'the file view (reveal FILE --typed)'),
    'related_flat': Reader(_view('file'), 'the file view (reveal FILE --related-flat)'),
    'filter': Reader(lambda t, a: t.view == 'file' and t.typed, 'the typed file view (reveal FILE --typed --filter CATEGORY)'),
    # --grep.
    'ignore_case': Reader(_view('grep'), 'a --grep search'),
    # Markdown and HTML files.
    'links': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'link_type': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'broken_only': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'domain': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'code': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'language': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'inline': Reader(lambda t, a: t.markdown or t.html, _MARKUP),
    'section': Reader(lambda t, a: t.markdown, 'a Markdown file (reveal FILE.md --section NAME)'),
    'validate_schema': Reader(lambda t, a: t.markdown, 'a Markdown file (reveal FILE.md --validate-schema SCHEMA)'),
    'metadata': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'semantic': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'scripts': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    'styles': Reader(lambda t, a: t.html, 'the file view of an HTML file'),
    # nginx files.
    'server_name': Reader(lambda t, a: t.nginx, _NGINX),
    'extract': Reader(lambda t, a: t.nginx, _NGINX),
    'canonical_only': Reader(lambda t, a: t.nginx and bool(getattr(a, 'extract', None)),
                             'an nginx configuration file read with --extract domains (reveal nginx.conf --extract domains)'),
    'log_path': Reader(lambda t, a: t.nginx and bool(getattr(a, 'diagnose', False)),
                       'an nginx configuration file read with --diagnose (reveal nginx.conf --diagnose --log-path PATH)'),
    'audit': Reader(_nowhere, _NOTHING),
    'probe': Reader(_nowhere, _NOTHING),
    # Other nouns' options.
    'recursive': Reader(_nowhere, 'reveal check DIR --recursive'),
    'config': Reader(_nowhere, 'nothing: reveal check never read it'),
    'advanced': Reader(_nowhere, 'a URI health check (reveal ssl://HOST --check --advanced; '
                                 'reveal domain://HOST --check --advanced)'),
    # The three nginx file audits whose handlers filter their rows by it (BACK-3363: it was refused on all of them).
    'only_failures': Reader(lambda t, a: t.nginx and any(getattr(a, audit, False) for audit in _NGINX_FAILURE_AUDITS),
                            'reveal health (reveal health --stdin --only-failures), an ops URI that reports health '
                            'checks (reveal ssl://HOST --check --only-failures) and the nginx file audits '
                            '--validate-nginx-acme, --global-audit and --cpanel-certs'),
    'base_path': Reader(_nowhere, 'claude:// and codex:// (reveal claude:// --base-path PATH)'),
    'with_stats': Reader(_nowhere, 'claude:// session lists (reveal claude:// --with-stats)'),
    'code_only': Reader(_nowhere, 'reveal stats and reveal metrics (--code-only)'),
}


def unread_by_path_read(target: PathTarget, args, defaults: dict) -> Optional[tuple]:
    """The first declared flag the command line gave that this target does not read, as (dest, readers); the given
    flags are those whose value is not the parser's default."""
    for dest, reader in PATH_READERS.items():
        value = getattr(args, dest, None)
        if value is None or value is False or value == defaults.get(dest) or reader.where(target, args):
            continue
        return dest, reader.readers
    return None
