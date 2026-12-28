"""Path utilities for directory traversal and file discovery.

Consolidates common patterns for searching up directory trees.
"""

import functools
import json
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import islice
from pathlib import Path, PurePath
from typing import (
    Any, BinaryIO, Callable, Collection, Dict, FrozenSet, Iterable, Iterator, Mapping, Optional, List, Sequence, Set, Tuple,
    Union,
)

from ..defaults import (
    SKIP_DIRECTORIES,
    AMBIGUOUS_SKIP_DIRECTORIES,
    TEST_DIR_NAMES,
    VENDOR_DIR_NAMES,
    VENV_DIR_NAMES,
    VENV_MARKERS,
    MINIFIED_FILENAME_RE,
    DisplayDefaults,
)
from ..reveal_types import FailureRecord, PathFailure, WarningEntry
from .causes import failure_cause
from .env_settings import env_on, env_text
from .posix import to_posix  # noqa: F401 -- the one path serializer, kept importable from here
from .request_cache import register_request_cache
from ..registry import _is_cpp_header_content, display_name_for_extension, file_extension, language_for_extension, LANGUAGE_DISPLAY_NAMES


def named_path_candidates(name: str, base_dir: Path, root: Path) -> List[Path]:
    """The existing paths a named target can mean: relative to the requested directory and
    relative to the scan root or cwd (spellings of one file collapse; two files stay two), or the
    absolute path itself. Shared by target lookup and pre-execution result typing."""
    named = Path(name).expanduser()
    found: List[Path] = []
    for candidate in ([named] if named.is_absolute() else [base_dir / named, root / named]):
        resolved = candidate.resolve()
        if resolved.exists() and resolved not in found:
            found.append(resolved)
    # A cwd-relative spelling must name something inside this scan; an unrelated cwd
    # file must not shadow the root-relative target (BACK-2642).
    cwd_named = named.resolve()
    if cwd_named.is_relative_to(root.resolve()) and cwd_named.exists() and cwd_named not in found:
        found.append(cwd_named)
    return found


def _language_for_path(fpath: Path) -> Optional[str]:
    """Like registry.language_for_extension, but content-sniffs `.h` for C++
    (BACK-421/630) instead of always resolving it to C."""
    ext = file_extension(fpath).lower()
    if ext == '.h' and _is_cpp_header_content(str(fpath)):
        return 'cpp'
    return language_for_extension(ext)


def display_name_for_path(fpath: Path) -> str:
    """The language label the scope census counts *fpath* under ('' if unknown):
    display_name_for_extension, with `.h` content-sniffed for C++ the same way.
    overview's text census labelled every `.h` C while its JSON scope said C++
    (BACK-1428)."""
    if fpath.suffix.lower() == '.h' and _language_for_path(fpath) == 'cpp':
        return LANGUAGE_DISPLAY_NAMES.get('cpp', 'C++')
    return display_name_for_extension(file_extension(fpath))

_SKIP_DIRS: frozenset = SKIP_DIRECTORIES
_AMBIGUOUS_SKIP_DIRS: frozenset = AMBIGUOUS_SKIP_DIRECTORIES


def is_noise_dir(parent: Path, name: str) -> bool:
    """True if directory *name* under *parent* is VCS/cache/virtualenv/build noise.

    Unconditional names (SKIP_DIRECTORIES) always skip. Ambiguous names
    (AMBIGUOUS_SKIP_DIRECTORIES) are also ordinary package names (BACK-552: Elasticsearch's
    ``org.elasticsearch.env``, 297 `.java` files, was silently excluded by bare-name match
    alone), so they skip only on evidence:

    - ``env``/``venv`` skip when they are a virtualenv (``VENV_MARKERS``). A source
      package with its code in subdirectories (vscode's ``platform/env/common/``) used to be
      dropped by the old test, "no code file directly inside" (BACK-1582).
    - ``build``/``dist`` have no such marker, so they skip unless a source-code file sits
      directly inside (setuptools' ``build/`` holds ``lib/``/``bdist.*/``, not source).

    Failed inspection does not establish noise: leave the directory eligible for
    ordinary descent, which can recover or disclose the traversal failure. This
    includes a missing directory from a stale walk entry.

    ``*.egg-info`` (setuptools metadata) is noise wherever it sits (BACK-093).

    Cheap: a few ``stat`` calls or one ``os.scandir`` per ambiguous name, never a sub-walk.
    """
    if name in _SKIP_DIRS or name.endswith('.egg-info'):
        return True
    if name not in _AMBIGUOUS_SKIP_DIRS:
        return False
    directory = parent / name
    if name in VENV_DIR_NAMES:
        return any(os.path.exists(directory / marker) for marker in VENV_MARKERS)
    from ..registry import get_code_extensions
    code_exts = get_code_extensions()
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_file() and file_extension(Path(entry.name)).lower() in code_exts:
                    return False
    except OSError:
        return False
    return True


def is_test_dir(name: str) -> bool:
    """True if directory *name* is exactly a conventional test/spec
    directory name (BACK-1199) — the shared classifier that replaces three
    independent, drifting copies of this check (surface.py, hotspots.py,
    rules/maintainability/M102.py).

    Exact-match (case-insensitive, BACK-1252) against ``TEST_DIR_NAMES``
    deliberately, not a prefix match — a prefix match on ``test`` also
    matches real package names like ``testpkg``. Case-insensitive because
    Swift Package Manager's canonical test directory is capitalized
    (``Tests/``), not lowercase like every other ecosystem's convention
    this set already covers — confirmed live: `is_test_dir('Tests')` was
    `False` before this fix, silently exempting Swift's entire test tree
    from every provenance and surface consumer of this function. Project-scoped
    file-role consumers use TestLayout for this convention plus explicitly
    configured nonstandard test/support paths.
    """
    return name.lower() in TEST_DIR_NAMES


# BACK-1251: extensions where a bare TEST_DIR_NAMES-stem match (e.g.
# `spec.md`) is more often a requirements/spec-driven-development document
# than a test -- `spec.md`/`spec.rst` under a docs-style directory
# (`openspec/feature-x/spec.md`) is a real, non-corpus-specific convention.
# `test_`/`_test`-prefixed filenames are unaffected (those are unambiguous
# regardless of extension).
_DOC_EXTENSIONS_EXCLUDED_FROM_BARE_TEST_STEM = frozenset({'.md', '.rst', '.txt', '.adoc'})


# BACK-1252: languages whose PRIMARY test-class naming convention is a bare
# PascalCase Test/Tests suffix (JUnit/PHPUnit/XCTest/Kotlin test/NUnit),
# not the snake_case test_/_test the check below already covers. Gated by
# suffix, not applied blanket: a real (non-test) class/file ending in
# literal "Test"/"Tests" is rare enough in these languages' own idiom (and
# already reveal's precedent -- surface.py's _is_test_file used this exact
# shape for .java/.cs alone before this ticket widened + consolidated it
# here) that the false-positive risk is low, while the prior blanket miss
# (confirmed live: is_test_filename('UserTest') was False) meant every one
# of these languages' test files silently classified as first_party unless
# they *also* happened to sit under a TEST_DIR_NAMES-matching directory.
_PASCAL_TEST_SUFFIX_EXTENSIONS = frozenset({'.java', '.kt', '.kts', '.cs', '.swift', '.php'})


def is_test_path(path: Union[str, PurePath]) -> bool:
    """True if *path* is a test file: under a test directory, generic
    ``test_``/``_test``/``Test`` naming, or the file's own language convention
    (Go ``_test.go``, JS ``.spec.ts``, Ruby ``_spec.rb``, Rust ``tests.rs``, ...
    via the conventions profile, BACK-1277). The one shared answer to "is this
    a test?" for callers that see a whole path.

    A path spelled with Windows separators is read the same on POSIX, where
    ``PurePath`` splits on ``/`` only (a recorded Windows result read on a POSIX
    host; BACK-2103).
    """
    p = PurePath(str(path).replace('\\', '/'))
    return any(is_test_dir(part) for part in p.parts[:-1]) or is_test_file_name(p)


def in_test_scope(path: Path, root: Path) -> bool:
    """Whether *path*, found by walking *root*, is a test by the one shared rule (``is_test_path``).

    The path is judged from the root's own name down, so ``patches://tests`` (the root IS a test
    directory) scans everything under it while a repository root scans only its test-named
    directories and files, and the directories above the root never decide (a checkout that lives
    under a ``tests/`` directory is not all tests). BACK-1888, Phase 4 Q-P4-1.
    """
    try:
        return is_test_path(Path(root.name) / path.relative_to(root))
    except ValueError:
        return is_test_path(path)


@dataclass(frozen=True)
class TestLayout:
    """Lexical test classification within one selected project or disclosed fallback.

    Snapshot relocation changes only the observed spelling used for classification;
    it never resolves aliases or changes filesystem/import identities.
    """
    anchor: Path
    source: str
    include_anchor_name: bool = False
    observed_root: Optional[Path] = None
    logical_root: Optional[Path] = None
    additional_paths: Tuple[str, ...] = ()
    declaration: Optional[Tuple[str, str, str]] = None
    # is_test's answers by spelling: an import graph asks once per edge (BACK-3073). The policy is immutable.
    _answered: Dict[str, bool] = field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.additional_paths, tuple):
            raise ValueError('test_layout.additional_paths context must be an immutable tuple')
        object.__setattr__(self, 'additional_paths', self.normalize_additional_paths(list(self.additional_paths)))
        for path in (self.anchor, self.observed_root, self.logical_root):
            if path is not None and (not path.is_absolute() or '..' in path.parts):
                raise ValueError('test layout roots must be normalized absolute paths')
        if (self.observed_root is None) != (self.logical_root is None):
            raise ValueError('test layout relocation requires observed and logical roots')
        if self.logical_root is not None:
            self.logical_root.relative_to(self.anchor)

    @staticmethod
    def normalize_additional_paths(value: Any) -> Tuple[str, ...]:
        """Literal component selectors, never filesystem probes or expansions."""
        if not isinstance(value, list):
            raise ValueError('test_layout.additional_paths must be a list of relative paths')
        normalized = []
        for item in value:
            if not isinstance(item, str) or not item or '\x00' in item:
                raise ValueError('test_layout.additional_paths entries must be nonempty strings without NUL')
            spelling = item.replace('\\', '/')
            if spelling.startswith('/') or re.match(r'^[A-Za-z]:', spelling) or '..' in spelling.split('/'):
                raise ValueError('test_layout.additional_paths entries must be relative paths without parent traversal')
            path = '/'.join(part for part in spelling.split('/') if part and part != '.') or '.'
            if path not in normalized:
                normalized.append(path)
        return tuple(sorted(normalized))

    @classmethod
    def for_path(cls, path: Path, *, fallback_root: Optional[Path] = None,
                 root_override: Optional[Path] = None) -> 'TestLayout':
        """Use existing project discovery, or retain a markerless suite root's name.

        ``root_override`` must already have passed its request owner's validation.
        Project discovery runs once per context, never for each classified source.
        """
        root = resolve_project_root(path, root_override=root_override)
        if root is not None:
            return cls(root, 'explicit_root' if root_override is not None else 'project')
        fallback = fallback_root or path
        if not fallback.is_dir():
            fallback = fallback.parent
        return cls(fallback, 'scan_root_fallback', include_anchor_name=True)

    @property
    def identity(self) -> tuple:
        """Effective view identity; descriptive provenance does not split equal policies."""
        return ('project-test-layout-v1', self.anchor, self.include_anchor_name,
                self.additional_paths, self.observed_root, self.logical_root)

    def covers(self, path: Path) -> bool:
        """Whether *path* lies in this context, so ``is_test`` can classify it. A link can lead out of it (BACK-3156)."""
        return path.is_relative_to(self.observed_root or self.anchor)

    def is_test(self, path: Union[str, PurePath]) -> bool:
        key = str(path)
        if key not in self._answered:
            self._answered[key] = self._classify(path)
        return self._answered[key]

    def _classify(self, path: Union[str, PurePath]) -> bool:
        candidate = Path(to_posix(path))
        if not candidate.is_absolute() or '..' in candidate.parts:
            raise ValueError('test layout source must be a normalized absolute path')
        try:
            if self.observed_root is not None and self.logical_root is not None:
                candidate = self.logical_root / candidate.relative_to(self.observed_root)
            relative = candidate.relative_to(self.anchor)
        except ValueError as exc:
            raise ValueError('source is outside its test layout context') from exc
        if self.matches_additional(relative):
            return True
        if self.include_anchor_name:
            relative = Path(self.anchor.name) / relative
        return is_test_path(relative)

    def matches_additional(self, relative: Path) -> bool:
        return any(selector == '.' or relative.parts[:len(Path(selector).parts)] == Path(selector).parts
                   for selector in self.additional_paths)

    def relocate(self, *, observed_root: Path, logical_root: Path) -> 'TestLayout':
        return replace(self, observed_root=observed_root, logical_root=logical_root)

    def as_dict(self, base: Path) -> Dict[str, Any]:
        if self.observed_root is not None and self.logical_root is not None:
            base = self.logical_root / base.relative_to(self.observed_root)
        basis = ('scan-root name and relative paths; project boundary unknown'
                 if self.include_anchor_name else 'paths relative to the selected project')
        result = {'anchor': to_posix(os.path.relpath(self.anchor, base)), 'source': self.source,
                  'include_anchor_name': self.include_anchor_name, 'rule': 'is_test_path', 'basis': basis}
        if self.declaration is not None or self.additional_paths:
            layer, path, digest = self.declaration or ('internal', '', '')
            result.update(classifier_version='project-test-layout-v1',
                          additional_paths=list(self.additional_paths), whole_scope='.' in self.additional_paths,
                          declaration={'layer': layer, 'path': path, 'input_digest': digest},
                          effective_policy={'classifier_version': 'project-test-layout-v1',
                                            'anchor': result['anchor'],
                                            'include_anchor_name': self.include_anchor_name,
                                            'anchor_name': self.anchor.name if self.include_anchor_name else None,
                                            'additional_paths': sorted(self.additional_paths)})
            result['basis'] = basis + ('; conventional names plus declared additional paths'
                                       if '.' not in self.additional_paths else '; WHOLE SCOPE selected by explicit .')
        return result


def is_test_file_name(path: Union[str, PurePath]) -> bool:
    """The file-name half of :func:`is_test_path` (no directory check): generic
    ``test_``/``_test``/``Test`` naming plus the file's own language convention.
    Whole-path project classification belongs to TestLayout."""
    p = PurePath(path)
    return is_test_filename(p.stem, p.suffix) or is_test_basename_for_language(p.name)


def is_test_basename_for_language(name: str) -> bool:
    """File-name-only half of :func:`is_test_path` (no directory check): generic
    naming is NOT included -- this is just the language-specific convention."""
    from ..conventions import conventions_for_path
    return conventions_for_path(name).is_test_basename(name)


def is_test_filename(stem: str, suffix: str = '') -> bool:
    """True if *stem* (filename without extension) follows the generic,
    language-agnostic ``test_``/``_test`` naming convention, is a bare
    PascalCase ``Test``/``Tests`` suffix for a language where that's the
    primary convention (BACK-1252, gated by *suffix* — see
    ``_PASCAL_TEST_SUFFIX_EXTENSIONS``), or is itself one of the canonical
    test-directory names used as a bare filename (e.g. a top-level
    ``tests.py``) (BACK-1199).

    *suffix* (e.g. ``'.md'``, including the dot) both gates the PascalCase
    check above and narrows the bare TEST_DIR_NAMES-stem branch: a file
    literally named ``spec.md`` is commonly a requirements doc, not a test
    (BACK-1251) -- callers that don't pass *suffix* keep the original,
    unnarrowed snake_case-only behavior.

    Callers needing further per-language precision beyond what *suffix*
    gates here (e.g. Ruby's ``_spec`` suffix, Rust's ``_tests``/``tests.rs``)
    layer their own extension-specific checks on top of this — see
    ``adapters/surface.py::_is_test_file``.
    """
    if stem.startswith('test_') or stem.endswith('_test'):
        return True
    if suffix.lower() in _PASCAL_TEST_SUFFIX_EXTENSIONS and (
        stem.endswith('Test') or stem.endswith('Tests')
    ):
        return True
    if stem in TEST_DIR_NAMES:
        if suffix and suffix.lower() in _DOC_EXTENSIONS_EXCLUDED_FROM_BARE_TEST_STEM:
            return False
        return True
    return False


def is_vendor_dir(name: str) -> bool:
    """True if directory *name* is exactly a conventional vendored/
    third-party dependency directory name (BACK-1195).

    Exact-match against ``VENDOR_DIR_NAMES``, same shape as ``is_test_dir()``
    — a caller checks every component of a file's relative path (vendored
    trees are often nested, e.g. ``app/assets/vendor/``), not just the
    top-level directory.
    """
    return name in VENDOR_DIR_NAMES


def provenance_for_display_path(file_str: Optional[str], base_path: Path) -> Optional[str]:
    """classify_path_provenance() for a path that may be absolute or relative.

    Relativizes against *base_path* first so classification only sees the
    components under the scan root, never ancestor directories of the analyst's
    own filesystem — a checkout that happens to live under ~/src/vendor/ must
    not make every file in it 'vendor'.

    BACK-1258: promoted from adapters/hotspots.py::_provenance_for_file so
    ast:// and calls:// can attach the same tag hotspots:// and overview://
    already emit, rather than each re-deriving the relativization.
    """
    if not file_str:
        return None
    rel = Path(to_relative_display(file_str, base_path))
    return classify_path_provenance(rel.parts[:-1], rel.name)


def is_minified_filename(filename: str) -> bool:
    """True if *filename* (with extension) matches a conventional minified/
    bundled build-artifact suffix (BACK-1195, wishlist-3 addendum B3-4).

    Deliberately reveal-specific (``MINIFIED_FILENAME_RE``), not a port of
    GitHub Linguist's ruleset — see that constant's docstring for the measured
    rationale.

    BACK-1258: this was a case-sensitive ``endswith`` over five literal
    suffixes, which missed content-hashed build output (``app.min.1a2b3c.js``),
    ESM/CJS extensions, and any capitalization. Those all returned False, so a
    vendored bundle could rank #1 in hotspots tagged ``null`` while
    ``metrics --view provenance`` called the same file ``first_party``.
    """
    return bool(MINIFIED_FILENAME_RE.search(filename))


def is_minified_content(content: str) -> bool:
    """True if *content* looks minified/bundled whatever the file is called: big, with
    very long lines on average (BACK-1424; the filename test misses ``bundle.js``)."""
    size = len(content)
    if size < DisplayDefaults.MINIFIED_MIN_BYTES:
        return False
    return size / (content.count('\n') + 1) > DisplayDefaults.MINIFIED_AVG_LINE_CHARS


# BACK-1264: 'spec'/'specs' names two different things -- an RSpec test tree,
# and a directory of specification *documents* (openspec, OpenAPI, RFC-style
# design specs). For a code file the test reading is right. For a document it
# usually isn't: you cannot write an RSpec example in Markdown. BACK-1251
# already made this call for the *filename* (`spec.md` is a requirements doc,
# not a test) -- this is the same call for the *directory*.
_AMBIGUOUS_TEST_DIR_NAMES = frozenset({'spec', 'specs'})

# A repo-root `spec/` -- or one package level down, for monorepos
# (`packages/web/spec/`) -- really is the test tree, and a .md inside it really
# is test-support material. Deeper than that the name is being used in its
# specification sense. Measured on camaleon-cms: 205 documents tagged 'test',
# 204 of them under `openspec/changes/<x>/specs/<capability>/`, exactly 1 under
# the real `spec/` tree -- and this rule keeps that 1 correct.
_TEST_ROOT_MAX_DEPTH = 2

# ...and regardless of depth, a spec dir nested under a documentation tree is
# holding specification documents, not tests.
_DOC_TREE_DIR_NAMES = frozenset({
    'doc', 'docs', 'documentation', 'openspec', 'design', 'designs',
    'rfc', 'rfcs', 'adr', 'adrs', 'proposals', 'notes',
})


def _has_test_ancestor(parts: List[str], suffix: str) -> bool:
    """True if any directory component marks *parts* as living in a test tree.

    See _AMBIGUOUS_TEST_DIR_NAMES for why document files treat 'spec'/'specs'
    differently from code files.
    """
    for index, part in enumerate(parts):
        if not is_test_dir(part):
            continue
        is_ambiguous = (
            part.lower() in _AMBIGUOUS_TEST_DIR_NAMES
            and suffix.lower() in _DOC_EXTENSIONS_EXCLUDED_FROM_BARE_TEST_STEM
        )
        if is_ambiguous:
            under_doc_tree = any(
                p.lower() in _DOC_TREE_DIR_NAMES for p in parts[:index]
            )
            if under_doc_tree or index > _TEST_ROOT_MAX_DEPTH:
                continue
        return True
    return False


def classify_path_provenance(parts: Iterable[str], filename: str) -> str:
    """Classify a file as ``'test'`` / ``'vendor'`` / ``'minified'`` / ``'first_party'``
    from cheap, reliable path-only signals (BACK-1195) — no
    file content is read.

    *parts* is every directory component of the file's path relative to the
    scan root (checked against ``is_test_dir``/``is_vendor_dir`` so a nested
    vendored tree like ``app/assets/vendor/`` still classifies correctly);
    *filename* is the bare filename including extension.

    Checked in this priority order because a file can match more than one
    signal (e.g. a minified vendored bundle) and the caller needs one label:
    test-ness is the most actionable DD signal (BACK-1199's motivating case
    was spec/ files misreported as orphaned source), vendored code is the
    single largest distortion class in this ticket's live evidence, and a
    minified filename is the narrowest/rarest signal.

    Content-marker-based generated-file detection
    (``checks.py::_is_generated_file``) is intentionally not folded in here
    — it requires reading file content, which ranking adapters don't
    otherwise need to do for every file in a directory walk.
    """
    parts = list(parts)
    if _has_test_ancestor(parts, Path(filename).suffix) or is_test_filename(
        Path(filename).stem, Path(filename).suffix
    ):
        return 'test'
    if any(is_vendor_dir(p) for p in parts):
        return 'vendor'
    if is_minified_filename(filename):
        return 'minified'
    # Spelled out, never null: null would read as "not classified", and the provenance view, its
    # summary keys and every other answer must spell one tag one way (BACK-1776).
    return 'first_party'


# BACK-1238: content-marker vendoring signal, deliberately kept separate from
# classify_path_provenance() above rather than folded into it. That function
# is shared by hotspots:// and pack:// — ranking adapters that
# tag only the handful of entries they already select, on a signature that
# doesn't even require a real filesystem path. metrics --view provenance's full-population
# walk already opens every file path it visits (find_analyzable_files), so the extra read here is close to
# free for that one caller — see the ticket's scope note. Only
# adapters/stats/provenance.py calls this; the ranked callers stay path-only.
#
# A "bang comment" -- `/*!` or `//!` -- is a minifier-preservation convention
# (UglifyJS/Terser/cssnano strip normal comments but keep these) used almost
# exclusively by bundled third-party JS/CSS to keep a license banner alive
# through minification (moment.js, jQuery plugins). First-party application
# code has no reason to use it. Gated on a version-looking token in the same
# head so a stray `/*!` on unrelated first-party code doesn't false-positive.
_VENDOR_BANNER_RE = re.compile(r'/\*!|//!')
_VERSION_TOKEN_RE = re.compile(r'\bv?\d+\.\d+(\.\d+)?\b')


def looks_vendored_by_banner(file_path: Path, max_lines: int = 5) -> bool:
    """True if *file_path*'s first *max_lines* lines carry a minifier-
    preserved license-banner comment alongside a version token (BACK-1238) —
    e.g. ``/*! moment.js v2.29.4 ... */``.

    Reads at most *max_lines* lines, not the whole file — bounded cost for
    the provenance view's full-population walk. Any read failure (binary file,
    permissions, encoding) is treated as "no signal", not an error — this is
    an additive heuristic layered on top of classify_path_provenance()'s
    path-only result, not a required check.
    """
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            head = ''.join(islice(f, max_lines))
    except OSError:
        return False
    return bool(_VENDOR_BANNER_RE.search(head) and _VERSION_TOKEN_RE.search(head))


def _anchor_relative_file(file_path: Path, base_path: Path, resolved_base: Path) -> Path:
    """Absolute form of *file_path* for to_relative_display().

    A relative file path has two meanings. Results echo the user's spelling of
    the target (BACK-1366), so a scan of `tests/proj` reports
    `tests/proj/vendor/lib.py`, relative to the working directory. Other
    producers hand over paths already relative to the base (`vendor/lib.py`).
    Joining the first kind under the base doubled the target's own components,
    which then leaked into provenance (BACK-2487: every file under a target
    spelled `tests/...` was tagged 'test').

    The user's spelling starts with the relative base's own components, so the
    test is lexical. The only ambiguity, a base-relative path that repeats the
    base's name (`src/x.py` under `src`), is settled by which reading exists.
    """
    if file_path.is_absolute():
        return file_path
    joined = resolved_base / file_path
    base_parts = Path(os.path.normpath(base_path)).parts
    if base_path.is_absolute() or base_parts in ((), ('.',)):
        return joined
    if Path(os.path.normpath(file_path)).parts[:len(base_parts)] != base_parts:
        return joined
    spelled = file_path.absolute()
    # os.path.exists: inside a directory the user cannot search Path.exists raised (BACK-3015).
    if os.path.exists(joined) and not os.path.exists(spelled):
        return joined
    return spelled


def to_relative_display(file_str: Union[str, PurePath], base_path: Union[str, Path, None]) -> str:
    """Render `file_str` relative to `base_path` for display/JSON output,
    falling back to the original string when that's not possible.

    BACK-1194: `Path.relative_to()` is lexical, not filesystem-aware — if
    `base_path` is a relative path (e.g. the CLI target was given as
    `./src`, not `/abs/path/src`) while `file_str` arrives already
    absolute (as most file-walk sources do), a bare `relative_to()` raises
    ValueError and the caller's usual `except: return file_str` fallback
    silently lets the absolute path straight through — while a sibling
    section computed from an already-relative source stays relative,
    producing two path conventions mixed within one output object. Always
    resolve both sides to a common absolute form first so the comparison
    can actually succeed. Absolute paths in output leak the analyst's
    local filesystem layout/username into DD deliverables that get shared.

    Was duplicated as overview.py's `_relpath()` and inline in deps.py's
    `_analyse_imports()` (now `classify.package_table`) — same bug, same fix, now one shared helper.
    """
    if not base_path:
        return to_posix(file_str)
    try:
        resolved_base = Path(base_path).expanduser().resolve()
        resolved_file = _anchor_relative_file(Path(file_str).expanduser(), Path(base_path), resolved_base)
        resolved_file = resolved_file.resolve()
        rel = to_posix(resolved_file.relative_to(resolved_base))
        # A single-file target is its own base: "relative to itself" is '.',
        # which renders as '.:42' in locations (BACK-1488). Name the file.
        if rel == '.':
            try:
                if resolved_base.is_file():
                    return resolved_base.name
            except OSError:
                # Optional display prettification must not hide a root access failure.
                return rel
        return rel
    except ValueError:
        return to_posix(file_str)


def as_spelled(path: Union[str, PurePath], spelling: Union[str, PurePath]) -> str:
    """``path`` written the way the user wrote the target, ``spelling`` (BACK-1366).

    The user named a target as ``proj``, ``./src``, ``../lib``, ``~/x`` or an absolute
    path. An adapter that resolves it to reach the filesystem reports what it found in that
    form: ``spelling`` for the target itself, ``spelling/<rel>`` under it. That is how ast://
    and calls:// already answer; the ones that emitted ``str(resolved)`` leaked the host's
    layout, and their paths weren't ones the user could type.

    A relative spelling is relative to the cwd, so a path outside the target (a git root
    above it, a tests/ dir beside it) is written relative to the cwd too. With an absolute
    spelling, or across Windows drives, a path outside the target is returned as given,
    with POSIX separators. Call it on paths the answer found in the user's tree; a value
    that only looks like one (a home-dir data store) is not this helper's to rewrite.
    """
    spelled = to_posix(spelling).rstrip('/') or '/'
    try:
        base = Path(spelling).expanduser().resolve()
        found = Path(path).expanduser()
        found = (found if found.is_absolute() else Path.cwd() / found).resolve()
    except (OSError, RuntimeError):
        return to_posix(path)
    if found == base or base in found.parents:
        rel = found.relative_to(base).as_posix()
        if rel == '.':
            return spelled
        return rel if spelled in ('.', '') else f"{spelled}/{rel}"
    if not Path(spelling).expanduser().is_absolute():
        try:
            return Path(os.path.relpath(found, Path.cwd().resolve())).as_posix()
        except ValueError:  # another drive on Windows
            pass
    return to_posix(path)


def should_skip_file(relative_path: Union[str, PurePath], gitignore_patterns: List[str]) -> bool:
    """True if *relative_path* matches an ``--exclude`` / REVEAL_IGNORE pattern.

    Patterns are gitignore syntax (BACK-1576, ``utils.gitignore.PatternSet``): a bare name
    matches at any depth, a pattern with a slash is anchored at the root *relative_path*
    is relative to, and a file under a matched directory is matched. Callers asking about a
    directory pass a synthetic child (``rel / '_'``). Lives here, beside the walker that is its
    main caller: in cli/file_checker it closed a utils -> cli import cycle (BACK-2215).
    """
    from .gitignore import pattern_set
    return pattern_set(tuple(gitignore_patterns)).matches(to_posix(relative_path))


# Directories that must never be treated as a project root or scanned as if they
# were a project — the filesystem anchor, the OS temp dir, the user's home, and
# the classic shallow POSIX system dirs. Single source of truth: three separate
# hardcoded POSIX-only sets used to live in path_utils/I002/calls-index and each
# silently no-opped on Windows (temp = ``C:\\...\\Temp``, anchor = ``C:\\``) and
# macOS (temp = ``/var/folders/...``; ``/tmp`` -> ``/private/tmp`` under realpath).
_STATIC_UNSAFE_ROOTS = (
    '/', '/tmp', '/var', '/var/tmp', '/usr', '/usr/local',
    '/home', '/opt', '/etc', '/root', '/mnt',
)


def _unsafe_scan_roots() -> frozenset:
    """Realpath'd set of unsafe roots.

    ``tempfile.gettempdir()`` and ``Path.home()`` are read at call time so tests
    can monkeypatch them to simulate other platforms; the realpath work is
    memoized on those two values (BACK-1878: rebuilt 24x per file in stats://).
    """
    try:
        home = str(Path.home())
    except (OSError, RuntimeError, ValueError):
        home = None
    return _unsafe_scan_roots_for(tempfile.gettempdir(), home)


@functools.lru_cache(maxsize=8)
def _unsafe_scan_roots_for(temp_dir: str, home: Optional[str]) -> frozenset:
    roots = set()
    for base in (temp_dir, home):
        if base is None:
            continue
        try:
            roots.add(os.path.realpath(base))
        except (OSError, RuntimeError, ValueError):
            pass
    for p in _STATIC_UNSAFE_ROOTS:
        roots.add(os.path.realpath(p))
    return frozenset(roots)


def under_directory(directory: Path) -> Callable[[Path], bool]:
    """A test for "*path* is *directory* or inside it" with the same lexical answer as
    ``path.relative_to(directory)`` succeeding (case-insensitive where the OS is), prepared once
    for many paths: one string compare per path instead of building pathlib parents (on a
    17,800-file scan the pathlib form was the largest part of a focused build, BACK-2565)."""
    if not directory.parts:  # Path('.'): every relative path is below it, no absolute one
        return lambda path: not path.is_absolute()
    base = os.path.normcase(str(directory))
    prefix = base if base.endswith(os.sep) else base + os.sep

    def under(path: Path) -> bool:
        spelled = os.path.normcase(str(path))
        return spelled == base or spelled.startswith(prefix)
    return under


def relative_under(directory: Path) -> Callable[[Path], Optional[str]]:
    """``path.relative_to(directory).as_posix()``, or None where that raises, prepared once for
    many paths like :func:`under_directory` (a walk's per-entry ``relative_to`` was most of a
    17,800-file walk, BACK-2566)."""
    if not directory.parts:
        return lambda path: None if path.is_absolute() else path.as_posix()
    base = os.path.normcase(str(directory))
    prefix = base if base.endswith(os.sep) else base + os.sep

    def relative(path: Path) -> Optional[str]:
        raw = str(path)
        spelled = os.path.normcase(raw)
        if spelled == base:
            return '.'
        return to_posix(raw[len(prefix):]) if spelled.startswith(prefix) else None
    return relative


def is_unsafe_scan_root(path: Union[str, PurePath, None]) -> bool:
    """True if *path* is a filesystem/system/home root, platform-aware.

    Used to refuse treating a path as a project boundary (``find_project_root``)
    or scanning it as if it were a project (I002 circular-dep scan, calls
    widen-the-path hint) — guards against parsing thousands of unrelated files
    under ``/tmp``, ``$HOME``, or a drive root. Recognizes:

    - the filesystem *anchor* (``/`` on POSIX, ``C:\\`` on Windows);
    - the OS temp dir (``tempfile.gettempdir()``) and the user home dir, both
      realpath-normalized so macOS symlinks (``/tmp`` -> ``/private/tmp``) match;
    - the classic shallow POSIX system dirs (harmless no-ops on Windows).

    Accepts a ``str`` or ``PurePath``; ``None`` is not a root (False).
    """
    if path is None:
        return False
    real = os.path.realpath(str(path))
    if real == os.path.realpath(Path(real).anchor):
        return True
    return real in _unsafe_scan_roots()


def detect_non_python_language(path: Path) -> str:
    """Return the dominant non-Python code language, or '' for Python/non-code.

    Use the census's registry-backed code extensions and header language detection,
    so documentation and data formats cannot outvote source files. Display aliases
    such as TypeScript/TSX still contribute to one human-readable label.
    """
    files = (path,) if path.is_file() else _walk_code_files(path)
    counts: Dict[str, int] = {}
    for lang, entry in tally_files_by_language(files).items():
        if lang != 'python':
            label = _display_name_for_language(lang)
            counts[label] = counts.get(label, 0) + entry['count']
    return max(counts, key=counts.__getitem__) if counts else ''


@dataclass(frozen=True)
class LanguageCoverage:
    """How much of a directory a language-limited command can actually analyze.

    Commands like ``surface`` and ``contracts`` only understand a fixed set of
    languages (Python + TypeScript). When pointed at a tree whose dominant
    language is *not* in that set, they used to silently build their whole
    report from whatever handful of supported-language files happened to share
    the directory — e.g. ``surface`` on Kong (a 1,300-file Lua gateway with 15
    stray ``.py`` tooling scripts) confidently reported the surface of those 15
    scripts as if it were the project's. This census lets a command detect that
    case and warn (BACK-518).

    Attributes:
        total_code_files: Count of all code files in the tree (registry
            ``get_code_extensions()``; data/markup/config excluded so the ratio
            is meaningful).
        analyzed_files: Code files in a language the command supports.
        dominant_language: Display name of the tree's single most common code
            language ('' when there are no code files).
        dominant_count: File count of ``dominant_language``.
        dominant_supported: Whether the dominant language is one the command can
            analyze.
    """

    total_code_files: int
    analyzed_files: int
    dominant_language: str
    dominant_count: int
    dominant_supported: bool

    @property
    def should_warn(self) -> bool:
        """True when the results don't represent the codebase.

        Threshold-free by design: warn only when the tree's dominant language is
        one the command *cannot* analyze **and** the supported-language files it
        did analyze are outnumbered by that single dominant language. A repo
        whose majority language is supported never warns (so a genuine Python
        project with a few stray ``.lua`` files is silent — no false positives);
        only a repo built mostly in an unsupported language does.
        """
        return (
            self.total_code_files > 0
            and not self.dominant_supported
            and self.analyzed_files < self.dominant_count
        )

    def warning_line(self, command: str) -> str:
        """One-line coverage warning for the text renderer (empty if no warn)."""
        if not self.should_warn:
            return ''
        return (
            f"⚠ Analyzed {self.analyzed_files:,} of {self.total_code_files:,} "
            f"source files. Dominant language '{self.dominant_language}' "
            f"({self.dominant_count:,} files) is not supported by `{command}` "
            f"— the rest of the tree was not analyzed."
        )

    def to_scope_dict(self, command: str) -> Dict[str, Any]:
        """The `coverage` block surface/contracts embed in their JSON output.

        Single source of truth for that shape — surface.py and contracts.py
        used to each hand-build a byte-identical dict from this same data
        (BACK-890 / design doc BACK884_COVERAGE_CENSUS_UNIFICATION finding #1).
        """
        return {
            'total_code_files': self.total_code_files,
            'analyzed_files': self.analyzed_files,
            'dominant_language': self.dominant_language,
            'dominant_count': self.dominant_count,
            'dominant_supported': self.dominant_supported,
            'warning': self.warning_line(command),
        }


def _display_name_for_language(lang: str) -> str:
    """Human-readable label for a registry language key, falling back to a
    capitalized form for keys with no entry in ``LANGUAGE_DISPLAY_NAMES``."""
    return LANGUAGE_DISPLAY_NAMES.get(lang, lang.capitalize())


@dataclass(frozen=True)
class WalkPurpose:
    """Why a walk walks, which decides what it leaves out (BACK-1223).

    One predicate serves every walk; the purpose, not the call site, picks the skip causes.
    *noise* ``'all'`` prunes
    ``is_noise_dir`` directories; ``'reserved'`` prunes only names that are never source
    (``SKIP_DIRECTORIES``: ``.git``, ``.venv``, ``node_modules``, caches), keeping ``build/``
    or ``dist/`` whatever they hold. *honor_exclude* False is for
    project-wide evidence (M102's importers, I002's graph): narrowing the report with
    ``--exclude`` must not shrink the facts that judge it (BACK-1259). *hide_dot* hides dot
    files and dirs, as a reader's view of the tree does; *file_noise* hides editor/OS/
    bytecode droppings (``.DS_Store``, ``*.swp``, ``*.pyc``) a reader never wants listed.
    *soft_files*/*soft_dirs* are causes that tag rather than hide, for ``walk_with_causes``:
    a gitignored generated module is still a real import target (BACK-1487).
    """
    name: str
    noise: str = 'all'
    honor_exclude: bool = True
    hide_dot: bool = False
    file_noise: bool = False
    soft_files: FrozenSet[str] = frozenset()
    soft_dirs: FrozenSet[str] = frozenset()


ANALYSIS = WalkPurpose('analysis')
EVIDENCE = WalkPurpose('evidence', honor_exclude=False)
DOCS = WalkPurpose('docs', noise='reserved')
# Where an import can point (BACK-1580): analysis's files, plus gitignored and --exclude'd
# files tagged with that cause -- not graph nodes, still resolution targets. An --exclude'd
# directory is not walked; a gitignored one is (generated code lives there).
RESOLUTION = WalkPurpose('resolution', soft_files=frozenset({'gitignore', 'exclude'}),
                         soft_dirs=frozenset({'gitignore'}))
# What a reader sees of the tree -- so also what --grep searches and pack:// packs
# (BACK-1581): analysis's files, minus dot entries (as ls and rg) and file droppings.
DISPLAY = WalkPurpose('display', hide_dot=True, file_noise=True)

_DISPLAY_FILE_NOISE = re.compile(
    r'.*\.(pyc|pyo|pyd|egg|swp|swo|tmp)$|.*~$|\.DS_Store$|\.coverage(\..*)?$'
    r'|pip-log\.txt$|pip-delete-this-directory\.txt$|npm-debug\.log$|yarn-error\.log$')

OnHidden = Callable[[Path, bool, str], None]

# The hide causes a user can act on, in footer order. Noise and dot entries have no flag
# that shows them, so a hint would point at nothing (BACK-1224).
ACTIONABLE_HIDDEN_CAUSES = ('gitignore', 'exclude', 'reveal_ignore')
_HIDDEN_CAUSE_LABELS = {  # footer order
    'gitignore': ('.gitignore', ' (use --respect-gitignore off to show)'),
    'noise': ('default noise filters', ''),
    'exclude': ('--exclude', ''),
    'reveal_ignore': ('REVEAL_IGNORE / config ignore:', ''),
}


class HiddenTally(Counter[str]):
    """An ``on_hidden`` callback that counts the entries a walk left out, by actionable
    cause: what a tree or grep footer, or an engine's ``scope_hidden`` warning, reports.

    With a *focus* (the file or directory a request is about, inside a wider walk) it also
    keeps ``at_focus``: the hidden entries that are the focus, hold it, or lie under it."""

    def __init__(self, focus: Optional[Path] = None) -> None:
        super().__init__()
        self.focus = focus
        self.at_focus: Counter[str] = Counter()

    def __call__(self, path: Path, _is_dir: bool, cause: str) -> None:
        if cause not in ACTIONABLE_HIDDEN_CAUSES:
            return
        self[cause] += 1
        focus = self.focus
        if focus is not None and (path == focus or focus in path.parents or path in focus.parents):
            self.at_focus[cause] += 1


def hidden_entries_phrase(hidden: Mapping[str, int]) -> Optional[str]:
    """'N entries hidden by .gitignore (use --respect-gitignore off to show)' for a cause tally, or
    None when nothing was hidden. Only gitignore gets a hint: noise has no flag, and a user
    who typed --exclude or set REVEAL_IGNORE knows why those entries are missing. Dot
    entries are never named, since no flag shows them."""
    causes = [(hidden[c], label, hint) for c, (label, hint) in _HIDDEN_CAUSE_LABELS.items() if hidden.get(c)]
    if not causes:
        return None
    if len(causes) == 1:
        count, label, hint = causes[0]
        return f"{count} entries hidden by {label}{hint}"
    breakdown = '; '.join(f"{c} by {label}{hint}" for c, label, hint in causes)
    return f"{sum(c for c, _, _ in causes)} entries hidden ({breakdown})"


def hidden_entries_warning(hidden: Mapping[str, int], analyzed: int) -> Optional[WarningEntry]:
    """The ``scope_hidden`` warning for an analysis whose walk kept *analyzed* files and hid
    *hidden* (a :class:`HiddenTally`), or None. Only a walk that kept nothing to analyze
    says so: its empty answer would otherwise read as a clean zero (BACK-2065). A walk
    that kept files is the ordinary case of an ignored ``build/`` next to real source."""
    counts = {c: hidden[c] for c in ACTIONABLE_HIDDEN_CAUSES if hidden.get(c)}
    if analyzed or not counts:
        return None
    warning: WarningEntry = {
        'type': 'scope_hidden', 'count': sum(counts.values()), 'unit': 'entries',
        'causes': sorted(counts), 'hidden': counts,
        'message': f"No files left to analyze: {hidden_entries_phrase(counts)}",
    }
    if 'gitignore' in counts:
        warning['suggestion'] = '--respect-gitignore off'
    return warning


def failure_of(error: BaseException) -> PathFailure:
    """The ``PathFailure`` of ``error``, the one place an exception becomes a failure record.

    ``str(OSError)`` embeds the absolute filename (``[Errno 13] Permission denied: '/abs/dir'``), which
    leaked the host path through the cause text beside a path field that was spelled correctly. An
    ``OSError`` is therefore described by its class and ``strerror`` alone, with ``filename`` (and
    ``filename2``, which the same text carries) held only in ``path``. An OSError without ``strerror``
    keeps its message and any other exception ``Type: message``; neither names a path of its own.
    """
    if not isinstance(error, OSError):
        return PathFailure(None, failure_cause(error))
    filename = error.filename
    path = to_posix(os.fsdecode(filename)) if isinstance(filename, (str, bytes, os.PathLike)) else None
    return PathFailure(path, failure_cause(error))


def _failures_by_directory(failures: Sequence[PathFailure]) -> Tuple[Dict[str, set], List[str]]:
    """Causes per lost directory, one entry per directory however it was spelled, plus the causes with no directory.

    Two walks may spell one directory two ways ('./src/x' and its absolute path): one loss, shown as the request
    spelled it, a relative spelling winning over an absolute one (BACK-3026)."""
    by_directory: Dict[str, set] = {}
    unknown: List[str] = []
    spelled: Dict[str, str] = {}  # what a directory names -> the spelling shown
    for path, cause in failures:
        if path is None:
            unknown.append(cause)
            continue
        identity = os.path.normcase(os.path.abspath(path))
        shown_as = spelled.get(identity)
        if shown_as is None or (os.path.isabs(shown_as) and not os.path.isabs(path)):
            if shown_as is not None:
                by_directory[path] = by_directory.pop(shown_as)
            spelled[identity] = shown_as = path
        by_directory.setdefault(shown_as, set()).add(cause)
    return by_directory, unknown


def traversal_failed_warning(failures: Sequence[PathFailure],
                             base: Optional[Path] = None) -> Optional[WarningEntry]:
    """Unique identified directories, plus unlocated enumeration error events."""
    if not failures:
        return None
    by_directory, unknown = _failures_by_directory(failures)
    failures = [PathFailure(path, cause) for path, causes in by_directory.items() for cause in causes] + \
        [PathFailure(None, cause) for cause in unknown]
    paths = sorted(by_directory)
    shown = [to_relative_display(p, base) if base else to_posix(p) for p in paths[:5]]
    details = [f"{display} ({'; '.join(sorted(by_directory[path]))})"
               for display, path in zip(shown, paths[:5])]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    causes = sorted({cause for _, cause in failures})[:5]
    message = (f"{len(paths)} identified directory enumeration(s) failed; "
               f"missing file population is unknown: {', '.join(details)}{more}")
    if unknown:
        message += (f"; {len(unknown)} enumeration error event(s) had an unknown directory: "
                    f"{'; '.join(sorted(set(unknown))[:5])}")
    warning: WarningEntry = {
        'type': 'analysis_incomplete', 'count': len(paths), 'unit': 'directories',
        'directories': shown, 'causes': causes, 'message': message,
        'failures': failure_records({(path, cause) for path, cause in failures}, base),
    }
    if unknown:
        warning['unknown_directory_events'] = len(unknown)
    return warning


def _walk_code_files(
    path: Path,
    exclude_patterns: Optional[List[str]] = None,
    respect_gitignore: Optional[bool] = None,
    prune_noise: bool = True,
    *,
    purpose: Optional[WalkPurpose] = None,
    on_hidden: Optional[OnHidden] = None,
    on_error: Optional[Callable[[OSError], None]] = None,
) -> Iterator[Path]:
    """Yield every file under *path* that a walk for *purpose* keeps (default: analysis).

    The one walk over a user's target (BACK-1223): what git ignores, ``REVEAL_IGNORE`` /
    config ``ignore:``, and ``--exclude`` (passed in, or the CLI's active scope) are
    applied here, so a walker that moves onto it gets all of them. *prune_noise* False
    is the docs purpose: a docs walk wants a ``build/README.md`` that a code census skips
    (markdown://, BACK-1516), but not every README under ``node_modules/``.

    Does NOT blanket-skip dot-directories — only noise (``.git``, ``.venv``, caches, ...)
    excludes a directory. ``collect_files_to_check`` (``check``'s own walk) never applied a
    dot-dir filter either; before this the two walks silently disagreed on real source
    living under e.g. ``.fastlane/``/``.github/`` (BACK-1038).

    BACK-1042: *exclude_patterns* are opt-in patterns (``--exclude``).
    BACK-1386: what git ignores is skipped by default (utils/gitignore.py);
    *respect_gitignore* None follows the process switch (``--no-gitignore``),
    so every census agrees with the file sets the analyses actually walk.
    """
    if path.is_file():
        yield path
        return
    if purpose is None:
        purpose = ANALYSIS if prune_noise else DOCS
    for root, _, filenames in walk_tree(path, purpose, exclude_patterns=exclude_patterns,
                                        respect_gitignore=respect_gitignore,
                                        on_hidden=on_hidden, on_error=on_error):
        for fname in filenames:
            yield root / fname


def walk_tree(
    path: Path,
    purpose: WalkPurpose = ANALYSIS,
    *,
    exclude_patterns: Optional[List[str]] = None,
    respect_gitignore: Optional[bool] = None,
    on_hidden: Optional[OnHidden] = None,
    on_error: Optional[Callable[[OSError], None]] = None,
) -> Iterator[Tuple[Path, List[str], List[str]]]:
    """``os.walk`` over *path* with the purpose's skip rules applied: ``(dir, dirs, files)``.

    *on_error* receives directory enumeration errors; None retains os.walk defaults.
    Policy exclusions only reach *on_hidden*.
    *dirs* is the kept subdirectory list and may still be pruned by the caller.
    *on_hidden(path, is_dir, cause)* is called once per pruned directory (not for its
    subtree) and once per skipped file -- check's ``skipped_*`` counts and grep's and the
    tree's "N hidden" footers. Dirs and files are always in name order, so no answer depends
    on the filesystem's listing order (BACK-2652; about 0.12 us per file).
    """
    hidden = walk_filter(path, purpose, exclude_patterns, respect_gitignore)

    def kept(p: Path, is_dir: bool) -> bool:
        cause = hidden(p, is_dir)
        if cause is not None and on_hidden is not None:
            on_hidden(p, is_dir, cause)
        return cause is None

    for root, dirs, filenames in os.walk(str(path), onerror=on_error):
        root_path = Path(root)
        dirs[:] = [d for d in sorted(dirs) if kept(root_path / d, True)]
        yield root_path, dirs, [f for f in sorted(filenames) if kept(root_path / f, False)]


def walk_with_causes(
    path: Path,
    purpose: WalkPurpose,
    *,
    exclude_patterns: Optional[List[str]] = None,
    respect_gitignore: Optional[bool] = None,
    on_error: Optional[Callable[[OSError], None]] = None,
    on_hidden: Optional[OnHidden] = None,
    on_dir: Optional[Callable[[Path], None]] = None,
) -> Iterator[Tuple[Path, Optional[str]]]:
    """Every file a walk for *purpose* reaches, with the soft cause that would hide it from
    a plain walk (None when it would be kept): the resolution index needs gitignored and
    ``--exclude``'d files as import targets while leaving them out of the graph (BACK-1580).
    Directories with a cause in ``purpose.soft_dirs`` are still descended.
    ``on_error`` receives enumeration failures; None retains os.walk defaults.
    *on_hidden* sees what :func:`walk_tree` would hide, once per entry: a descended soft
    directory is reported and its contents are not reported again (BACK-2065). *on_dir* sees
    every directory entry the walk meets, empty and pruned (``build``, ``node_modules``) ones
    included: a directory is a resolution target that no file path names (BACK-2085).
    """
    if path.is_file():
        yield path, None
        return
    hidden = walk_filter(path, purpose, exclude_patterns, respect_gitignore)
    reported: Set[Path] = set()  # descended directories already reported hidden

    def judge(p: Path, is_dir: bool, quiet: bool) -> Optional[str]:
        cause = hidden(p, is_dir)
        if cause is not None and on_hidden is not None and not quiet:
            on_hidden(p, is_dir, cause)
        return cause

    for root, dirs, filenames in os.walk(str(path), onerror=on_error):
        root_path = Path(root)
        quiet = root_path in reported
        kept = []
        for d in sorted(dirs):  # path order on every platform, so a capped scan keeps the same files (BACK-2652)
            if on_dir is not None:
                on_dir(root_path / d)
            cause = judge(root_path / d, True, quiet)
            if cause in (None, *purpose.soft_dirs):
                kept.append(d)
                if cause is not None or quiet:
                    reported.add(root_path / d)
        dirs[:] = kept
        for fname in sorted(filenames):
            file_path = root_path / fname
            cause = judge(file_path, False, quiet)
            if cause is None or cause in purpose.soft_files:
                yield file_path, cause


def list_dir(
    directory: Path,
    hidden: Callable[[Path, bool], Optional[str]],
    on_hidden: Optional[OnHidden] = None,
    on_error: Optional[Callable[[OSError], None]] = None,
) -> Optional[List[Tuple[Path, bool]]]:
    """One level of *directory* as ``(path, is_dir)``, filtered by a ``walk_filter``
    predicate: the seam for walkers that recurse themselves (the tree view renders each
    directory's sorted children before descending, which a generator of ``os.walk`` triples
    can't give it). None when the directory can't be listed, and *on_error* receives the
    error, as the shared walker's does: an unreadable directory is not an empty one (BACK-3015).
    Symlinked directories count as directories, as ``Path.is_dir`` does.
    """
    try:
        with os.scandir(directory) as it:
            entries = list(it)
    except OSError as error:
        if on_error is not None:
            on_error(error)
        return None
    out = []
    for entry in entries:
        p = Path(entry.path)
        try:
            is_dir = entry.is_dir()
        except OSError:
            is_dir = False
        cause = hidden(p, is_dir)
        if cause is None:
            out.append((p, is_dir))
        elif on_hidden is not None:
            on_hidden(p, is_dir, cause)
    return out


def walk_filter(
    path: Path,
    purpose: WalkPurpose = ANALYSIS,
    exclude_patterns: Optional[List[str]] = None,
    respect_gitignore: Optional[bool] = None,
) -> Callable[[Path, bool], Optional[str]]:
    """The seam's skip rules as one predicate: why ``(p, is_dir)`` under *path* is left out
    of a walk for *purpose* (``'noise'``, ``'dot'``, ``'reveal_ignore'``, ``'gitignore'``,
    ``'exclude'``), or None. Noise is decided first, so a footer never tells the user that
    ``--no-gitignore`` would show a ``node_modules/``.
    """
    # BACK-1201: REVEAL_IGNORE / config.yaml 'ignore:' patterns were parsed
    # into RevealConfig but should_ignore() had zero callers anywhere --
    # wired in here (the BACK-887 single-source-of-truth walker) so every
    # consumer honors it at once. Applied unconditionally, unlike
    # exclude_patterns/respect_gitignore above: REVEAL_IGNORE is documented
    # as an always-on env var, not an opt-in flag. Reuses should_ignore()
    # itself (not a second glob-matching path) since it already relativizes
    # correctly against the discovered project root.
    from ..config import RevealConfig  # deferred: cli/config cycle
    from .exclusions import policy_path
    logical_root = policy_path(path)
    config = RevealConfig.get(start_path=logical_root)
    from .gitignore import gitignore_filter
    gi = gitignore_filter(path, respect_gitignore)
    skip_patterns = list(exclude_patterns or []) if purpose.honor_exclude else []
    from .exclusions import dir_is_excluded, path_is_excluded, scope_matcher
    all_noise = purpose.noise == 'all'
    # Matchers on the path relative to *path*: the root is resolved once, not every path.
    ignored_by_config = config.ignore_matcher(logical_root)
    in_scope = scope_matcher(path) if purpose.honor_exclude else None

    def by_shape(p: Path, is_dir: bool) -> Optional[str]:
        """What the name alone says: noise directories, dot entries, file droppings."""
        if is_dir and (p.name in _SKIP_DIRS or (all_noise and is_noise_dir(p.parent, p.name))):
            return 'noise'
        if purpose.hide_dot and p.name.startswith('.'):
            return 'dot'
        if purpose.file_noise and not is_dir and _DISPLAY_FILE_NOISE.match(p.name):
            return 'noise'
        return None

    def by_config(p: Path, rel: Optional[str], is_dir: bool) -> bool:
        if ignored_by_config is not None and rel is not None:
            return ignored_by_config(rel, is_dir)
        return config.should_ignore(policy_path(p), is_dir)

    def by_exclude(p: Path, rel: Optional[str], is_dir: bool) -> bool:
        if skip_patterns and should_skip_file(p.relative_to(path) / '_' if is_dir
                                              else p.relative_to(path), skip_patterns):
            return True
        if in_scope is None:
            return False
        if rel is not None:
            return in_scope(rel, is_dir)
        return dir_is_excluded(p) if is_dir else path_is_excluded(p)

    relative = relative_under(path)

    def hidden(p: Path, is_dir: bool) -> Optional[str]:
        cause = by_shape(p, is_dir)
        if cause is not None:
            return cause
        rel = relative(p)  # None: not under the walk root, so the per-path checks decide
        if by_config(p, rel, is_dir):
            return 'reveal_ignore'
        if gi is not None and gi.ignored(p, is_dir=is_dir):
            return 'gitignore'
        if purpose.honor_exclude and by_exclude(p, rel, is_dir):
            return 'exclude'
        return None

    return hidden


def request_hidden_cause(root: Path) -> Callable[[Path], Optional[str]]:
    """``'reveal_ignore'`` or ``'exclude'`` when this request hides the file at a path under *root*, else
    None, as the walk decides it: the file or any directory above it. For a path something found without
    walking to it (an import resolved on disk, BACK-2704)."""
    hidden = walk_filter(root, RESOLUTION, respect_gitignore=False)
    relative_to_root = relative_under(root)
    seen: Dict[Tuple[Path, bool], Optional[str]] = {}

    def judge(path: Path, is_dir: bool) -> Optional[str]:
        key = (path, is_dir)
        if key not in seen:
            cause = hidden(path, is_dir)
            seen[key] = cause if cause in ('reveal_ignore', 'exclude') else None
        return seen[key]

    answered: Dict[Path, Optional[str]] = {}

    def cause_of(path: Path) -> Optional[str]:
        # Asked once per import edge: 660,000 times for a few thousand files on a large tree (BACK-3073).
        if path not in answered:
            answered[path] = _cause(path)
        return answered[path]

    def _cause(path: Path) -> Optional[str]:
        relative = relative_to_root(path)
        if relative is None:
            return None
        parts = Path(relative).parts
        for depth in range(1, len(parts)):
            cause = judge(root.joinpath(*parts[:depth]), True)
            if cause is not None:
                return cause
        return judge(path, False)

    return cause_of


def unread_excluded_warning(root: Path, extensions: Collection[str]) -> Optional[WarningEntry]:
    """The ``excluded_unread`` warning for an answer that judges who imports or calls something under *root*:
    ``--exclude`` left source unread, so it may hold the edge the answer says is missing (BACK-2949). Or None.
    Counts excluded source files (by *extensions*) and excluded directories, which are not opened to see what
    they hold. ``.gitignore`` and ``ignore:`` hide a tree from the evidence by design; this flag only narrows the
    request, and the exit code stays."""
    from .exclusions import active_exclusions  # deferred: exclusions reads this module
    if not active_exclusions()[1] or not root.is_dir():
        return None
    unread: List[Path] = []

    def on_hidden(path: Path, is_dir: bool, cause: str) -> None:
        if cause == 'exclude' and (is_dir or path.suffix.lower() in extensions):
            unread.append(path)

    for _ in walk_with_causes(root, RESOLUTION, on_hidden=on_hidden):
        pass
    if not unread:
        return None
    return {'type': 'excluded_unread', 'count': len(unread), 'unit': 'entries',
            'message': f'--exclude left {len(unread)} source file(s) or directories unread: '
                       'what they import or call is not counted.'}


def tally_files_by_language(files: Iterable[Path]) -> Dict[str, Dict[str, Any]]:
    """Bucket *files* by registry language key, counting only extensions in
    ``get_code_extensions()`` so markdown/JSON/YAML/config never dilute a
    census denominator.

    Returns ``{language_key: {'count': int, 'ext': str}}`` — ``ext`` is one
    representative extension seen for that language, for a capability-tier
    lookup at the command layer (``capabilities.capability_tiers_for``).
    """
    from ..registry import get_code_extensions

    code_exts = get_code_extensions()
    counts: Dict[str, Dict[str, Any]] = {}
    for fpath in files:
        ext = file_extension(fpath).lower()
        if ext not in code_exts:
            continue
        lang = _language_for_path(fpath)
        if not lang:
            continue
        entry = counts.setdefault(lang, {'count': 0, 'ext': ext})
        entry['count'] += 1
    return counts


def _coverage_from_counts(
    counts: Dict[str, Dict[str, Any]], supported_languages: Set[str]
) -> LanguageCoverage:
    total = sum(v['count'] for v in counts.values())
    analyzed = sum(v['count'] for lang, v in counts.items() if lang in supported_languages)

    if counts:
        dominant_key = max(counts, key=lambda lang: counts[lang]['count'])
        dominant_count = counts[dominant_key]['count']
        dominant_supported = dominant_key in supported_languages
        dominant_display = _display_name_for_language(dominant_key)
    else:
        dominant_count, dominant_supported, dominant_display = 0, True, ''

    return LanguageCoverage(
        total_code_files=total,
        analyzed_files=analyzed,
        dominant_language=dominant_display,
        dominant_count=dominant_count,
        dominant_supported=dominant_supported,
    )


def _census_from_counts(counts: Dict[str, Dict[str, Any]]) -> 'ScopeCensus':
    return ScopeCensus(
        per_language={lang: v['count'] for lang, v in counts.items()},
        language_extensions={lang: v['ext'] for lang, v in counts.items()},
    )


def assess_language_coverage(
    path: Path, supported_languages: Set[str], *,
    on_error: Optional[Callable[[OSError], None]] = None,
    on_hidden: Optional[OnHidden] = None,
) -> LanguageCoverage:
    """Census *path*'s code files by language and compare against a command's
    supported set (registry language keys, e.g. ``{'python', 'typescript', 'tsx'}``).

    See :class:`LanguageCoverage` for how the result is used. Callers that
    also need the full BACK-884 scope census for the same tree should use
    :func:`census_and_coverage_for_path` instead, to avoid walking twice. Optional
    *on_error* retains enumeration failures from this same census walk, and *on_hidden*
    (a :class:`HiddenTally`) what it left out, for :func:`hidden_entries_warning`.
    """
    counts = tally_files_by_language(_walk_code_files(path, on_error=on_error, on_hidden=on_hidden))
    return _coverage_from_counts(counts, supported_languages)


@dataclass
class ScopeCensus:
    """Unified BACK-884 scope block: what a command's file walk actually
    covered, broken down per-language, plus (where known) counts of files
    excluded *before* analysis began.

    Unlike :class:`LanguageCoverage` (which only asks "is the dominant
    language one we support"), this discloses the full per-language file
    counts — for commands with no restricted supported-language set
    (``overview``, ``architecture``, ``check``), not just the two
    (``surface``, ``contracts``) that warn when the dominant language isn't
    theirs.

    Deliberately capability-tier-ignorant: joining per-language capability
    tier is the command layer's job (``capabilities.capability_tiers_for``),
    not this dataclass's — see design doc
    BACK884_COVERAGE_CENSUS_UNIFICATION finding #6 (this module must not
    import ``capabilities.py``).
    """

    per_language: Dict[str, int]
    language_extensions: Dict[str, str] = field(default_factory=dict)
    skipped_gitignore: int = 0
    skipped_no_analyzer: int = 0
    skipped_dirs: int = 0

    @property
    def total_code_files(self) -> int:
        return sum(self.per_language.values())

    def to_scope_dict(self, capability_tiers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """The additive ``scope`` key BACK-884's four target commands embed
        in their JSON output — opt-in, following the v1.1 ``meta`` block
        precedent rather than a ``ResultBuilder`` migration.
        """
        languages = []
        for lang, count in sorted(self.per_language.items(), key=lambda kv: (-kv[1], kv[0])):
            entry: Dict[str, Any] = {
                # Rows carry a tier each, so .tsx is not a second 'TypeScript' row (BACK-2892); elsewhere
                # the two share a name and count as one language (BACK-1585).
                'language': 'TSX' if lang == 'tsx' else _display_name_for_language(lang),
                'files': count,
            }
            if capability_tiers is not None:
                entry['capability_tier'] = capability_tiers.get(lang, 'unknown')
            languages.append(entry)
        return {
            'total_code_files': self.total_code_files,
            'languages': languages,
            'skipped_gitignore': self.skipped_gitignore,
            'skipped_no_analyzer': self.skipped_no_analyzer,
            'skipped_dirs': self.skipped_dirs,
        }


def census_for_path(
    path: Path,
    exclude_patterns: Optional[List[str]] = None,
    respect_gitignore: Optional[bool] = None,
    *,
    on_error: Optional[Callable[[OSError], None]] = None,
    on_hidden: Optional[OnHidden] = None,
) -> ScopeCensus:
    """Build the unified BACK-884 scope census for *path* by walking it
    directly (skip-dir-correct per BACK-887) — the right choice for
    ``overview``/``architecture``, which have no pre-collected file list or
    supported-language restriction of their own.

    ``skipped_gitignore``/``skipped_no_analyzer`` are left at 0 unless
    *respect_gitignore* is set — ``check`` has that data already
    (``FileCollectionResult``, BACK-889) and should build its census via
    :func:`tally_files_by_language` on its own already-collected file list
    instead of calling this function. ``surface`` also needs a
    :class:`LanguageCoverage` for the same tree — it should use
    :func:`census_and_coverage_for_path` instead, to avoid walking twice.

    *exclude_patterns*/*respect_gitignore*: BACK-1042, see :func:`_walk_code_files`.
    *on_hidden* sees what the walk hid (a :class:`HiddenTally`, BACK-2065).
    """
    counts = tally_files_by_language(
        _walk_code_files(path, exclude_patterns=exclude_patterns, respect_gitignore=respect_gitignore,
                         on_error=on_error, on_hidden=on_hidden)
    )
    return _census_from_counts(counts)


def census_and_coverage_for_path(
    path: Path, supported_languages: Set[str], *,
    on_error: Optional[Callable[[OSError], None]] = None,
    on_hidden: Optional[OnHidden] = None,
) -> 'tuple[ScopeCensus, LanguageCoverage]':
    """Walk *path* once, returning both the BACK-884 scope census and the
    supported-language-gated :class:`LanguageCoverage` (BACK-518) — the
    combination ``surface``/``contracts`` need, without a second walk. Optional
    *on_error* retains failures from that same walk without changing the pair;
    *on_hidden* sees what it hid (BACK-2065).
    """
    counts = tally_files_by_language(_walk_code_files(path, on_error=on_error, on_hidden=on_hidden))
    return _census_from_counts(counts), _coverage_from_counts(counts, supported_languages)


def find_file_in_parents(
    start: Path,
    filename: str,
    max_depth: int = 20
) -> Optional[Path]:
    """Find a file by searching up the directory tree.

    Common pattern for finding config files like .reveal.yaml, pyproject.toml, etc.

    Args:
        start: Starting path (file or directory)
        filename: Name of file to find
        max_depth: Maximum directories to traverse up (default: 20)

    Returns:
        Path to the file if found, None otherwise

    Example:
        # Find nearest .reveal.yaml
        config = find_file_in_parents(Path("src/module/file.py"), ".reveal.yaml")
    """
    current = start if start.is_dir() else start.parent
    depth = 0

    while current != current.parent and depth < max_depth:
        target = current / filename
        if target.exists():
            return target
        current = current.parent
        depth += 1

    return None


def search_parents(
    start: Path,
    condition: Callable[[Path], bool],
    max_depth: int = 20
) -> Optional[Path]:
    """Search up directory tree until condition is met.

    Generic parent search for flexible conditions.

    Args:
        start: Starting path (file or directory)
        condition: Function that takes a Path and returns True if match found
        max_depth: Maximum directories to traverse up (default: 20)

    Returns:
        First parent path that satisfies condition, None if not found

    Example:
        # Find nearest parent named 'docs'
        docs = search_parents(
            Path("docs/guides/intro.md"),
            lambda p: p.name == 'docs'
        )

        # Find parent containing 'pyproject.toml'
        project_root = search_parents(
            Path("src/module.py"),
            lambda p: (p / 'pyproject.toml').exists()
        )
    """
    current = start if start.is_dir() else start.parent
    depth = 0

    while current != current.parent and depth < max_depth:
        if condition(current):
            return current
        current = current.parent
        depth += 1

    return None


def search_parents_within_ceiling(
    start: Path,
    condition: Callable[[Path], bool],
    max_depth: int = 20
) -> Optional[Path]:
    """Like ``search_parents``, but the climb is bounded by a *hard ceiling*
    that can never itself be promoted to a match (BACK-525 layer 2).

    The ceiling is: a filesystem/mount boundary (mirrors git's own default,
    ``GIT_DISCOVERY_ACROSS_FILESYSTEM``) and ``is_unsafe_scan_root`` (the
    filesystem anchor, ``$HOME``, OS temp dir, classic POSIX system dirs).
    Splitting "how far may I climb" from "is this a project unit" (the
    condition) is what makes promoting a distant ancestor ``.git`` into a
    scan root structurally impossible — the climb simply stops before it can
    reach an unrelated ancestor repo (BACK-515's failure mode) instead of
    relying on the caller to reject the result after the fact.
    """
    for ancestor in _ceiling_ancestors(start, max_depth):
        if condition(ancestor):
            return ancestor
    return None


def _ceiling_ancestors(start: Path, max_depth: int = 20) -> Iterator[Path]:
    """Yield *start*'s directory and its parents, stopping before the ceiling.

    The ceiling (see :func:`search_parents_within_ceiling`) is checked lazily, one
    level at a time, so a caller that stops at the first match pays no further
    ``realpath``/``stat``.
    """
    current = start if start.is_dir() else start.parent
    depth = 0
    try:
        start_dev: Optional[int] = os.stat(current).st_dev
    except OSError:
        start_dev = None

    while current != current.parent and depth < max_depth:
        if is_unsafe_scan_root(current):
            return
        if start_dev is not None:
            try:
                if os.stat(current).st_dev != start_dev:
                    return
            except OSError:
                return
        yield current
        current = current.parent
        depth += 1


class _SharedClimb:
    """One lazy ceiling-bounded climb that several marker searches replay.

    ``resolve_project_root`` looks for three different markers from the same
    start; each used to redo the ceiling checks on every ancestor. Iterating this
    object yields the same ancestors as :func:`_ceiling_ancestors`, computing each
    level once and only as far as the deepest search has needed.
    """

    def __init__(self, start: Path) -> None:
        self._source = _ceiling_ancestors(start)
        self._seen: List[Path] = []

    def __iter__(self) -> Iterator[Path]:
        index = 0
        while True:
            if index < len(self._seen):
                yield self._seen[index]
            else:
                try:
                    nxt = next(self._source)
                except StopIteration:
                    return
                self._seen.append(nxt)
                yield nxt
            index += 1

    def first(self, condition: Callable[[Path], bool]) -> Optional[Path]:
        """The nearest ancestor satisfying *condition*, as search_parents_within_ceiling."""
        for ancestor in self:
            if condition(ancestor):
                return ancestor
        return None


def find_project_root(
    start: Path,
    markers: Optional[List[str]] = None
) -> Optional[Path]:
    """Find the project root by looking for common project markers.

    Args:
        start: Starting path
        markers: List of filenames that indicate project root
                 Defaults to common markers like pyproject.toml, .git, etc.

    Returns:
        Project root path if found, None otherwise

    Example:
        root = find_project_root(Path("src/deep/module.py"))
        # Returns path containing pyproject.toml, .git, etc.
    """
    if markers is None:
        markers = [
            'pyproject.toml',
            'setup.py',
            'setup.cfg',
            '.git',
            'Cargo.toml',
            'package.json',
            'go.mod',
        ]

    def has_marker(p: Path) -> bool:
        return any((p / marker).exists() for marker in markers)

    result = search_parents(start, has_marker)
    return None if is_unsafe_scan_root(result) else result


# ---------------------------------------------------------------------------
# Unified project-root resolution (BACK-612)
#
# One ceiling-bounded, tiered resolver, shared by depends://, config
# discovery, and the I002/D005 rules — replacing five hand-rolled climbers
# that had diverged on their marker sets, on the unsafe-root guard (config
# even kept a stale hand-copy of it), and on whether an explicit
# `.reveal.yaml root:true` was honored at all.
# ---------------------------------------------------------------------------

# BACK-525: a package/build marker is *positive project-unit evidence*; a bare
# VCS root (`.git`) is only a climb ceiling. Keeping them in separate tiers is
# what stops a distant ancestor `.git` from being promoted to a scan root when
# nothing closer exists. Extended for the BACK-515 languages (Scala/Dart/Zig/
# GDScript) whose missing marker reproduced as a full-monorepo-scan "hang".
_PACKAGE_ROOT_MARKERS = [
    'pyproject.toml', 'setup.py', 'setup.cfg', 'Cargo.toml',
    'package.json', 'go.mod',
    'settings.gradle', 'settings.gradle.kts',  # Java/Kotlin (Gradle)
    'pom.xml',  # Java (Maven)
    'Package.swift',  # Swift (SPM)
    'composer.json',  # PHP
    'build.sbt', 'build.sc',  # Scala (sbt / Mill)  — BACK-515
    'pubspec.yaml',  # Dart (pub)                    — BACK-515
    'build.zig',  # Zig                              — BACK-515
    'project.godot',  # GDScript (Godot)             — BACK-515
]

_VCS_ROOT_MARKERS = ['.git']

# BACK-698: explicit lerna/pnpm/npm workspace declarations. Distinct from
# _PACKAGE_ROOT_MARKERS because these are monorepo-membership signals, not
# bare project-unit evidence — a directory holding one of these is safe to
# promote *past* a closer individual package.json.
_JS_WORKSPACE_ROOT_FILES = ['lerna.json', 'pnpm-workspace.yaml']


# The files a directory can declare its settings in, in the order the config loader reads them.
PROJECT_CONFIG_FILES = ('.reveal.yaml', 'pyproject.toml')


def config_file_is_root(config_file: Path) -> bool:
    """True if *config_file* declares ``root: true``: a ``.reveal.yaml``, a ``pyproject.toml``
    (``[tool.reveal] root = true``) or the YAML file ``REVEAL_CONFIG`` names (BACK-3262).

    Standalone (no ``RevealConfig`` dependency) so ``path_utils`` stays free of
    a ``config`` import and ``config.py`` can call it without creating a
    ``path_utils → config → path_utils`` cycle (BACK-612). This is the single
    definition of what ``root: true`` means across reveal: the config loader's walk
    stops where it says so. Only the boolean counts; another value is a schema
    failure the loader reports as ignored.

    Memoized on (path, mtime, size): project-root resolution runs once per
    checked file for every project-scoped rule, and re-parsing the same YAML
    each time was ~20ms a file -- most of `check --select D005` on a
    500-file tree. An edited file gets a new key, so the cache can't go stale.
    """
    try:
        stat = os.stat(config_file)
    except OSError:
        return False
    return _root_flag(str(config_file), stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=256)
def _root_flag(config_file: str, mtime_ns: int, size: int) -> bool:
    try:
        with open(config_file, 'rb') as f:
            settings = _read_settings(os.path.basename(config_file), f)
    except (OSError, ValueError):  # unreadable, or not UTF-8, TOML or YAML: the loader discloses it
        return False
    return isinstance(settings, dict) and settings.get('root') is True


def _read_settings(name: str, file: BinaryIO) -> Any:
    """The reveal settings in an open config file; ValueError when it does not parse."""
    if name == 'pyproject.toml':
        import tomllib
        tool = tomllib.load(file).get('tool')
        return tool.get('reveal') if isinstance(tool, dict) else None
    try:
        import yaml
    except ImportError:
        return None
    try:
        return yaml.safe_load(file.read().decode('utf-8'))
    except yaml.YAMLError as exc:
        raise ValueError('not YAML') from exc


def _selected_config_root() -> Optional[Path]:
    """The folder of the file ``REVEAL_CONFIG`` names, when that file is read and declares ``root: true``.
    It is a project's root only for a target below it."""
    selected = env_text('REVEAL_CONFIG')
    if selected is None or env_on('REVEAL_NO_CONFIG'):
        return None
    config_file = Path(os.path.abspath(selected))
    return config_file.parent if config_file_is_root(config_file) else None


def _probe(marker: Path) -> bool:
    """Whether a root marker is there. A directory the user cannot read holds no marker reveal can
    use (``config_file_is_root`` already reads an unstat-able file as no root):
    ``Path.exists`` raised PermissionError there, and ``reveal UNREADABLE_DIR`` crashed (BACK-3015).
    The walk that then lists the directory discloses the loss itself."""
    return os.path.exists(marker)


def _has_reveal_root_marker(directory: Path) -> bool:
    """Tier 0: *directory* holds a config file declaring ``root: true`` —
    an explicit, language-agnostic root declaration that beats every *inferred*
    package/VCS marker. The consistent way to pin a root the heuristics can't
    reach: a C/C++ tree whose only build file is a ``Makefile``/``CMakeLists``
    (no package marker), or any project checked out under a larger repo, where
    the VCS tier would otherwise promote a distant ancestor ``.git``.
    """
    return any(config_file_is_root(directory / name) for name in PROJECT_CONFIG_FILES)


def _has_package_marker(directory: Path) -> bool:
    """Tier 1: *directory* holds positive project-unit evidence — a package/
    build marker, never a bare VCS root. Extends the literal-filename check
    with two repo-specific-name globs (``*.sln`` C# solutions, ``*.rockspec``
    Lua/LuaRocks) that can't be fixed literals.

    A directory that is itself an importable Python package (``__init__.py``
    present) is never a project root even if it holds a marker: absolute
    self-package imports (``from homeassistant.core import X``) resolve to the
    package's *parent*, so promoting the package dir to the scan root leaves
    every such import unresolved — a silent fan-in collapse (measured 9% recall
    on Home Assistant, whose ``homeassistant/setup.py`` was mis-read as a root
    marker). The real root is above the top of the package chain — keep climbing.
    """
    if _probe(directory / '__init__.py'):
        return False
    if any(_probe(directory / marker) for marker in _PACKAGE_ROOT_MARKERS):
        return True
    return any(directory.glob('*.sln')) or any(directory.glob('*.rockspec'))


def _has_js_workspace_marker(directory: Path) -> bool:
    """BACK-698: *directory* explicitly declares itself a JS/TS monorepo
    workspace root — ``lerna.json``, ``pnpm-workspace.yaml``, or a
    ``package.json`` with a ``"workspaces"`` field (npm/yarn workspaces).

    Deliberately narrower than ``_has_package_marker``: a bare ``package.json``
    is NOT enough here (that would promote any distant ancestor package to
    root for every single-package JS/TS repo). Only an explicit workspace
    declaration lets tier 1 climb past the nearest ``package.json`` — see
    ``resolve_project_root``.
    """
    if any(_probe(directory / marker) for marker in _JS_WORKSPACE_ROOT_FILES):
        return True
    pkg = directory / 'package.json'
    if not _probe(pkg):
        return False
    try:
        with open(pkg, encoding='utf-8') as f:
            data = json.load(f)
        return isinstance(data, dict) and 'workspaces' in data
    except (OSError, ValueError):
        return False


def _has_vcs_marker(directory: Path) -> bool:
    """Tier 2: *directory* is a VCS root — consulted only when no package
    marker exists anywhere in the climb."""
    return any(_probe(directory / marker) for marker in _VCS_ROOT_MARKERS)


def python_package_top(target_path: Path) -> Optional[Path]:
    """Tier 3 (opt-in): the top of the *contiguous* ``__init__.py`` chain
    rooted at the target's own directory — the Python-package fallback the
    I002 circular-import rule needs (BACK-338). Returns ``None`` when the
    target directory is not itself a package, so a stray far-ancestor
    ``__init__.py`` can never hijack the root of an unrelated tree.

    The one ``__init__.py`` climb (BACK-1372): B005 and M102 ask a different
    question than "where is the project" -- the directory a package's
    absolute imports resolve against is this top's *parent* -- and answer it
    from here instead of climbing on their own.
    """
    start = target_path if target_path.is_dir() else target_path.parent
    if not (start / '__init__.py').exists():
        return None
    current = start
    for _ in range(20):
        parent = current.parent
        if parent == current or not (parent / '__init__.py').exists():
            return current
        current = parent
    return current


def _within_repo(candidate: Path, vcs_root: Optional[Path]) -> bool:
    """True if *candidate* (an ancestor of the scan target) is at or below *vcs_root*.

    Both come from climbing the same target, so "below" is "not shorter".
    """
    return vcs_root is None or len(candidate.parts) >= len(vcs_root.parts)


def resolve_project_root(
    target_path: Path,
    *,
    root_override: Optional[Path] = None,
    honor_reveal_root: bool = True,
    use_package_markers: bool = True,
    use_vcs: bool = True,
    python_init_chain: bool = False,
) -> Optional[Path]:
    """Resolve *target_path*'s project root, first applicable tier wins:

    * **-1** ``root_override`` — a validated, per-invocation pin (depends://'s
      ``?root=``); callers with no such lever pass ``None``.
    * **0** ``root: true`` in a directory's ``.reveal.yaml`` or ``pyproject.toml`` ``[tool.reveal]``, or in the
      file ``REVEAL_CONFIG`` names, whose folder it then is (``honor_reveal_root``).
    * **1** nearest package/build marker (``use_package_markers``) — for a JS/TS
      match specifically, climbs further to an ancestor explicitly declaring
      lerna/pnpm/npm workspace membership if one exists (BACK-698), since that
      ancestor is the true scan root for a monorepo package. Either one counts
      only inside the nearest VCS root (BACK-1434): a marker above it belongs to
      another project, so a vendored checkout or submodule falls to tier 2
      instead of scanning its parent project.
    * **2** nearest VCS root (``use_vcs``).
    * **3** contiguous ``__init__.py`` chain top (``python_init_chain``).

    Tiers 0–2 climb via :func:`search_parents_within_ceiling`, so the walk stops
    at a filesystem/``$HOME``/system boundary it can never promote to a root.
    Returns ``None`` if nothing matches before the ceiling — the caller decides
    its own fallback (an inferred subtree, ``start_path``, etc.).
    """
    if root_override is not None:
        return root_override
    start = target_path if target_path.is_dir() else target_path.parent
    # Climb from the absolute directory: a relative spelling has no ancestors past '.', so
    # Path('.') or Path('pkg') never saw a marker above the cwd (BACK-2572). A relative target
    # gets its root back relative to the cwd ('..'), as imports:// prints it.
    anchor = start if start.is_absolute() else Path(os.path.abspath(start))
    selected_root = _selected_config_root() if honor_reveal_root else None
    key = (anchor, honor_reveal_root, use_package_markers, use_vcs, selected_root)
    try:
        root = _marker_root_cache[key]
    except KeyError:
        root = _marker_root_cache[key] = _marker_root(
            anchor, honor_reveal_root, use_package_markers, use_vcs, selected_root)
    if root is not None and not start.is_absolute():
        root = Path(os.path.relpath(root))
    if root is None and python_init_chain:
        return python_package_top(target_path)
    return root


# start directory + tier flags + REVEAL_CONFIG's own root -> marker-based root (or None). Every file in a
# directory resolves to the same root, so a scan over N files in one directory
# climbed N times (BACK-1878). Cleared per request in a long-lived server
# (register_request_cache below); a one-shot CLI run is its own request.
_marker_root_cache: Dict[Tuple[Path, bool, bool, bool, Optional[Path]], Optional[Path]] = {}


def _marker_root(start: Path, honor_reveal_root: bool, use_package_markers: bool,
                 use_vcs: bool, selected_root: Optional[Path] = None) -> Optional[Path]:
    """Tiers 0-2 of :func:`resolve_project_root` (the marker climbs), from directory *start*."""
    climb = _SharedClimb(start)
    if honor_reveal_root:
        reveal_root = climb.first(lambda directory: _has_reveal_root_marker(directory) or (
            selected_root is not None and _probe(directory) and os.path.samefile(directory, selected_root)))
        if reveal_root is not None:
            return reveal_root
    vcs_root = climb.first(_has_vcs_marker)
    if use_package_markers:
        package_root = climb.first(_has_package_marker)
        if package_root is not None and _within_repo(package_root, vcs_root):
            if _probe(package_root / 'package.json'):
                workspace_root = search_parents_within_ceiling(
                    package_root.parent, _has_js_workspace_marker
                )
                if workspace_root is not None and _within_repo(workspace_root, vcs_root):
                    return workspace_root
            return package_root
    if use_vcs and vcs_root is not None:
        return vcs_root
    return None


register_request_cache(__name__, _marker_root_cache.clear)


def cross_file_scan_root(file_path: Path, **resolve_kwargs: Any) -> Optional[Path]:
    """The directory a cross-file rule (D005, T006, I002) indexes for *file_path*.

    :func:`resolve_project_root` with *resolve_kwargs*, falling back to the file's
    own directory when no marker is found -- so two loose scripts in one folder
    still see each other. ``None`` when that directory is the OS temp dir, $HOME
    or a filesystem root (:func:`is_unsafe_scan_root`): a lone ``/tmp/x.py`` has
    no project, and indexing ``/tmp`` walked every file in it (5.8 s for a
    5-line file; the shared temp dir also vanishes under the walk on Windows).
    Callers skip their cross-file index on ``None``.
    """
    root = resolve_project_root(file_path, **resolve_kwargs)
    if root is None:
        root = file_path.parent
    return None if is_unsafe_scan_root(root) else root


def scan_roots(paths: Iterable[Path], find_root: Callable[[Path], Optional[Path]]) -> Dict[Path, None]:
    """The distinct roots *find_root* gives *paths*, in first-seen order, one call per directory.

    A file's cross-file scan root depends only on its directory (the resolver climbs from
    the file, and a file is never itself a marker), so siblings share one resolution.
    Mapping every file cost ~11 parent walks per file in ``reveal check`` (BACK-1827).
    ``None`` roots are dropped.  Resolution is per call: nothing is kept between runs.
    """
    by_directory: Dict[Path, Optional[Path]] = {}
    roots: Dict[Path, None] = {}
    for path in paths:
        resolved = path.resolve()
        directory = resolved if resolved.is_dir() else resolved.parent
        if directory not in by_directory:
            by_directory[directory] = find_root(resolved)
        root = by_directory[directory]
        if root is not None:
            roots.setdefault(root, None)
    return roots


def cause_class(reason: str) -> str:
    """The class of an ``"ErrorType: message"`` failure text: what precedes its first colon."""
    return reason.split(':', 1)[0].strip()


def respell_reason(reason: str, path: Any, shown: str) -> str:
    """*reason* with each raw spelling of *path* in it replaced by *shown*, the answer's spelling:
    ``str(OSError)`` embeds the absolute filename, which must not reach an answer that spells the
    file relatively (BACK-2249)."""
    for raw in {str(path), to_posix(path)} - {shown}:
        reason = reason.replace(raw, shown)
    return reason


def failure_records(failures: Iterable[Tuple[Optional[str], Optional[str]]], base: Optional[Path] = None, *,
                    cause: Optional[str] = None) -> List[FailureRecord]:
    """Every subject a capped warning counts, uncapped, as ``{path, cause, reason}`` (BACK-2659).

    A warning's ``files`` and ``message`` name five subjects and count the rest, so this list is where
    each ``(path, reason)`` reaches a JSON answer. ``path`` is spelled as ``files`` spells it (relative to
    *base*, else POSIX; None for an event with no path). ``cause`` is *cause* when given (a warning whose
    subjects share one cause), else the class of the reason. ``reason`` is the per-subject text when one
    was recorded; a raw spelling of the subject's path in it becomes ``path``, so ``str(OSError)`` does
    not leak the absolute path the answer spells relatively (BACK-2249)."""
    records: List[FailureRecord] = []
    for path, reason in failures:
        shown = None if path is None else to_relative_display(path, base)
        record: FailureRecord = {'path': shown, 'cause': cause or cause_class(reason or '')}
        if reason:
            record['reason'] = reason if shown is None else respell_reason(reason, path, shown)
        records.append(record)
    return sorted(records, key=lambda r: (r['path'] or '', r['cause'], r.get('reason', '')))


def analysis_skipped_warning(skipped: List[Tuple[str, str]], base: Optional[Path] = None,
                             consequence: str = "analysis is incomplete; some observations may be missing from the result"
                             ) -> Optional[WarningEntry]:
    """One ``analysis_failed`` warning for required analysis loss, partial or total."""
    if not skipped:
        return None
    paths = sorted(skipped)
    shown = [to_relative_display(f, base) if base else to_posix(f) for f, _ in paths[:5]]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    causes = ', '.join(sorted({cause.split(':', 1)[0] for _, cause in paths}))
    return {
        'type': 'analysis_failed',
        'count': len(paths),
        'files': shown,
        'failures': failure_records(paths, base),
        'message': f"{len(paths)} file(s) could not be analyzed completely ({causes}) -- {consequence}: "
                   f"{', '.join(shown)}{more}",
    }
