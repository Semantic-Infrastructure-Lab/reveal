"""Per-language conventions: what each language treats as builtin, a test file, an entry point or stdlib.

Reveal's syntactic layer is language-neutral (one node taxonomy, one extension
router). What is NOT neutral is *convention* knowledge -- which functions a
runtime or test runner invokes without a call expression, which callee names
are builtins, what a test looks like. That knowledge used to live as
``== 'python'`` branches and module-level sets scattered across adapters
(BACK-1272 review, Part 2 P1-P5). This module is its single home: adapters ask
``conventions_for(family)`` instead of branching on a language name.

Keyed by the coarse *family* slug that ``calls://`` already uses (``python``,
``js`` for JS/TS/TSX, ``c`` for C/C++, ...), because conventions are shared
across a family's dialects. An unregistered family gets the EMPTY profile, so
"no conventions known" reads as "exclude nothing", never as Python's rules.

Fields exist only where an adapter consumes them today. Doc-comment style is
deliberately not stubbed in yet.
"""

import builtins as _builtins_module
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, FrozenSet, List, Optional, Pattern, Tuple

from .registry import file_extension, language_for_extension

# Tree-sitter language slug -> coarse family, for scoping callee resolution and
# conventions to the caller's language (BACK-405). C/C++ share one family since
# headers (.h) are ambiguous between the two and target one symbol namespace.
# Extension->language identity is NOT re-declared here -- it is looked up from
# the registry (BACK-431 Issue B), so a new extension routed to an existing
# language is automatically in-family.
FAMILY_BY_LANGUAGE: Dict[str, str] = {
    'c': 'c', 'cpp': 'c',
    'python': 'python',
    'javascript': 'js', 'typescript': 'js', 'tsx': 'js',
    'go': 'go',
    'rust': 'rust',
    'java': 'java',
    'csharp': 'csharp',
    'ruby': 'ruby',
    'php': 'php',
    'kotlin': 'kotlin',
    'swift': 'swift',
    'scala': 'scala',
    'lua': 'lua',
    'dart': 'dart',
}

# All public names in the Python builtins module. Built at import time so it
# stays in sync with the running Python version.
PYTHON_BUILTINS: FrozenSet[str] = frozenset(
    name for name in dir(_builtins_module) if not name.startswith('_')
)


@dataclass(frozen=True)
class LanguageConventions:
    """What one language family treats as builtin, how it names test and entry-point files, and its stdlib."""

    family: str
    # Callee names that are language builtins; hidden from calls lists by default.
    # Scoped per family because the names collide with real methods elsewhere
    # (Python `map`/`filter` vs Scala/Ruby `.map`/`.filter`, BACK-748).
    builtins: FrozenSet[str] = frozenset()
    # What runs when a class is called: the member's name, the one tried first leading (Python `K()` runs
    # `K.__init__`). Empty where a constructor is named as its class (Java, C#, C++, Dart) or is the class body
    # (Scala), so the class's own name finds it (BACK-3235).
    constructors: Tuple[str, ...] = ()
    # The method a class is instantiated through, where that is a call of its own (Ruby `K.new`).
    instantiated_by: str = ''
    # Which calls without `new` instantiate a class: 'any' (`K()`, `module.K()`), 'scoped' (`K()`, `ns::K()`: C++,
    # where `x.K()` is a member), 'bare' (`K()` only: a JSX use of a class component; JS needs `new` for the rest)
    # or '' (never: Java, C#, PHP, Ruby).
    call_instantiates: str = 'any'
    # Language-global objects a call is qualified by (JS `Math.max`, `JSON.parse`): with no import or
    # project definition binding the qualifier, the call reaches no project function of that name, only
    # a member of a project class that shadows the global (BACK-2581). Unlike `builtins`, nothing is
    # hidden from a calls list; this only stops `Math.max` resolving to the project's one `max`.
    global_namespaces: FrozenSet[str] = frozenset()
    # Maps a raw (non-relative) import string to its stdlib package key, or None
    # when it is not stdlib. None here = no reliable stdlib rule for the language,
    # so nothing is claimed stdlib (BACK-1193: never fall back to Python's list).
    stdlib_key: Optional[Callable[[str], Optional[str]]] = None
    # Maps a raw (non-relative) import string to the third-party package it counts under in the
    # ?external table (BACK-2551). None = the dot rule (`module.split('.')[0]`: Python, JS). Each family
    # states its own because the spelling of a package differs (Go module path, Rust crate, Java group).
    package_key: Optional[Callable[[str], str]] = None
    # Basename patterns for test files (group 1 = the module under test).
    test_file_patterns: Tuple[Pattern[str], ...] = ()
    # Exact basenames that are test infrastructure though no pattern matches (`conftest.py`).
    test_file_names: FrozenSet[str] = frozenset()
    # Lowercase basenames a runtime/build tool starts from (pack's entry-point bonus,
    # BACK-1287), and files that only re-export (barrels), excluded from "core
    # abstractions" rankings in architecture://.
    entry_point_files: FrozenSet[str] = frozenset()
    reexport_files: FrozenSet[str] = frozenset()
    # The files of one package/module (Go, Java, Kotlin, C#, Scala; Swift per module) name each
    # other's declarations with no import statement, so an import-edge measure of "how much of this
    # directory talks to itself" is structurally ~0 there. Component cohesion is declined for the
    # family instead of printing that 0 (BACK-1428).
    same_package_visibility: bool = False

    def is_test_basename(self, name: str) -> bool:
        """True if file *name* is a test file by this family's own naming convention."""
        return name in self.test_file_names or any(p.match(name) for p in self.test_file_patterns)


# ECMAScript standard built-in objects plus the host globals a call is commonly qualified by
# (BACK-2581). A call `Math.max(a, b)` is the global's, never a project `max`.
JS_GLOBAL_NAMESPACES: FrozenSet[str] = frozenset({
    'Array', 'ArrayBuffer', 'Atomics', 'BigInt', 'Boolean', 'DataView', 'Date', 'Error', 'Function',
    'Intl', 'JSON', 'Map', 'Math', 'Number', 'Object', 'Promise', 'Proxy', 'Reflect', 'RegExp', 'Set',
    'String', 'Symbol', 'WeakMap', 'WeakRef', 'WeakSet', 'globalThis',
    'console', 'document', 'window', 'navigator', 'process', 'Buffer',
})


# JS/TS callees that return a function, keyed by the module they are imported from (last path segment without
# extension, or the whole package specifier): `const x = Fn(...)` then declares a function even when this file
# never calls `x`. three.js shader nodes (`Fn`, from TSLBase/TSLCore or `three/tsl`) are used from other files.
# Entries only ever add "this callee returns a function"; the same spelling from another module stays a value
# (BACK-2178).
JS_FUNCTION_FACTORIES: Dict[str, FrozenSet[str]] = {
    'Fn': frozenset({'TSLBase', 'TSLCore', 'three/tsl'}),
}

# --- stdlib classification (BACK-1275) --------------------------------------

# sys.stdlib_module_names is the live list (always present on the 3.11+ floor). The set below is
# what it can lack: modules removed in 3.11-3.13 (reveal analyses code written for older Pythons, so
# `import asyncore` must not turn third-party because reveal runs on 3.13+), `test`, and names that
# are not stdlib modules but never third-party packages. The result still varies with the running
# interpreter for modules ADDED after 3.11 (BACK-2483); it is the one list for rules I004/I008/B005,
# the resolver, and imports:// classification (`rules.imports.STDLIB_MODULES` is this set).
PYTHON_STDLIB: FrozenSet[str] = frozenset(sys.stdlib_module_names) | frozenset({
    'aifc', 'asynchat', 'asyncore', 'audioop', 'binhex', 'cgi', 'cgitb',
    'chunk', 'crypt', 'distutils', 'imghdr', 'imp', 'lib2to3', 'mailcap', 'msilib',
    'nis', 'nntplib', 'ossaudiodev', 'pipes', 'smtpd', 'sndhdr', 'spwd',
    'sunau', 'telnetlib', 'uu', 'xdrlib',
    'test',
    'typing_extensions', 'TYPE_CHECKING',
})

# Go's standard library is a closed set of top-level path elements. "First
# element has no dot" would also swallow dotless local module paths
# (`myapp/pkg`), so the closed list is used instead.
GO_STDLIB_ROOTS: FrozenSet[str] = frozenset({
    'archive', 'bufio', 'bytes', 'cmp', 'compress', 'container', 'context',
    'crypto', 'database', 'debug', 'embed', 'encoding', 'errors', 'expvar',
    'flag', 'fmt', 'go', 'hash', 'html', 'image', 'index', 'io', 'iter', 'log',
    'maps', 'math', 'mime', 'net', 'os', 'path', 'plugin', 'reflect', 'regexp',
    'runtime', 'slices', 'sort', 'strconv', 'strings', 'structs', 'sync',
    'syscall', 'testing', 'text', 'time', 'unicode', 'unique', 'unsafe', 'weak',
})

NODE_BUILTINS: FrozenSet[str] = frozenset({
    'assert', 'async_hooks', 'buffer', 'child_process', 'cluster', 'console',
    'constants', 'crypto', 'dgram', 'diagnostics_channel', 'dns', 'domain',
    'events', 'fs', 'http', 'http2', 'https', 'inspector', 'module', 'net',
    'os', 'path', 'perf_hooks', 'process', 'punycode', 'querystring',
    'readline', 'repl', 'stream', 'string_decoder', 'sys', 'timers', 'tls',
    'trace_events', 'tty', 'url', 'util', 'v8', 'vm', 'wasi', 'worker_threads',
    'zlib',
})


# C and C++ system headers: the C standard library, POSIX (plus the common
# Linux/BSD sys/ headers), and the C++ standard library (BACK-1427). An
# `#include <stdio.h>` read as a third-party package put libc at the top of
# every C repo's "unresolved packages" with "0 stdlib packages" beside it.
C_STDLIB_HEADERS: FrozenSet[str] = frozenset({
    # C11/C17/C23
    'assert', 'complex', 'ctype', 'errno', 'fenv', 'float', 'inttypes', 'iso646',
    'limits', 'locale', 'math', 'setjmp', 'signal', 'stdalign', 'stdarg',
    'stdatomic', 'stdbit', 'stdbool', 'stdckdint', 'stddef', 'stdint', 'stdio',
    'stdlib', 'stdnoreturn', 'string', 'tgmath', 'threads', 'time', 'uchar',
    'wchar', 'wctype',
    # POSIX
    'aio', 'arpa/inet', 'cpio', 'dirent', 'dlfcn', 'fcntl', 'fmtmsg', 'fnmatch',
    'ftw', 'glob', 'grp', 'iconv', 'langinfo', 'libgen', 'monetary', 'mqueue',
    'ndbm', 'net/if', 'netdb', 'netinet/in', 'netinet/tcp', 'nl_types', 'poll',
    'pthread', 'pwd', 'regex', 'sched', 'search', 'semaphore', 'spawn',
    'strings', 'sys/ipc', 'sys/mman', 'sys/msg', 'sys/resource', 'sys/select',
    'sys/sem', 'sys/shm', 'sys/socket', 'sys/stat', 'sys/statvfs', 'sys/time',
    'sys/times', 'sys/types', 'sys/uio', 'sys/un', 'sys/utsname', 'sys/wait',
    'syslog', 'tar', 'termios', 'ulimit', 'unistd', 'utime', 'utmpx', 'wordexp',
    # common non-POSIX system headers
    'sys/ioctl', 'sys/param', 'sys/file', 'sys/epoll', 'sys/event', 'sys/sysctl',
    'sys/prctl', 'sys/syscall', 'sys/eventfd', 'sys/timerfd', 'sys/inotify',
    'sys/queue', 'malloc', 'alloca', 'endian', 'execinfo', 'features', 'getopt',
    'err', 'sysexits', 'ifaddrs', 'netinet/ip', 'netinet/udp', 'linux/limits',
    # C++ standard library
    'algorithm', 'any', 'array', 'atomic', 'barrier', 'bit', 'bitset', 'cassert',
    'cctype', 'cerrno', 'cfenv', 'cfloat', 'charconv', 'chrono', 'cinttypes',
    'climits', 'clocale', 'cmath', 'codecvt', 'compare', 'complex', 'concepts',
    'condition_variable', 'coroutine', 'csetjmp', 'csignal', 'cstdarg', 'cstddef',
    'cstdint', 'cstdio', 'cstdlib', 'cstring', 'ctime', 'cuchar', 'cwchar',
    'cwctype', 'deque', 'exception', 'execution', 'expected', 'filesystem',
    'format', 'forward_list', 'fstream', 'functional', 'future',
    'initializer_list', 'iomanip', 'ios', 'iosfwd', 'iostream', 'istream',
    'iterator', 'latch', 'list', 'map', 'memory', 'memory_resource', 'mutex',
    'new', 'numbers', 'numeric', 'optional', 'ostream', 'print', 'queue',
    'random', 'ranges', 'ratio', 'scoped_allocator', 'set', 'shared_mutex',
    'source_location', 'span', 'spanstream', 'sstream', 'stack', 'stacktrace',
    'stdexcept', 'stop_token', 'streambuf', 'string_view', 'syncstream',
    'system_error', 'thread', 'tuple', 'type_traits', 'typeindex', 'typeinfo',
    'unordered_map', 'unordered_set', 'utility', 'valarray', 'variant', 'vector',
    'version',
})


# Modules the Swift toolchain and Apple's SDKs provide (BACK-1427). Names a popular package
# also uses (``Charts``, ``Crypto``, ``Logging``) stay out.
SWIFT_SYSTEM_MODULES: FrozenSet[str] = frozenset("""
    Swift Foundation FoundationEssentials FoundationNetworking FoundationXML Dispatch Darwin Glibc Musl ucrt
    WinSDK XCTest Testing os OSLog Observation Synchronization RegexBuilder Distributed ObjectiveC simd
    PackageDescription CompilerPluginSupport SwiftUI SwiftData UIKit AppKit Combine CoreData CoreFoundation
    CoreGraphics CoreImage CoreLocation CoreMedia CoreML AVFoundation AVKit WebKit MapKit StoreKit CloudKit
    UserNotifications Security Network CryptoKit CommonCrypto QuartzCore SpriteKit SceneKit Metal MetalKit
    Accelerate Vision WidgetKit
""".split())

# What ``require`` finds in a stock Ruby: its standard library and default gems (BACK-1427).
RUBY_STDLIB: FrozenSet[str] = frozenset("""
    English abbrev base64 benchmark bigdecimal bundler cgi continuation coverage csv date delegate
    did_you_mean digest drb enumerator erb etc expect fcntl fiber fiddle fileutils find forwardable
    getoptlong io ipaddr irb json kconv logger matrix mkmf monitor mutex_m net nkf objspace observer
    open-uri open3 openssl optionparser optparse ostruct pathname pp prettyprint prime pstore psych pty
    racc rdoc readline reline resolv resolv-replace rinda ripper rubygems securerandom set shellwords
    singleton socket stringio strscan syslog tempfile thread time timeout tmpdir tsort un
    unicode_normalize uri weakref win32ole yaml zlib
""".split())


def _swift_stdlib_key(module: str) -> Optional[str]:
    top = module.split('.')[0]
    return top if top in SWIFT_SYSTEM_MODULES else None


def _ruby_stdlib_key(module: str) -> Optional[str]:
    top = module.split('/')[0]
    return top if top in RUBY_STDLIB else None


def _python_stdlib_key(module: str) -> Optional[str]:
    top = module.split('.')[0]
    return top if top in PYTHON_STDLIB else None


def _go_stdlib_key(module: str) -> Optional[str]:
    return module if module.split('/')[0] in GO_STDLIB_ROOTS else None


def _rust_stdlib_key(module: str) -> Optional[str]:
    top = module.split('::')[0].strip()
    return top if top in {'std', 'core', 'alloc'} else None


# Hosts whose module paths carry an owner and a repository (`github.com/owner/repo`), and
# `golang.org/x/<name>`: three segments name the module. Every other dotted host (`go.uber.org/zap`,
# `google.golang.org/grpc`, `gopkg.in/yaml.v3`) names it in two.
_GO_THREE_SEGMENT_HOSTS = frozenset({'github.com', 'gitlab.com', 'bitbucket.org', 'golang.org'})


def _go_package_key(module: str) -> str:
    """Go module path of an import path: host rule, since go.mod requires are not read here."""
    parts = module.split('/')
    if '.' not in parts[0]:
        return parts[0]
    return '/'.join(parts[:3] if parts[0] in _GO_THREE_SEGMENT_HOSTS else parts[:2])


def _rust_package_key(module: str) -> str:
    """The crate: the first `::` segment (`serde::ser::Serialize` counts under `serde`)."""
    return module.split('::')[0].strip()


def _jvm_package_key(module: str) -> str:
    """Java/Kotlin/Scala: no manifest group is read, so the stated rule is the first two dotted
    segments (`com.google`, `org.junit`); a single-segment name stays whole."""
    return '.'.join(module.split('.')[:2])


def _prefix_stdlib_key(*roots: str) -> Callable[[str], Optional[str]]:
    """Dotted-namespace stdlib (Java `java.util.List`): key is the root segment."""
    def key(module: str) -> Optional[str]:
        top = module.split('.')[0]
        return top if top in roots else None
    return key


def _c_stdlib_key(module: str) -> Optional[str]:
    name = module[:-2] if module.endswith('.h') else module
    return name if name in C_STDLIB_HEADERS else None


def _node_stdlib_key(module: str) -> Optional[str]:
    if module.startswith('node:'):  # syntactic marker, no list needed
        return module[len('node:'):].split('/')[0]
    top = module.split('/')[0]
    return top if top in NODE_BUILTINS else None


EMPTY = LanguageConventions(family='')

_CONVENTIONS: Dict[str, LanguageConventions] = {
    c.family: c for c in (
        LanguageConventions(
            family='python',
            entry_point_files=frozenset({
                'main.py', 'app.py', 'server.py', 'index.py', 'cli.py', 'run.py',
                'wsgi.py', 'asgi.py', '__main__.py',
            }),
            reexport_files=frozenset({'__init__.py'}),
            stdlib_key=_python_stdlib_key,
            test_file_patterns=(re.compile(r'^test_(.+)\.py$'), re.compile(r'^(.+)_test\.py$')),
            test_file_names=frozenset({'conftest.py'}),
            builtins=PYTHON_BUILTINS,
            constructors=('__init__', '__new__'),
        ),
        LanguageConventions(
            family='js', stdlib_key=_node_stdlib_key, constructors=('constructor',), call_instantiates='bare',
            global_namespaces=JS_GLOBAL_NAMESPACES,
            entry_point_files=frozenset({
                'main.js', 'index.js', 'app.js', 'server.js',
                'main.ts', 'index.ts', 'app.ts', 'server.ts',
            }),
            reexport_files=frozenset({
                'index.js', 'index.jsx', 'index.mjs', 'index.ts', 'index.tsx',
            }),
            # Jest/Vitest/Mocha test titles are free text, so only the file name is a signal.
            test_file_patterns=(re.compile(r'^(.+)\.(?:test|spec)\.[cm]?[jt]sx?$'),),
        ),
        LanguageConventions(
            family='ruby', stdlib_key=_ruby_stdlib_key, constructors=('initialize',), instantiated_by='new',
            call_instantiates='',
            entry_point_files=frozenset({'main.rb', 'config.ru'}),
            test_file_patterns=(re.compile(r'^(.+)_(?:spec|test)\.rb$'),),
            test_file_names=frozenset({'spec_helper.rb'}),
        ),
        LanguageConventions(
            family='go', same_package_visibility=True,
            entry_point_files=frozenset({'main.go'}),
            reexport_files=frozenset({'doc.go'}),
            stdlib_key=_go_stdlib_key, package_key=_go_package_key,
            test_file_patterns=(re.compile(r'^(.+)_test\.go$'),),
        ),
        LanguageConventions(
            family='rust',
            package_key=_rust_package_key,
            entry_point_files=frozenset({'main.rs', 'lib.rs'}),
            reexport_files=frozenset({'mod.rs'}),
            stdlib_key=_rust_stdlib_key,
            test_file_patterns=(re.compile(r'^(.+)_tests\.rs$'),),
            test_file_names=frozenset({'tests.rs'}),
        ),
        LanguageConventions(
            family='c', call_instantiates='scoped',
            entry_point_files=frozenset({'main.c', 'main.cpp', 'main.cc'}),
            stdlib_key=_c_stdlib_key,
            # Any extension: the family is already chosen by extension via the
            # registry, and a re-listed set here missed .h++ (BACK-1255).
            test_file_patterns=(re.compile(r'^(.+)_tests\.[^.]+$'),),
        ),
        LanguageConventions(
            family='php', entry_point_files=frozenset({'index.php'}), constructors=('__construct',),
            call_instantiates='',
        ),
        LanguageConventions(
            family='swift', same_package_visibility=True, stdlib_key=_swift_stdlib_key, constructors=('init',),
            entry_point_files=frozenset({'main.swift'}),
        ),
        LanguageConventions(
            family='csharp', same_package_visibility=True, call_instantiates='',
            entry_point_files=frozenset({'program.cs', 'startup.cs'}),
            stdlib_key=_prefix_stdlib_key('System'),
        ),
        LanguageConventions(
            family='java', same_package_visibility=True, call_instantiates='',
            entry_point_files=frozenset({'main.java', 'app.java', 'application.java'}),
            stdlib_key=_prefix_stdlib_key('java', 'javax', 'jdk'), package_key=_jvm_package_key,
            test_file_patterns=(re.compile(r'^(.+?)Tests?\.java$'), re.compile(r'^Test(.+)\.java$')),
        ),
        LanguageConventions(
            family='kotlin', same_package_visibility=True, constructors=('constructor',),
            entry_point_files=frozenset({'main.kt', 'application.kt'}),
            stdlib_key=_prefix_stdlib_key('kotlin', 'java', 'javax'), package_key=_jvm_package_key,
            test_file_patterns=(re.compile(r'^(.+?)Tests?\.kts?$'), re.compile(r'^Test(.+)\.kts?$')),
        ),
        LanguageConventions(
            family='scala', same_package_visibility=True,
            stdlib_key=_prefix_stdlib_key('scala', 'java', 'javax'), package_key=_jvm_package_key,
        ),
    )
}

_ALL_BUILTIN_NAMES: FrozenSet[str] = frozenset().union(*(c.builtins for c in _CONVENTIONS.values()))


def conventions_for(family: str) -> LanguageConventions:
    """Conventions for a language family slug; the EMPTY profile if none registered."""
    return _CONVENTIONS.get(family, EMPTY)


def family_for_path(file_path: str) -> str:
    """Coarse language family for a file path, or '' if unknown."""
    lang = language_for_extension(file_extension(Path(file_path)))
    return FAMILY_BY_LANGUAGE.get(lang, '') if lang else ''


def conventions_for_path(file_path: str) -> LanguageConventions:
    """Conventions for the language of *file_path*."""
    return conventions_for(family_for_path(file_path))


def same_package_families() -> Tuple[str, ...]:
    """The family slugs whose files share declarations without importing them (``same_package_visibility``)."""
    return tuple(sorted(f for f, c in _CONVENTIONS.items() if c.same_package_visibility))


def is_builtin_call(callee: str, family: str) -> bool:
    """Whether a call written *callee* calls a builtin of the language *family*: the builtin's own name, or that name
    read from the ``builtins`` module. ``self.filter``, ``q.filter`` and ``re.compile`` call a member of their receiver,
    never the builtin of that name (BACK-3227, BACK-3234). The one rule for ``ast`` and ``calls`` alike."""
    return callee.removeprefix('builtins.') in conventions_for(family).builtins


def is_builtin_anywhere(name: str) -> bool:
    """True if *name* is a builtin in at least one registered family (cheap pre-filter)."""
    return name in _ALL_BUILTIN_NAMES


# Decorator, annotation and attribute syntax (BACK-1777). Analyzers keep each captured decorator as its
# source text, the documented `decorators` field: `@lru_cache(maxsize=1)`, C# `[HttpGet("{id}"), Authorize]`,
# PHP `#[Route("/x")]`, Rust `#[derive(Debug)]`. Every consumer that compares decorators by name reads that
# text through these functions, so the at-sign and the bracket spellings parse one way.
_DECORATOR_BRACKETS = (('#![', ']'), ('#[', ']'), ('[[', ']]'), ('[', ']'))  # the C++ pair before C#'s bracket
_GNU_ATTRIBUTE = re.compile(r'^__attribute(?:__)?\s*\(\((.*)\)\)$', re.DOTALL)
# A C# (`return:`, `assembly:`) or Kotlin (`field:`, `get:`) use-site target, or C++'s `using gnu:`; `::` is a path,
# not a target.
_ATTRIBUTE_TARGET = re.compile(r'^(?:using\s+)?[A-Za-z_]\w*\s*:(?!:)\s*')


def _unwrap_decorator(text: str) -> str:
    """*text* without its leading `@` or its `[...]`/`[[...]]`/`#[...]`/`#![...]`/`__attribute__((...))` wrapper."""
    text = text.strip()
    if text.startswith('@'):
        return text[1:].strip()
    for opener, closer in _DECORATOR_BRACKETS:
        if text.startswith(opener) and text.endswith(closer):
            return text[len(opener):-len(closer)].strip()
    gnu = _GNU_ATTRIBUTE.match(text)
    return gnu.group(1).strip() if gnu else text


def _split_top_level_commas(text: str) -> List[str]:
    """*text* split at commas outside brackets and string literals, each part stripped, empty parts dropped."""
    parts: List[str] = []
    depth, quote, start, i = 0, '', 0, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == '\\':
                i += 1
            elif ch == quote:
                quote = ''
        elif ch in '"\'':
            quote = ch
        elif ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth = max(depth - 1, 0)
        elif ch == ',' and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [part.strip() for part in parts if part.strip()]


def decorator_attributes(text: str) -> List[str]:
    """The attributes one captured decorator holds, as source text without the wrapper or a use-site target.

    `@lru_cache(maxsize=1)` -> `['lru_cache(maxsize=1)']`; `[HttpGet("{id}"), Authorize]` ->
    `['HttpGet("{id}")', 'Authorize']`; `#[derive(Debug, Clone)]` -> `['derive(Debug, Clone)']` (one attribute:
    the commas are inside its arguments); `[return: NotNull]` -> `['NotNull']`.
    """
    return [_ATTRIBUTE_TARGET.sub('', part, count=1)
            for part in _split_top_level_commas(_unwrap_decorator(text))]


def decorator_name(attribute: str) -> str:
    """Qualified name of one attribute from `decorator_attributes`: the text before its arguments, with `::` and
    `\\` read as `.` and a leading separator dropped (`\\Foo\\Route("/b")` -> `Foo.Route`, `tokio::test` ->
    `tokio.test`, `app.route('/x')` -> `app.route`)."""
    name = ''.join(attribute.split('(', 1)[0].split())
    return name.replace('::', '.').replace('\\', '.').strip('.')


def decorator_names(text: str) -> List[str]:
    """Bare (last-segment) names of the attributes in one captured decorator: `@app.route('/x')` -> `['route']`,
    `[HttpPost, Authorize(Roles = "a")]` -> `['HttpPost', 'Authorize']`, `#[tokio::test]` -> `['test']`."""
    return [decorator_name(attribute).rsplit('.', 1)[-1] for attribute in decorator_attributes(text)]
