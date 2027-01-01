"""Why an import-graph answer can be short even though the scan succeeded.

One owner for the sentences ``imports`` prints beside an answer
(BACK-2944). None of them is lost evidence: the walk and the parse completed, so the exit code
does not change (``utils.results.LOST_EVIDENCE`` is the list that moves it).
"""

from pathlib import Path
from typing import Any, Iterable, List, Sequence, Tuple

from .base import extractor_class, get_all_extensions, get_extractor
from ...registry import language_for_extension

# BACK-557: when a convention-autoloaded language (Ruby/Rails-Zeitwerk) dominates the scan and
# the share of its files carrying ANY require statement falls below this, statement-based
# analysis structurally undercounts. Grounded in the Discourse corpus: convention-loaded trees
# cluster at or under 10% require density (app/ 4.7%, db/ 1.8%, plugins/ 8.9%, spec/ 10.2%),
# explicit-require Ruby sits far higher (config/ 32%, script/ 87%). The minimum file count
# keeps the ratio off toy trees, where it is noise.
AUTOLOAD_DENSITY_THRESHOLD = 0.15
AUTOLOAD_MIN_FILES = 20


def autoload_density(record: Any) -> str:
    """BACK-557: the require density of a convention-autoloaded scan, or '' when it is not low."""
    total = record.autoload_total
    if total < AUTOLOAD_MIN_FILES:
        return ''
    density = record.autoload_with_imports / total
    if density >= AUTOLOAD_DENSITY_THRESHOLD:
        return ''
    return (
        f"Only {density:.0%} of the {total} Ruby files scanned declare any "
        "require/require_relative — convention-based autoloading (Rails/Zeitwerk maps file "
        "paths to constant names, resolving bare references like `Topic` with no statement) "
        "is likely."
    )


def unresolved_imports(record: Any) -> str:
    """BACK-547 honest-decline: intra-project imports that produced no edge, so "nothing imports
    this" is a lower bound. External (stdlib/dependency) imports are correctly edge-less."""
    count = record.unresolved_intra
    if count <= 0:
        return ''
    example = ''
    if record.unresolved_examples:
        _importer, statement = record.unresolved_examples[0]
        example = f" (e.g. '{statement.module_name}')"
    return (
        f"{count} intra-project import{'s' if count != 1 else ''} in this scan did not "
        f"resolve to a file{example} — dependents may be undercounted, or those targets "
        "lie outside the scanned scope. Treat blast-radius negatives here as a lower bound."
    )


def cycle_search_languages(languages: Iterable[str]) -> Tuple[List[str], List[str]]:
    """*languages* split into those whose import cycles are searched and those whose are not
    (``LanguageExtractor.searches_cycles``)."""
    unsearched = {language_for_extension(suffix) for suffix in get_all_extensions()
                  if not getattr(extractor_class(suffix), 'searches_cycles', True)}
    names = sorted(set(languages))
    return [n for n in names if n not in unsearched], [n for n in names if n in unsearched]


def cycles_not_searched(languages: Sequence[str]) -> str:
    """BACK-3199: why a cycle answer says nothing about *languages*."""
    return (f"Import cycles are not searched in {', '.join(languages)}: an import there names a whole package or "
            "module, not a file, and the language's own build refuses a cycle between two of them.")


def no_cycles_found(languages: Iterable[str]) -> str:
    """The line of an answer that holds no cycle: clean only for the languages that were searched (BACK-3199)."""
    searched, unsearched = cycle_search_languages(languages)
    if not unsearched:
        return '✅ No circular dependencies found!'
    limit = cycles_not_searched(unsearched)
    return f"✅ No circular dependencies found in {', '.join(searched)}. {limit}" if searched else limit


def cycles_found(has_cycles: bool, languages: Iterable[str]) -> str:
    """The summary's ``Cycles Found`` value, over the languages that were searched (BACK-3199)."""
    searched, unsearched = cycle_search_languages(languages)
    if unsearched and not searched:
        return f"Not searched ({', '.join(unsearched)}: an import names a package or module, not a file)"
    verdict = '❌ Yes' if has_cycles else '✅ No'
    return f"{verdict} (not searched in {', '.join(unsearched)})" if unsearched else verdict


def inferred_root(root: Any) -> str:
    """BACK-525 layer 3: no project marker above the target, so only its own directory was scanned."""
    return (
        f"Couldn't determine this file's project boundary — scanning only "
        f"{root}. Pass an explicit root or cd into the project for full coverage."
    )


def module_level_only(target: Path) -> str:
    """BACK-560/567: what a Swift file's importer list does and doesn't mean. Same-module
    references have no import statement, and an ``import Foo`` names the whole module."""
    spec = getattr(get_extractor(target), 'spec', None)
    if not getattr(spec, 'same_module_undetectable', False):
        return ''
    return (
        "This is a Swift file. Swift's import granularity is the module/target, "
        "not the file, so this list is module-level: (1) same-module siblings use "
        "this file's declarations with NO `import` statement, so they can never "
        "appear here (not a failed resolution — a class of edge with no syntax); "
        "(2) any dependent shown imports this file's whole module, not necessarily "
        "this specific file. Treat the count as an import-granularity ceiling, not "
        "a file-precise dependent set."
    )
