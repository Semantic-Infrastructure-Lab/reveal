"""Analyzer registry for reveal - file type registration and lookup.

This module provides the central registry for file analyzers:
- @register() decorator to register analyzers for file extensions
- get_analyzer() to look up analyzer by file path
- get_all_analyzers() for introspection

Design:
    The registry is separate from the base FileAnalyzer class to maintain
    clean separation of concerns. Analyzers register themselves at import
    time using the decorator, and the registry handles all lookup logic
    including shebang detection and TreeSitter fallback.
"""

import functools
import logging
import os
import re
from pathlib import Path
from typing import FrozenSet, NamedTuple, Optional, Dict, Any

from .utils.causes import failure_cause
from .utils.nginx_conf import has_nginx_block
from .utils.plugin_trust import project_plugin_dir, project_plugins_trusted, untrusted_warning
from .utils.plugin_warnings import DiscoveryNotes, plugin_warning

logger = logging.getLogger(__name__)

# What the generic tree-sitter fallback honestly delivers (BACK-1447): the raw file view
# always works, but the outline comes from generic node kinds -- on a 2-function sample
# elm/erlang/ocaml/r/verilog extract nothing.
# One wording, shared by `--languages`, `help://languages` and `--explain-file`.
FALLBACK_SUPPORT_NOTE = "Raw file view plus a best-effort outline (may be empty)"

# Extension → tree-sitter language name for dynamic fallback analyzer creation.
# Also imported by main.py to build the --help fallback language list.
# When adding a new language: add it here once; main.py picks it up automatically.
TREESITTER_EXTENSION_MAP: Dict[str, str] = {
    '.c': 'c',
    '.h': 'c',
    '.cpp': 'cpp',
    '.cc': 'cpp',
    '.cxx': 'cpp',
    '.hpp': 'cpp',
    '.hxx': 'cpp',
    '.java': 'java',
    '.rb': 'ruby',
    '.php': 'php',
    '.swift': 'swift',
    '.scala': 'scala',
    '.cs': 'c_sharp',
    '.lua': 'lua',
    '.r': 'r',
    '.elm': 'elm',
    '.ex': 'elixir',
    '.exs': 'elixir',
    '.zig': 'zig',
    '.v': 'verilog',
    '.sv': 'verilog',
    '.svh': 'verilog',
    '.m': 'objc',
    '.mm': 'objc',
    '.sql': 'sql',
    '.hs': 'haskell',
    '.ml': 'ocaml',
    '.mli': 'ocaml',
    '.ocaml': 'ocaml',
    '.erl': 'erlang',
    '.hrl': 'erlang',
}

# Files whose whole name says their language (BACK-1300): the Ruby DSL files of rake, Bundler and their kin.
CODE_FILE_NAMES: Dict[str, str] = dict.fromkeys((
    'rakefile', 'gemfile', 'guardfile', 'capfile', 'vagrantfile', 'podfile', 'fastfile', 'appraisals', 'thorfile',
), '.rb')


def file_extension(path: Path) -> str:
    """The extension that says *path*'s language: its own suffix, or the one its whole name stands for (``Rakefile``
    is ``.rb``). Language and code-file decisions read this, never ``path.suffix``."""
    return path.suffix or CODE_FILE_NAMES.get(path.name.lower(), '')


class _AnalyzerRegistry(Dict[str, type]):
    """The extension -> analyzer map; every change drops the cached extension sets (BACK-2120).

    ``register()`` is the usual writer, but plugins' discovery, tests and tools edit the map
    directly, and ``get_code_extensions`` / ``get_markdown_extensions`` are derived from it.
    Overriding the mutators keeps those answers a function of the registry without costing
    their cached reads anything.
    """

    __slots__ = ()

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        _drop_extension_caches()

    def __delitem__(self, key):
        super().__delitem__(key)
        _drop_extension_caches()

    def __ior__(self, other):  # type: ignore[misc]  # dict's own signature clashes with __or__'s
        result = super().__ior__(other)
        _drop_extension_caches()
        return result

    def clear(self):
        super().clear()
        _drop_extension_caches()

    def pop(self, *args):
        try:
            return super().pop(*args)
        finally:
            _drop_extension_caches()

    def popitem(self):
        try:
            return super().popitem()
        finally:
            _drop_extension_caches()

    def setdefault(self, *args):
        try:
            return super().setdefault(*args)
        finally:
            _drop_extension_caches()

    def update(self, *args, **kwargs):
        super().update(*args, **kwargs)
        _drop_extension_caches()


# Registry for file type analyzers
_ANALYZER_REGISTRY: Dict[str, type] = _AnalyzerRegistry()

# Declarations with no behavior (Python type stubs). They have an analyzer, so
# `reveal x.pyi` works, but directory scans skip them: a stub next to its module
# would count each function twice, list every stub function as uncalled, and
# report the module's imports twice in surface:// (BACK-1467).
DECLARATION_ONLY_EXTENSIONS: FrozenSet[str] = frozenset({'.pyi'})

# BACK-583: extensions registered by more than one analyzer, where real
# dispatch (get_analyzer()) resolves correctly via content/path sniffing
# (e.g. _try_conf_detection for nginx-vs-ini '.conf' files) but the registry
# itself is a single dict slot per extension — whichever analyzer's @register
# decorator runs last at import time silently wins that slot. Introspection
# callers that read the registry directly (get_all_analyzers(),
# get_analyzer_mapping(), `reveal help://languages`) would otherwise report that
# one winner as *the* answer with no signal it's content-dependent. Extend
# this when a new extension is double-registered — the KeyError-shaped ratchet
# in tests/test_registry_integrity.py catches a double-registration that
# isn't listed here.
AMBIGUOUS_EXTENSIONS: Dict[str, str] = {
    '.conf': (
        "Content-dependent: nginx-shaped files route to NginxAnalyzer, "
        "everything else to IniAnalyzer (see _try_conf_detection). This "
        "entry reflects only the registry's last-registered class, not "
        "necessarily what a given file resolves to."
    ),
}

# Plugin discovery state — reset via _reset_plugin_discovery() in tests
_plugins_loaded: bool = False
# What discovery met, replayed into every invocation that discovers again (BACK-2659).
_plugin_notes = DiscoveryNotes(logger)


def discover_plugins(cwd: Optional[Path] = None) -> None:
    """Load *_analyzer.py plugins from project-local and user-global dirs.

    Scans in order:
      1. <cwd>/.reveal/analyzers/  — project-local plugins, only when the user trusts the project
           (utils/plugin_trust.py, BACK-1056)
      2. ~/.reveal/plugins/         — user-global plugins

    Each discovered file is imported; @register decorators fire as a side
    effect, adding the analyzer to _ANALYZER_REGISTRY. Called once per
    process (no-op on subsequent calls).
    """
    global _plugins_loaded
    if _plugins_loaded:
        _plugin_notes.replay()
        return
    _plugins_loaded = True
    _plugin_notes.clear()

    base = cwd if cwd is not None else Path.cwd()
    project_dir = project_plugin_dir(base, 'analyzers')
    for plugin_dir in (project_dir, Path.home() / '.reveal' / 'plugins'):
        if plugin_dir is None or not plugin_dir.is_dir():
            continue
        if plugin_dir is project_dir and not project_plugins_trusted(base):
            if any(plugin_dir.glob('*_analyzer.py')):
                _plugin_notes.note(untrusted_warning('analyzer', plugin_dir), logging.WARNING,
                                   'Project analyzer plugins not loaded (untrusted): %s', plugin_dir)
            continue
        for plugin_file in sorted(plugin_dir.glob('*_analyzer.py')):
            _load_plugin_file(plugin_file)


def _load_plugin_file(plugin_file: Path) -> None:
    """Import a single plugin file, logging failures without raising."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location(plugin_file.stem, plugin_file)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            logger.debug('Loaded plugin: %s', plugin_file)
    except Exception as e:  # boundary-ok: broad-except -- a user plugin is arbitrary code; the failure is a plugin_warning naming the plugin, and the rest still load
        cause, where = failure_cause(e), plugin_file.as_posix()  # path_utils imports this module
        _plugin_notes.note(
            plugin_warning('plugin_load_failed',
                           f"analyzer plugin {where} did not load ({cause}), so its file types use "
                           "the built-in analyzers", path=where, kind='analyzer', reason=cause),
            logging.WARNING, 'Plugin load failed (%s): %s', plugin_file.name, cause)
        logger.debug('Plugin load failed: %s', plugin_file, exc_info=True)


def _reset_plugin_discovery() -> None:
    """Reset plugin discovery state — for test isolation only."""
    global _plugins_loaded
    _plugins_loaded = False
    _plugin_notes.clear()
    # The cached extension sets include what discovery registered and the next call rediscovers.
    _drop_extension_caches()


def register(*extensions, name: str = '', icon: str = '', category: str = 'code'):
    """Decorator to register an analyzer for file extensions.

    Usage:
        @register('.py', name='Python', icon='')
        class PythonAnalyzer(FileAnalyzer):
            ...

    Args:
        extensions: File extensions to register (e.g., '.py', '.rs')
        name: Display name for this file type
        icon: Emoji icon for this file type
        category: Content category — 'code', 'data', 'doc', or 'config' (default 'code')
    """
    def decorator(cls):
        # Store metadata on class (before the insert: the cached extension sets read it)
        cls.type_name = name or cls.__name__.replace('Analyzer', '')
        cls.icon = icon
        cls.CATEGORY = category

        for ext in extensions:
            _ANALYZER_REGISTRY[ext.lower()] = cls

        return cls

    return decorator


def _is_nginx_content(path: str) -> bool:
    """Detect nginx config by content patterns.

    Args:
        path: File path to check

    Returns:
        True if file contains nginx config patterns
    """
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            # Read first 4KB for detection
            content = f.read(4096)

        # Nginx-specific patterns (unlikely in INI files)
        nginx_patterns = [
            'server {',       # Server block
            'server{',        # Compact style
            'location /',     # Location block
            'upstream ',      # Upstream block
            'listen ',        # Listen directive
            'proxy_pass ',    # Proxy directive
            'ssl_certificate',  # SSL config
        ]

        return any(pattern in content for pattern in nginx_patterns) or has_nginx_block(content)
    except (IOError, OSError):
        return False


def _is_nginx_path(file_path: Path) -> bool:
    """Check if path indicates nginx config."""
    path_str = str(file_path.resolve())
    return '/nginx/' in path_str or '/etc/nginx/' in path_str


def _get_nginx_analyzer_class() -> type:
    """Lazy-load and return NginxAnalyzer class."""
    from .analyzers.nginx import NginxAnalyzer
    return NginxAnalyzer


def _is_dotenv_filename(name: str) -> bool:
    """Match the dotenv naming convention (.env, .env.local, .env.production,
    secrets.env, ...). Mirrors S001._is_env_file's semantics — keep the two
    in sync if either changes (BACK-1104)."""
    name = name.lower()
    return name == '.env' or name.startswith('.env.') or name.endswith('.env')


def _get_dotenv_analyzer_class() -> type:
    """Lazy-load and return IniAnalyzer for dotenv-convention files.

    dotenv files are flat KEY=VALUE with no [section] header — IniAnalyzer
    already falls back to its section-less _parse_properties() path for
    exactly this shape, so no new analyzer class is needed.
    """
    from .analyzers.ini_analyzer import IniAnalyzer
    return IniAnalyzer


def _try_dotenv_detection(file_path: Path) -> Optional[type]:
    """Route dotenv-convention files to an analyzer so they become eligible
    for rule dispatch at all.

    Without this, .env/.env.local/secrets.env never get a registered
    extension analyzer (bare '.env' has an EMPTY pathlib suffix — '.env' IS
    the filename, not an extension — and '.env.local' etc. have the wrong
    one), so they were silently skipped by every directory scan and
    hard-errored on direct invocation. S001 already has dedicated
    .env-parsing logic (_check_env/_is_env_file) that was completely
    unreachable as a result (BACK-1104).
    """
    if _is_dotenv_filename(file_path.name):
        return _get_dotenv_analyzer_class()
    return None


def _try_conf_detection(path: str, file_path: Path, ext: str) -> Optional[type]:
    """Try to detect analyzer for .conf files (nginx vs INI)."""
    if ext != '.conf':
        return None

    if _is_nginx_path(file_path) or _is_nginx_content(path):
        return _get_nginx_analyzer_class()

    return None


# C++-only constructs, none of which are valid C. Their presence in a `.h`
# header means it is a C++ header, not a C one. Matched as a pragmatic
# substring/regex sniff (same spirit as _is_nginx_content) — a comment or string
# containing one of these is a rare, low-cost false positive; the alternative
# (routing every `.h` to the C grammar, BACK-421) hides C++ classes declared in
# headers, which is the overwhelmingly common real-world C++ layout.
_CPP_HEADER_MARKERS = (
    re.compile(r'\btemplate\s*<'),          # template<...>
    re.compile(r'\bnamespace\s+\w'),        # namespace Foo
    re.compile(r'\bnamespace\s*\{'),        # anonymous namespace
    re.compile(r'\bclass\s+\w'),            # class Foo  (not a C keyword)
    re.compile(r'\bpublic\s*:'),            # access specifiers
    re.compile(r'\bprivate\s*:'),
    re.compile(r'\bprotected\s*:'),
    re.compile(r'\bvirtual\b'),             # virtual methods
    re.compile(r'\boperator\b'),            # operator overloads
    re.compile(r'::'),                       # scope resolution
    re.compile(r'\bstd::'),                 # std namespace usage
    re.compile(r'\btypename\b'),
    re.compile(r'\bnullptr\b'),
    re.compile(r'extern\s+"C"'),            # C++ wrapping C — only legal in C++
)


def _is_cpp_header_content(path: str) -> bool:
    """Detect a C++ header (`.h`) by C++-only content markers.

    `.h` is ambiguous between C and C++; the extension table routes it to C,
    which hides header-declared C++ classes/templates/namespaces entirely
    (BACK-421). Sniff the file for constructs that are illegal in C, and if any
    are present route the header to the C++ grammar instead.
    """
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(8192)
    except (IOError, OSError):
        return False
    return any(marker.search(content) for marker in _CPP_HEADER_MARKERS)


def _try_c_header_detection(path: str, file_path: Path, ext: str) -> Optional[type]:
    """Route a `.h` header to the C++ analyzer when it holds C++-only constructs."""
    if ext != '.h':
        return None
    if _is_cpp_header_content(path):
        return _ANALYZER_REGISTRY.get('.cpp')
    return None


def _try_extension_lookup(ext: str) -> Optional[type]:
    """Try to find analyzer by file extension."""
    if ext and ext in _ANALYZER_REGISTRY:
        return _ANALYZER_REGISTRY.get(ext)
    return None


def _try_filename_lookup(file_path: Path) -> Optional[type]:
    """Try to find analyzer by filename (Dockerfile, Makefile, etc.)."""
    filename = file_path.name.lower()
    if filename in _ANALYZER_REGISTRY:
        return _ANALYZER_REGISTRY.get(filename)
    # Dockerfile variant naming (Dockerfile.dev, Dockerfile.prod, Dockerfile.test,
    # etc.) is a common real-world convention for multi-environment images —
    # match it against the plain 'dockerfile' registration too.
    if filename.startswith('dockerfile.') and 'dockerfile' in _ANALYZER_REGISTRY:
        return _ANALYZER_REGISTRY.get('dockerfile')
    return _ANALYZER_REGISTRY.get(file_extension(file_path)) if filename in CODE_FILE_NAMES else None


def _try_nginx_path_detection(file_path: Path) -> Optional[type]:
    """Try to detect nginx by path patterns."""
    if _is_nginx_path(file_path):
        return _get_nginx_analyzer_class()
    return None


def _try_shebang_lookup(path: str, ext: str) -> Optional[type]:
    """Try to detect analyzer from shebang line."""
    if not ext or ext not in _ANALYZER_REGISTRY:
        shebang_ext = _detect_shebang(path)
        if shebang_ext:
            return _ANALYZER_REGISTRY.get(shebang_ext)
    return None


def _try_fallback_lookup(ext: str, allow_fallback: bool, path: str) -> Optional[type]:
    """Try TreeSitter fallback for unknown extensions."""
    if allow_fallback and ext:
        fallback = _try_treesitter_fallback(ext)
        if fallback:
            logger.debug(f"Using tree-sitter fallback for {path}")
        return fallback
    return None


class NotAnalyzed(NamedTuple):
    """Why a file with a parser for its extension is still not analyzed (BACK-2902)."""

    label: str   # what a count of such files is called: "Helm chart template (3)"
    reason: str  # the clause a refusal of a direct read gives: "'deploy.yaml' is not analyzed: <reason>"


HELM_TEMPLATE = NotAnalyzed(
    'Helm chart template',
    "it is a Helm chart template (Go template text that 'helm template' renders, not YAML)")


def _in_helm_templates(file_path: Path) -> bool:
    """Helm's own definition of a template: a file under a ``templates/`` directory whose parent
    holds ``Chart.yaml`` (a subchart's ``charts/NAME/templates/`` too). Layout only, never the
    file's content, so a broken plain YAML file still fails as broken (plan rule 12)."""
    return any(parent.name == 'templates' and os.path.isfile(parent.parent / 'Chart.yaml')
               for parent in file_path.parents)


def not_analyzed(path: str) -> Optional[NotAnalyzed]:
    """The reason reveal deliberately reads no analyzer for *path*, or None.

    get_analyzer answers None for such a file, so every walk skips it through its existing
    no-analyzer path; a disclosure or refusal that wants to say why asks this.
    """
    return HELM_TEMPLATE if _in_helm_templates(Path(path)) else None


def get_analyzer(path: str, allow_fallback: bool = True) -> Optional[type]:
    """Get analyzer class for a file path.

    Args:
        path: File path
        allow_fallback: Enable TreeSitter fallback for unknown extensions

    Returns:
        Analyzer class or None if not found
    """
    discover_plugins()
    if not_analyzed(path):
        return None  # a Helm chart template: skipped and disclosed with its reason (BACK-2902)
    file_path = Path(path)
    ext = file_path.suffix.lower()

    # Try detection strategies in order
    strategies = [
        lambda: _try_dotenv_detection(file_path),
        lambda: _try_conf_detection(path, file_path, ext),
        lambda: _try_c_header_detection(path, file_path, ext),
        lambda: _try_extension_lookup(ext),
        lambda: _try_filename_lookup(file_path),
        lambda: _try_nginx_path_detection(file_path),
        lambda: _try_shebang_lookup(path, ext),
        lambda: _try_fallback_lookup(ext, allow_fallback, path),
    ]

    for strategy in strategies:
        result = strategy()
        if result:
            return result

    return None


def _detect_shebang(path: str) -> Optional[str]:
    """Detect file type from shebang line.

    Args:
        path: File path

    Returns:
        Extension to use (e.g., '.py', '.sh') or None
    """
    try:
        with open(path, 'rb') as f:
            first_line = f.readline()

        # Decode with error handling
        try:
            shebang = first_line.decode('utf-8', errors='ignore').strip()
        except (UnicodeDecodeError, AttributeError):
            # UnicodeDecodeError: decode failed despite errors='ignore'
            # AttributeError: first_line is None or invalid
            return None

        if not shebang.startswith('#!'):
            return None

        # Map shebangs to extensions
        shebang_lower = shebang.lower()

        # Python
        if 'python' in shebang_lower:
            return '.py'

        # Shell scripts (bash, sh, zsh)
        if any(shell in shebang_lower for shell in ['bash', '/sh', 'zsh']):
            return '.sh'

        return None

    except (IOError, OSError):
        return None


def _guess_treesitter_language(ext: str) -> Optional[str]:
    """Map file extension to TreeSitter language name.

    Args:
        ext: File extension (e.g., '.cpp', '.java')

    Returns:
        TreeSitter language name or None
    """
    return TREESITTER_EXTENSION_MAP.get(ext.lower())


def _try_treesitter_fallback(ext: str) -> Optional[type]:
    """Try to create a dynamic TreeSitter analyzer for unknown extension.

    Args:
        ext: File extension

    Returns:
        Dynamic analyzer class or None if TreeSitter doesn't support it
    """
    from .core import suppress_treesitter_warnings

    # Suppress tree-sitter deprecation warnings (centralized in core module)
    suppress_treesitter_warnings()

    language = _guess_treesitter_language(ext)
    if not language:
        return None

    from .core.treesitter_parse import has_grammar
    if not has_grammar(language):
        logger.debug(f"Tree-sitter fallback unavailable for {ext}: no grammar for {language!r}")
        return None

    # Import TreeSitterAnalyzer dynamically to avoid circular import
    from .treesitter import TreeSitterAnalyzer
    from .analyzers._fallback_names import FALLBACK_NAMES

    # Create dynamic analyzer class
    class_name = f'Dynamic{language.title().replace("_", "")}Analyzer'
    dynamic_class = type(
        class_name,
        (FALLBACK_NAMES[language], TreeSitterAnalyzer) if language in FALLBACK_NAMES else (TreeSitterAnalyzer,),
        {
            'language': language,
            'type_name': language.replace('_', ' ').title(),
            'is_fallback': True,
            'fallback_language': language,
            'fallback_quality': 'basic',  # generic tree-sitter outline; see FALLBACK_SUPPORT_NOTE
            'CATEGORY': 'code',
        }
    )

    # Log fallback creation for transparency
    logger.info(
        f"Created tree-sitter fallback analyzer for {ext} (language: {language}, quality: basic)"
    )

    return dynamic_class


def get_all_analyzers() -> Dict[str, Dict[str, Any]]:
    """Get all registered analyzers with metadata.

    Returns:
        Dict mapping extension to analyzer metadata
        e.g., {'.py': {'name': 'Python', 'icon': '', 'class': PythonAnalyzer,
                       'is_fallback': False}}
    """
    result = {}
    for ext, cls in _ANALYZER_REGISTRY.items():
        result[ext] = {
            'extension': ext,
            'name': getattr(cls, 'type_name', cls.__name__.replace('Analyzer', '')),
            'icon': getattr(cls, 'icon', ''),
            'class': cls,
            'category': getattr(cls, 'CATEGORY', 'code'),
            'is_fallback': getattr(cls, 'is_fallback', False),
            'fallback_quality': getattr(cls, 'fallback_quality', None),
            'fallback_language': getattr(cls, 'fallback_language', None),
            # BACK-583: non-None means this extension is registered by more
            # than one analyzer and real dispatch resolves it by content/path
            # sniffing — 'class' above is only the registry's last-registered
            # winner, not necessarily what a given file actually uses.
            'content_ambiguous': AMBIGUOUS_EXTENSIONS.get(ext),
        }
    return result


def get_analyzer_mapping() -> Dict[str, type]:
    """Get raw analyzer registry mapping.

    Returns:
        Dict mapping extension to analyzer class
        e.g., {'.py': PythonAnalyzer, '.rs': RustAnalyzer}
    """
    return _ANALYZER_REGISTRY.copy()


def get_analyzer_for_extension(ext: str) -> Optional[type]:
    """Look up the registered analyzer class for one extension, or None.

    Single-entry counterpart to get_analyzer_mapping() — for callers that
    only need one extension, this skips copying the entire registry.
    """
    return _ANALYZER_REGISTRY.get(ext.lower())


def language_for_extension(ext: str) -> Optional[str]:
    """Return the canonical tree-sitter language slug for *ext*, or None.

    Single source of truth for "what language is this extension" — used by
    BACK-431 Issue B to derive the coarser per-consumer views (call-graph
    family, non-Python-language display name, etc.) that used to be
    hand-maintained parallel extension tables. Prefers the dedicated
    analyzer's `language` class attribute (set on every TreeSitterAnalyzer
    subclass, e.g. 'csharp', 'typescript', 'tsx') when one is registered;
    falls back to TREESITTER_EXTENSION_MAP for extensions handled only via
    dynamic tree-sitter fallback (no dedicated analyzer file).

    Args:
        ext: File extension including the leading dot (e.g. '.rs', '.CS')

    Returns:
        Language slug (e.g. 'rust', 'c_sharp') or None if unknown to reveal
    """
    ext = ext.lower()
    cls = _ANALYZER_REGISTRY.get(ext)
    lang = getattr(cls, 'language', None) if cls is not None else None
    return lang or TREESITTER_EXTENSION_MAP.get(ext)


def language_word(analyzer: Any) -> str:
    """The word for the language *analyzer* read its file as: the one ``help://languages/WORD`` accepts (``hcl`` for
    ``.tf``, ``proto``, ``tsx``). The analyzer says it, not the extension: a ``.h`` may be C++. A format that is no
    language is its name when that is one word (``csv``, ``nginx``), else the file's extension (``docx``)."""
    language = getattr(analyzer, 'language', None)
    if language:
        return str(language)
    name = str(getattr(analyzer, 'type_name', '') or '').lower()
    return name if name and ' ' not in name else file_extension(analyzer.path).lstrip('.').lower() or name


def extensions_for_languages(*languages: str) -> FrozenSet[str]:
    """Every extension that language_for_extension() resolves to one of *languages*.

    The inverse view, for consumers that support a set of languages and need the
    extensions to scan or match. Deriving instead of listing means a newly
    registered extension reaches every consumer at once: hand-kept lists in
    surface/contracts/M104/B005 each missed `.mts`/`.cts` when those were
    registered (BACK-1403, BACK-1255). Reads the registry as it stands, which is
    complete whenever any reveal module runs, because reveal/__init__.py imports
    every analyzer first; extensions registered later by plugins are not included.
    DECLARATION_ONLY_EXTENSIONS are left out: these consumers scan behavior.
    """
    wanted = set(languages)
    known = (set(_ANALYZER_REGISTRY) | set(TREESITTER_EXTENSION_MAP)) - DECLARATION_ONLY_EXTENSIONS
    return frozenset(ext for ext in known if language_for_extension(ext) in wanted)


# language_for_extension() slugs of the JavaScript/TypeScript family, which share
# one grammar family and so one scanner in surface/contracts/testability.
JS_TS_LANGUAGES = ('javascript', 'typescript', 'tsx')


def js_ts_grammar(ext: str) -> str:
    """tree-sitter grammar for a JS/TS-family file: 'typescript' or 'tsx'.

    Only TypeScript proper (.ts/.mts/.cts) needs the 'typescript' grammar, whose
    `<T>expr` type assertions 'tsx' cannot parse. JavaScript has no type
    assertions and often carries JSX even in plain .js, which only 'tsx' parses:
    on 2,314 real .js/.mjs/.cjs/.jsx files 'tsx' failed on 5 and 'typescript' on 8,
    and 'tsx' never failed on a file 'typescript' parsed cleanly (BACK-1255).
    """
    return 'typescript' if language_for_extension(ext) == 'typescript' else 'tsx'


def fallback_languages() -> Dict[str, str]:
    """Extensions served only by a dynamic tree-sitter fallback: {ext: grammar}.

    Exactly what get_analyzer() routes through _try_treesitter_fallback — no
    dedicated (non-fallback) analyzer is registered, the extension is in
    TREESITTER_EXTENSION_MAP, and the installed language pack has the grammar.
    The single source for every "supported via fallback" listing: a curated list
    in cli/languages.py once advertised Julia, Perl, Nim and seven more that
    reveal could not open at all (BACK-1255).
    """
    from .core import suppress_treesitter_warnings
    from .core.treesitter_parse import has_grammar
    suppress_treesitter_warnings()
    result = {}
    for ext, grammar in TREESITTER_EXTENSION_MAP.items():
        cls = _ANALYZER_REGISTRY.get(ext)
        if cls is not None and not getattr(cls, 'is_fallback', False):
            continue
        if not has_grammar(grammar):
            logger.debug("tree-sitter grammar %s unavailable for %s", grammar, ext)
            continue
        result[ext] = grammar
    return result


# Coarse per-language display name, layered on top of language_for_extension()
# for consumers that want a human-readable label rather than the tree-sitter
# slug (e.g. 'csharp' -> 'C#'). Deliberately covers only languages that need
# a name distinct from their capitalized slug — Title-casing the slug is the
# fallback for everything else (see display_name_for_extension()).
LANGUAGE_DISPLAY_NAMES: Dict[str, str] = {
    'javascript': 'JavaScript', 'typescript': 'TypeScript', 'tsx': 'TypeScript',
    'csharp': 'C#', 'cpp': 'C++', 'objc': 'Objective-C',
    'php': 'PHP', 'gdscript': 'GDScript', 'sql': 'SQL',
    'yaml': 'YAML', 'json': 'JSON', 'toml': 'TOML', 'graphql': 'GraphQL',
    'powershell': 'PowerShell', 'bash': 'Shell', 'hcl': 'HCL',
    'proto': 'Protobuf', 'ocaml': 'OCaml',
}

# Same-language, different-desired-name overrides, keyed by *extension* rather
# than language slug — for the rare case where two extensions share one
# language (BACK-431 Issue B #5) but should display differently. `.tf`/`.hcl`
# is the only known instance: both resolve to language_for_extension == 'hcl',
# but Terraform files warrant their own label rather than the generic HCL one.
EXTENSION_DISPLAY_OVERRIDES: Dict[str, str] = {
    '.tf': 'Terraform',
}


def display_name_for_extension(ext: str) -> str:
    """Return a human-readable language name for *ext*, or '' if unknown.

    Layers EXTENSION_DISPLAY_OVERRIDES and LANGUAGE_DISPLAY_NAMES over
    language_for_extension() so consumers needing a coarse display label
    (e.g. "Objective-C" for both .m and .mm) don't each hand-maintain their
    own extension→name table.
    """
    ext = ext.lower()
    if ext in EXTENSION_DISPLAY_OVERRIDES:
        return EXTENSION_DISPLAY_OVERRIDES[ext]
    lang = language_for_extension(ext)
    if not lang:
        return ''
    return LANGUAGE_DISPLAY_NAMES.get(lang, lang.capitalize())


def language_extensions(word: str) -> list:
    """Every extension, without its dot, of the language *word* names: by an extension reveal reads (``ts``, ``mts``), by
    its display name (``TypeScript``, ``C#``) or by its grammar's (``csharp``, ``bash``), in any case; empty when it
    names none. ``--type LANGUAGE`` on a directory reads it (BACK-3432: a hand table knew 21 words)."""
    analyzers = get_all_analyzers()
    names = {ext: display_name_for_extension(ext) or (analyzers[ext]['name'] if ext in analyzers else '')
             for ext in {*analyzers, *fallback_languages()} if ext.startswith('.')}
    wanted = word.lower().lstrip('.')
    if f'.{wanted}' in names:
        named = {names[f'.{wanted}']}
    else:
        named = ({name for name in names.values() if name.lower() == wanted}
                 or {name for ext, name in names.items() if language_for_extension(ext) == wanted})
    return sorted(ext[1:] for ext, name in names.items() if name in named)


def names_element_kind(word: str) -> bool:
    """Whether *word* is the singular or the plural (``category_spellings``) of a category of elements an analyzer emits: a common one
    (``functions``) or one an analyzer declares (``DECLARATION_CATEGORIES``, ``KINDS``). A category that no
    one declares is known only by the elements that have it, so an analyzer whose category is also an extension declares it
    (``test_a_kind_word_is_a_kind_before_it_is_a_language``)."""
    from .structure import _CATEGORY_MAP
    from .utils.formatting import category_spellings
    kinds = set(_CATEGORY_MAP)
    for analyzer in get_analyzer_mapping().values():
        kinds.update(getattr(analyzer, 'DECLARATION_CATEGORIES', ()), getattr(analyzer, 'KINDS', ()))
    return not kinds.isdisjoint(category_spellings(word))


def _drop_extension_caches() -> None:
    """Forget the cached extension sets: the registry they are derived from changed."""
    get_code_extensions.cache_clear()
    get_markdown_extensions.cache_clear()


@functools.lru_cache(maxsize=None)
def get_code_extensions() -> FrozenSet[str]:
    """Return all extensions that represent code files.

    Combines extensions from explicitly registered 'code'-category analyzers
    with all keys in TREESITTER_EXTENSION_MAP (those are always programming
    languages). Must be called after analyzers have been imported — in normal
    usage this is guaranteed because reveal's adapter layer imports analyzers
    before any path-scanning function runs.

    Plugin discovery runs here too, before the first answer (it is a no-op after the first
    call in a process): ``ast://`` asks for this set before it analyses a file, and
    ``get_analyzer`` was the only thing that discovered plugins, so a plugin's extension was
    missing from the walk (BACK-2120). Registrations after that drop the cached set.

    Returns:
        Frozenset of lowercase extensions (e.g. {'.py', '.rs', '.zig', ...})
    """
    discover_plugins()
    explicit = frozenset(
        ext for ext, cls in _ANALYZER_REGISTRY.items()
        if getattr(cls, 'CATEGORY', 'code') == 'code'
    )
    treesitter = frozenset(TREESITTER_EXTENSION_MAP.keys())
    return (explicit | treesitter) - DECLARATION_ONLY_EXTENSIONS


@functools.lru_cache(maxsize=None)
def get_markdown_extensions() -> FrozenSet[str]:
    """Return the extensions registered to the Markdown analyzer.

    Single source of truth for the strict {'.md', '.markdown'} check
    duplicated across checks.py, rules/coverage.py, cli/introspection.py,
    adapters/markdown/files.py, and cli/routing/file.py (BACK-953). Filtering
    by CATEGORY == 'doc' alone is not enough — html.py's HTMLAnalyzer is also
    'doc' — so this additionally matches on type_name, which register()
    derives from the analyzer's own `name=` argument ('Markdown').

    Discovers plugins first and follows registrations, like get_code_extensions (BACK-2120).

    Returns:
        Frozenset of lowercase extensions (e.g. {'.md', '.markdown'})
    """
    discover_plugins()
    return frozenset(
        ext for ext, cls in _ANALYZER_REGISTRY.items()
        if getattr(cls, 'CATEGORY', 'code') == 'doc'
        and getattr(cls, 'type_name', '') == 'Markdown'
    )
