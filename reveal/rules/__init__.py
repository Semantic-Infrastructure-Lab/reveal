"""Pattern detector system for reveal - auto-discovery and registry.

Industry-aligned pattern detection following Ruff, ESLint, and Semgrep patterns.
"""

import importlib
import importlib.util
import logging
import sys
import time
from pathlib import Path
from typing import Callable, List, Type, Optional, Dict, Any, FrozenSet, Iterable, Iterator, Sequence, Tuple

from .base import BaseRule, Detection, RulePrefix, RuleScope, RuleSetting, Severity
from .ledger import CoverageTally, coverage_report, record_coverage, record_rule_outcome
from .profiles import ProfileSelection, typed
from .settings import COMMON, SettingProblem, require_declared, setting_problems
from reveal.config import RULE_CODE, FileConfig, RevealConfig, RuleWords, config_for_file, config_warning, get_config, note_config_warning
from reveal.utils.request_cache import register_request_cache
from reveal.utils.path_utils import TestLayout, failure_of, to_posix
from reveal.utils.plugin_trust import project_plugin_dir, project_plugins_trusted, untrusted_warning
from reveal.utils.plugin_warnings import DiscoveryNotes, plugin_warning
from reveal.errors import CONFIG_FAILURES, ConfigValidationError, TestLayoutValidationError
from ..utils.causes import failure_cause

logger = logging.getLogger(__name__)

# RulePrefix member by value, for the category match in RuleRegistry._matches_patterns (BACK-2134).
_RULE_PREFIX_BY_VALUE: Dict[str, RulePrefix] = {p.value: p for p in RulePrefix}


def _as_checked(file_path: str) -> str:
    """The path rules are handed: an existing file resolved, as a directory check hands it
    (BACK-1571); a URI or a name with no file behind it (inline content) as given."""
    if '://' in file_path:
        return file_path
    path = Path(file_path)
    if not path.exists():
        return file_path
    from reveal.config import _cached_resolve
    return str(_cached_resolve(path))


# select/ignore, whether a profile selects -> (the rule list it was resolved from, that list's length, effective codes).
# Request-lifetime memo of RuleRegistry.effective_codes (BACK-2114); emptied by every host
# request reset and by a forced rediscovery.
_effective_codes_cache: Dict[Tuple[Optional[Tuple[str, ...]], Optional[Tuple[str, ...]], bool],
                             Tuple[List[Type[BaseRule]], int, FrozenSet[str]]] = {}


def _reset_rule_discovery() -> None:
    """Keep package rules, but rediscover mutable user/project rules per host request."""
    _effective_codes_cache.clear()
    RuleRegistry._rules = []
    RuleRegistry._rules_by_code = {}
    RuleRegistry._discovered = False
    namespace = RuleRegistry._EXTERNAL_MODULE_NAMESPACE + '.'
    for name in tuple(sys.modules):
        if name.startswith(namespace):
            del sys.modules[name]


register_request_cache(__name__, _reset_rule_discovery)

# What the last discovery met, replayed by a discover() call that finds it done (BACK-2659).
_discovery_notes = DiscoveryNotes(logger)


class RuleRegistry:
    """
    Auto-discover rules by filename.

    Convention: <CODE>.py → Rule <CODE>
    Example: B001.py contains class B001(BaseRule)

    NO MANUAL REGISTRATION NEEDED!
    """

    _rules: List[Type[BaseRule]] = []
    _rules_by_code: Dict[str, Type[BaseRule]] = {}
    _discovered: bool = False
    # The project rules directory the last discovery loaded; None when there was none, or it is not trusted.
    _project_rules_dir: Optional[Path] = None
    # Package rule classes are stable for this process. External discoveries are not.
    _built_in_rules: Optional[Tuple[Type[BaseRule], ...]] = None

    # ===== Helper Methods: Rule Discovery Logic =====
    # Clean separation of concerns for maintainability

    @staticmethod
    def _is_rule_module_file(file_path: Path) -> bool:
        """
        Determine if a file should be loaded as a rule module.

        Rule modules follow the naming convention: <CODE>.py (e.g., B001.py, V007.py)
        Non-rule files are skipped: __init__.py, utils.py, helpers.py, base.py

        Args:
            file_path: Path to the Python file

        Returns:
            True if file should be loaded as a rule, False for utility modules
        """
        filename = file_path.stem

        # Skip private modules
        if filename.startswith('_'):
            return False

        return bool(RULE_CODE.match(filename))

    @staticmethod
    def _should_warn_about_missing_rule_class(filename: str) -> bool:
        """
        Determine if we should warn about a missing rule class.

        Only warn for files that look like rule codes (B001, V007) but don't
        contain a valid rule class. Don't warn for utility files.

        Args:
            filename: File stem (e.g., "B001", "utils")

        Returns:
            True if we should warn, False to silently skip
        """
        # Only warn if filename matches rule code pattern
        return bool(RULE_CODE.match(filename))

    @staticmethod
    def _extract_rule_class_from_module(
        module,
        expected_class_name: str
    ) -> Optional[Type[BaseRule]]:
        """
        Extract a rule class from an imported module.

        Looks for a class matching the expected name that's a valid BaseRule subclass.

        Args:
            module: Imported Python module
            expected_class_name: Expected class name (e.g., "B001")

        Returns:
            Rule class if found and valid, None otherwise
        """
        rule_class = getattr(module, expected_class_name, None)

        # Validate it's a proper BaseRule subclass
        if not rule_class:
            return None
        if not isinstance(rule_class, type):
            return None
        if not issubclass(rule_class, BaseRule):
            return None
        if rule_class == BaseRule:  # Don't register the base class itself
            return None

        return rule_class

    # Namespace for rule modules loaded from outside the reveal package. Their
    # synthetic dotted names ("user.rules.…", "project.rules.…") are not real
    # importable packages, so they are loaded by file path and parked here in
    # sys.modules under a reveal-owned prefix that cannot shadow a real package.
    _EXTERNAL_MODULE_NAMESPACE = 'reveal._external_rules'

    @staticmethod
    def _load_module_from_path(module_file: Path, module_name: str):
        """
        Load a rule module from an arbitrary filesystem path.

        User- and project-local rule directories live outside the reveal
        package, so importlib.import_module() cannot find them — there is no
        `user`/`project` package on sys.path. Load them by location instead.

        Args:
            module_file: Path to the .py file to load
            module_name: Name to register the module under in sys.modules

        Returns:
            The loaded module

        Raises:
            ImportError: If a loader cannot be built for the file
        """
        spec = importlib.util.spec_from_file_location(module_name, module_file)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot build a module loader for {module_file}")

        module = importlib.util.module_from_spec(spec)
        # Register before exec so the module can reference itself (dataclasses,
        # pickling, and typing.get_type_hints all look it up in sys.modules).
        sys.modules[module_name] = module
        executed = False
        try:
            # External rules can change between requests without changing timestamp
            # or byte length. Compile their source, bypassing timestamp-based .pyc reuse.
            exec(compile(module_file.read_bytes(), str(module_file), 'exec'), module.__dict__)
            executed = True
        finally:
            # Unregister a module whose top-level code failed (any exception,
            # SystemExit included); the exception itself propagates unchanged.
            if not executed:
                sys.modules.pop(module_name, None)
        return module

    @classmethod
    def _normalize_rule_class(cls, rule_class: Type[BaseRule]) -> None:
        """
        Coerce loosely-typed class attributes to their enum types.

        Rule classes are hand-authored — by reveal's own scaffold and by users
        in ~/.local/share/reveal/rules/ — so `severity = "high"` is a natural
        way to write what the type system wants to be `Severity.HIGH`.
        Normalize once here, where a rule enters the registry, instead of
        defending against it at each of the ~10 sites that read
        `.severity.value` / `.category.value`.

        An unrecognized severity degrades to MEDIUM with a warning rather than
        raising: one mistyped user rule must not take down `reveal help://rules`
        for every other rule (BACK-856).

        Args:
            rule_class: The rule class to normalize in place
        """
        severity = rule_class.severity
        if isinstance(severity, str):
            try:
                rule_class.severity = Severity(severity.lower())
            except ValueError:
                message = (f"rule {rule_class.code}: unknown severity {severity!r} "
                           f"(expected one of {[s.value for s in Severity]}); treated as {Severity.MEDIUM.value}")
                _discovery_notes.note(
                    plugin_warning('rule_severity_unknown', message, rule=rule_class.code, severity=str(severity)),
                    logging.WARNING, "Rule %s", message[len('rule '):])
                rule_class.severity = Severity.MEDIUM

        category = rule_class.category
        if isinstance(category, str):
            try:
                rule_class.category = RulePrefix(category.upper())
            except ValueError:
                # A prefix outside the known set is legitimate: the rule
                # scaffold emits a plain string for these by design (see
                # cli/scaffold/rule.py:_get_category_value), and consumers
                # tolerate a str category. Leave it as authored.
                pass

    @classmethod
    def _register_rule_in_registry(cls, rule_class: Type[BaseRule]) -> None:
        """
        Register a discovered rule in the registry.

        Adds the rule to both the list and the code-indexed dictionary.

        Args:
            rule_class: The rule class to register
        """
        require_declared(rule_class)
        cls._normalize_rule_class(rule_class)
        cls._rules.append(rule_class)
        cls._rules_by_code[rule_class.code] = rule_class
        logger.debug(f"Discovered rule: {rule_class.code} - {rule_class.message}")

    @classmethod
    def _discover_built_in_rules(cls):
        """Discover built-in rules from reveal/rules/*/."""
        rules_dir = Path(__file__).parent
        cls._discover_dir(rules_dir, "reveal.rules")

    @classmethod
    def _discover_user_rules(cls, config):
        """Discover user rules from XDG or legacy location."""
        user_rules_dir = config.user_data_dir / 'rules'

        if user_rules_dir.exists():
            cls._discover_dir(user_rules_dir, "user.rules", external=True)
            return

        # Legacy location: ~/.reveal/rules/ (backward compatibility)
        legacy_paths = config.get_legacy_paths()
        legacy_user_dir = legacy_paths['rules_user']

        if not legacy_user_dir.exists():
            return

        migrate_cmd = (
            f"mkdir -p {user_rules_dir} && "
            f"mv {legacy_user_dir}/* {user_rules_dir}/"
        )
        _discovery_notes.note(
            plugin_warning('rules_dir_legacy',
                           f"rules are read from the legacy directory {to_posix(legacy_user_dir)}; move them to "
                           f"{to_posix(user_rules_dir)} ({migrate_cmd})",
                           path=to_posix(legacy_user_dir), replacement=to_posix(user_rules_dir)),
            logging.WARNING, "Using legacy rules directory: %s\nPlease migrate to XDG-compliant location: %s\nRun: %s",
            legacy_user_dir, user_rules_dir, migrate_cmd)
        cls._discover_dir(legacy_user_dir, "user.rules", external=True)

    @classmethod
    def _discover_project_rules(cls, config):
        """Discover project-local rules from <project root>/.reveal/rules/ when the user trusts the
        project (utils/plugin_trust.py, BACK-1056): they run code from the repository."""
        cls._project_rules_dir = None
        project_root = config.project_config_dir.parent
        project_rules_dir = project_plugin_dir(project_root, 'rules')
        if project_rules_dir is None:
            return
        if not project_plugins_trusted(project_root):
            _discovery_notes.note(untrusted_warning('rule', project_rules_dir), logging.WARNING,
                                  "Project rules not loaded (untrusted): %s", project_rules_dir)
            return
        cls._discover_dir(project_rules_dir, "project.rules", external=True)
        cls._project_rules_dir = project_rules_dir

    @classmethod
    def _log_discovery_summary(cls):
        """Log summary of discovered rules."""
        num_rules = len(cls._rules)
        num_categories = len(set(r.category for r in cls._rules if r.category))
        logger.debug("Discovered %d rules from %d categories", num_rules, num_categories)

    @classmethod
    def discover(cls, force: bool = False):
        """
        Auto-discover all rules in reveal/rules/*/.

        Args:
            force: Force rediscovery even if already discovered
        """
        if cls._discovered and not force:
            _discovery_notes.replay()
            return

        _discovery_notes.clear()
        cls._rules = []
        cls._rules_by_code = {}
        _effective_codes_cache.clear()
        config = get_config()

        if cls._built_in_rules is None or force:
            cls._discover_built_in_rules()
            cls._built_in_rules = tuple(cls._rules)
        else:
            cls._rules = list(cls._built_in_rules)
            cls._rules_by_code = {rule.code: rule for rule in cls._rules}
        cls._discover_user_rules(config)
        cls._discover_project_rules(config)

        cls._discovered = True
        cls._log_discovery_summary()

    @classmethod
    def load_failures(cls) -> List[Dict[str, Any]]:
        """The user or project rule modules that did not load in the current discovery (``plugin_warning``
        ``plugin_load_failed`` of kind ``rule``): their rules ran on nothing, which check counts as lost
        evidence, exit 3 (BACK-2668). Other nouns keep the plugin_warning as disclosure only."""
        cls.discover()
        return [entry for entry in _discovery_notes.entries()
                if entry.get('code') == 'plugin_load_failed' and entry.get('kind') == 'rule']

    @classmethod
    def _discover_dir(cls, rules_dir: Path, module_prefix: str, external: bool = False):
        """
        Discover rules in a directory.

        Scans category subdirectories for rule modules, imports them,
        and registers valid rule classes in the registry.

        Args:
            rules_dir: Directory to search
            module_prefix: Module prefix for imports (e.g., "reveal.rules")
            external: True when rules_dir is outside the reveal package, so
                modules must be loaded by file path rather than imported
        """
        # Sorted: registration order is check's detection order, and raw
        # iterdir()/glob() order is the filesystem's, which differs between
        # checkouts and machines (BACK-1540).
        for subdir in sorted(rules_dir.iterdir()):
            # Skip non-directories and private directories
            if not subdir.is_dir() or subdir.name.startswith('_'):
                continue

            cls._discover_rules_in_category_dir(subdir, module_prefix, external)

    @classmethod
    def _discover_rules_in_category_dir(
        cls,
        category_dir: Path,
        module_prefix: str,
        external: bool = False
    ) -> None:
        """
        Discover all rules in a category directory.

        Args:
            category_dir: Category directory (e.g., rules/bugs/)
            module_prefix: Module prefix for imports (e.g., "reveal.rules")
            external: True when the directory is outside the reveal package
        """
        for module_file in sorted(category_dir.glob('*.py')):
            # Skip if not a rule module file (filters out utils.py, etc.)
            if not cls._is_rule_module_file(module_file):
                continue

            cls._try_load_and_register_rule(
                module_file, category_dir, module_prefix, external
            )

    @classmethod
    def _try_load_and_register_rule(
        cls,
        module_file: Path,
        category_dir: Path,
        module_prefix: str,
        external: bool = False
    ) -> None:
        """
        Attempt to load and register a single rule module.

        Args:
            module_file: Path to the rule module file
            category_dir: Category directory containing the file
            module_prefix: Module prefix for imports
            external: True when the module lives outside the reveal package
        """
        try:
            module_name = f"{module_prefix}.{category_dir.name}.{module_file.stem}"
            if external:
                module = cls._load_module_from_path(
                    module_file, f"{cls._EXTERNAL_MODULE_NAMESPACE}.{module_name}"
                )
            else:
                module = importlib.import_module(module_name)

            expected_class_name = module_file.stem
            rule_class = cls._extract_rule_class_from_module(
                module,
                expected_class_name
            )

            if rule_class:
                cls._register_rule_in_registry(rule_class)
            elif cls._should_warn_about_missing_rule_class(expected_class_name):
                _discovery_notes.note(
                    plugin_warning('rule_class_missing',
                                   f"rule module {to_posix(module_file)} has no rule class named "
                                   f"{expected_class_name}, so it was skipped",
                                   path=to_posix(module_file), rule=expected_class_name),
                    logging.WARNING, "File %s does not contain a valid rule class named %s",
                    module_file, expected_class_name)

        except Exception as e:  # boundary-ok: broad-except -- rule modules in the user/project rule dirs run arbitrary top-level code, so one broken plugin must not stop the others loading; a plugin_warning names the file, the traceback goes to debug
            cause = failure_of(e).cause
            _discovery_notes.note(
                plugin_warning('plugin_load_failed',
                               f"rule module {to_posix(module_file)} did not load ({cause}), so its rule did not run",
                               path=to_posix(module_file), kind='rule', reason=cause),
                logging.ERROR, "Failed to import rule from %s: %s", module_file, cause)
            logger.debug("Failed to import rule from %s", module_file, exc_info=True)

    @classmethod
    def _apply_select_filter(
        cls,
        rules: List[Type[BaseRule]],
        select: List[str]
    ) -> List[Type[BaseRule]]:
        """Apply select patterns filter to rules."""
        return [r for r in rules if cls._matches_patterns(r, select)]

    @classmethod
    def _apply_ignore_filter(
        cls,
        rules: List[Type[BaseRule]],
        ignore: List[str]
    ) -> List[Type[BaseRule]]:
        """Apply ignore patterns filter to rules."""
        return [r for r in rules if not cls._matches_patterns(r, ignore)]

    @classmethod
    def _apply_enabled_filter(
        cls,
        rules: List[Type[BaseRule]]
    ) -> List[Type[BaseRule]]:
        """Filter out disabled rules."""
        return [r for r in rules if r.enabled]

    @classmethod
    def unknown_patterns(cls, patterns: List[str]) -> List[str]:
        """The --select/--ignore patterns that match no registered rule (BACK-1605).

        A pattern that matches nothing filters to nothing, so a typo in --select read as
        "No issues found". Disabled, internal, user and project rules all count as known.
        """
        if not cls._discovered:
            cls.discover()
        return [p for p in patterns if not any(cls._matches_patterns(r, [p]) for r in cls._rules)]

    @classmethod
    def rules_not_loaded(cls, config: RevealConfig) -> bool:
        """Whether a rule that *config* may name is missing through no fault of it: its project's own rules are not
        trusted or belong to another project than the current folder's, or some rule module did not load."""
        if any(project_plugin_dir(root, 'rules') not in (None, cls._project_rules_dir) for root in config.plugin_roots):
            return True
        return any(entry.get('code') == 'rule_class_missing' or
                   (entry.get('code') == 'plugin_load_failed' and entry.get('kind') == 'rule')
                   for entry in _discovery_notes.entries())

    @classmethod
    def unknown_rules(cls, config: RevealConfig) -> List[Tuple[RuleWords, str]]:
        """``(where it is written, what is wrong)`` for each selection in *config*, every profile's included, that names
        a rule that does not exist: the --select/--ignore refusal, after the file and key or the variable."""
        if config.rule_words and not cls._discovered:
            cls.discover()
        found = []
        for named in config.rule_words:
            if named.use == 'settings':
                continue
            try:
                known_patterns(named.words, names_one=named.use == 'select' and bool(named.words))
            except ValueError as error:
                where = f"config {named.source}: {named.key}" if named.key else f"{named.source}={','.join(named.words)!r}"
                found.append((named, f"{where}: {error}"))
        return found

    @classmethod
    def require_known_rules(cls, config: RevealConfig, profile: Optional[str] = None, selects: bool = True) -> None:
        """Fail the request when a selection it reads from *config* (the *profile* named, else those every check reads,
        less ``select`` when not *selects*) names a rule that does not exist, as --select does (BACK-3258). A warning instead when the rule may be one that
        was not loaded (an untrusted clone must still be checkable), and for the settings of a rule that does not
        exist."""
        for named, problem in cls.unknown_rules(config):
            block = named.key.rpartition('.')[0]
            if block != f'profiles.{profile}' if profile else block.startswith('profiles.'):
                continue
            if named.use == 'select' and not selects:
                continue
            if not cls.rules_not_loaded(config):
                raise ConfigValidationError(f"{problem}; fix or {'remove that value' if named.key else f'unset {named.source}'}")
            cls._note_rule_words(named, f"{problem}; some of this project's own rules were not loaded, "
                                        "so it may be one of them")
        for named in config.rule_words:
            if named.use == 'settings' and named.words[0] not in cls._rules_by_code:
                cls._note_rule_words(named, f"config {named.source}: {named.key}: no rule has that code, "
                                            "so its settings were ignored")

    @classmethod
    def _setting_problems(cls, config: RevealConfig,
                          codes: Optional[Iterable[str]] = None) -> Iterator[Tuple[RuleWords, SettingProblem]]:
        """What is wrong with the rule settings in *config*, those of the rules *codes* only when given."""
        blocks = [named for named in config.rule_words if named.use == 'settings']
        if blocks and not cls._discovered:
            cls.discover()
        for named in blocks:
            code = named.words[0]
            if codes is None or code in codes:
                for problem in setting_problems(named, [rule for rule in cls._rules if rule.code == code]):
                    yield named, problem

    @classmethod
    def unusable_settings(cls, config: RevealConfig) -> List[Tuple[RuleWords, str]]:
        """``unknown_rules`` for the rule settings in *config* whose value the rule cannot use."""
        return [(named, problem.message) for named, problem in cls._setting_problems(config) if problem.fails]

    @classmethod
    def require_usable_settings(cls, config: RevealConfig, codes: Iterable[str],
                                reads: Callable[[str, str], bool] = lambda code, name: True) -> None:
        """Fail the request when a setting of one of the rules *codes* cannot be used and the answer *reads* it (the code,
        the setting's name); warn of a name that is none of theirs (BACK-3259)."""
        for named, problem in cls._setting_problems(config, codes):
            if problem.fails and not reads(named.words[0], problem.name):
                continue  # nothing reads it; reveal://config lists it
            if problem.fails:
                raise ConfigValidationError(f"{problem.message}; fix or remove that value")
            note_config_warning(
                config_warning('config_key_unknown', problem.message, rule=named.words[0], key=problem.name),
                logging.WARNING, "%s", problem.message)

    @staticmethod
    def _note_rule_words(named: RuleWords, message: str) -> None:
        note_config_warning(config_warning('config_schema_invalid', message, named.source, key=named.key),
                            logging.WARNING, "%s", message)

    @classmethod
    def runs_by_config(cls, rule_class: Type[BaseRule], file_config: Any,
                       profile: Optional[List[str]] = None) -> bool:
        """Whether the ``rules`` in effect for one file let *rule_class* run: the one reading of ``enabled`` (all rules'
        and the rule's own), ``disable`` and ``select``. Off wins. A rule that is off by default runs when its own
        ``enabled`` is true, or when ``select`` names its full code; a prefix never turns one on (L002 makes network
        requests). A *profile*'s selection stands for ``select``."""
        rules = file_config._config.get('rules', {})
        select = profile or _named(rules, 'select')
        if cls._turned_off(rule_class, rules):
            return False
        if not (_own_enabled(rules, rule_class) or rule_class.enabled):
            return rule_class.code in select
        return not select or cls._matches_patterns(rule_class, select)

    @classmethod
    def _turned_off(cls, rule_class: Type[BaseRule], rules: Dict[str, Any]) -> bool:
        """Whether a merged ``rules`` turns *rule_class* off, whatever is selected."""
        return (not rules.get('enabled', True) or cls._matches_patterns(rule_class, _named(rules, 'disable'))
                or _own_enabled(rules, rule_class) is False)

    @classmethod
    def _candidate_rules(cls, select: Optional[List[str]], ignore: Optional[List[str]],
                         file_config: Any) -> List[Type[BaseRule]]:
        """The rules one file's check goes through, the settings of those that run judged. Without a typed select the configured
        selection counts, the config's own or a profile's in its place. It may turn on a rule that is off by default;
        ``runs_by_config`` then judges each."""
        if not typed(select):
            cls.require_known_rules(file_config.settings, selects=not select)
        candidates = cls._apply_ignore_filter(cls._rules, ignore or [])
        if select:
            candidates = cls._apply_select_filter(candidates, select)
        codes = {r.code for r in candidates}
        if typed(select):
            cls.require_usable_settings(file_config.settings, codes)
            return candidates
        rules = file_config._config.get('rules', {})
        cls.require_usable_settings(file_config.settings, codes, reads=lambda code, _name: any(
            r.code == code and cls.runs_by_config(r, file_config, select) for r in candidates))
        named = select or _named(rules, 'select')
        return [r for r in candidates if r.enabled or r.code in named or _own_enabled(rules, r)]

    @classmethod
    def get_rules(
        cls,
        select: Optional[List[str]] = None,
        ignore: Optional[List[str]] = None
    ) -> List[Type[BaseRule]]:
        """
        Get filtered rules.

        Args:
            select: Rule patterns to include (e.g., ["B", "S701"])
            ignore: Rule patterns to exclude (e.g., ["C901"])

        Returns:
            List of rule classes
        """
        if not cls._discovered:
            cls.discover()

        rules = cls._rules.copy()

        if select:
            rules = cls._apply_select_filter(rules, select)
        if isinstance(select, ProfileSelection):  # what a file's config turns on is that file's (_candidate_rules)
            rules = [r for r in rules if r.enabled or r.code in select]

        if ignore:
            rules = cls._apply_ignore_filter(rules, ignore)

        if not select:
            rules = cls._apply_enabled_filter(rules)

        return rules

    @classmethod
    def effective_codes(
        cls,
        select: Optional[List[str]] = None,
        ignore: Optional[List[str]] = None
    ) -> FrozenSet[str]:
        """Codes of the rules ``get_rules(select, ignore)`` returns, resolved once per pair.

        A scan that asks "did rule X run" for every file (stats, overview) would otherwise
        filter the whole registry per question (BACK-2114). The memo lasts one host request
        (request_cache) and is only valid for the rule list it was resolved from: a forced
        rediscovery replaces the list, and a rule registered afterwards changes its length.
        """
        if not cls._discovered:
            cls.discover()
        key = (tuple(select) if select else None, tuple(ignore) if ignore else None, isinstance(select, ProfileSelection))
        entry = _effective_codes_cache.get(key)
        if entry is not None and entry[0] is cls._rules and entry[1] == len(cls._rules):
            return entry[2]
        codes = frozenset(r.code for r in cls.get_rules(select=select, ignore=ignore))
        _effective_codes_cache[key] = (cls._rules, len(cls._rules), codes)
        return codes

    @classmethod
    def codes_in_scope(cls, scope: Optional[RuleScope], in_effect: Optional[FileConfig] = None) -> List[str]:
        """Codes of the rules that declare *scope* and run by default, or by the config *in_effect*, sorted; None asks for
        the rules that declare no scope (BACK-1884)."""
        if not cls._discovered:
            cls.discover()
        return sorted(r.code for r in cls._rules if r.scope == scope
                      and (r.enabled if in_effect is None else cls.runs_by_config(r, in_effect)))

    @classmethod
    def codes_outside_scope(cls, scope: RuleScope) -> List[str]:
        """Codes of every registered rule that does not declare *scope*, sorted. A rule that
        declares no scope is outside every scope (BACK-1884)."""
        if not cls._discovered:
            cls.discover()
        return sorted(r.code for r in cls._rules if r.scope != scope)

    @classmethod
    def get_rule(cls, code: str) -> Optional[Type[BaseRule]]:
        """
        Get a specific rule by code.

        Args:
            code: Rule code (e.g., "B001")

        Returns:
            Rule class or None if not found
        """
        if not cls._discovered:
            cls.discover()

        return cls._rules_by_code.get(code)

    @classmethod
    def get_configured_rule(cls, code: str, file_path: str) -> Optional[BaseRule]:
        """
        Instantiate a rule with this file's .reveal.yaml config applied.

        Lets callers outside the check pipeline (e.g. stats/hotspots scoring)
        read a rule's *effective* threshold attributes (BACK-775) instead of
        hardcoding a second copy of the default, so a project only has to
        configure a threshold once.

        Args:
            code: Rule code (e.g., "C902")
            file_path: Path to file, used to resolve config precedence

        Returns:
            Configured rule instance, or None if the rule code is unknown
        """
        rule_class = cls.get_rule(code)
        if rule_class is None:
            return None
        file_config = config_for_file(Path(_as_checked(file_path)))
        # The caller reads what the rule declares; whether the rule runs, and how it grades, is check_file's to judge.
        cls.require_usable_settings(file_config.settings, {code}, reads=lambda _code, name: name not in COMMON)
        return cls._configured_rule(rule_class, file_config)

    @classmethod
    def _matches_patterns(cls, rule_class: Type[BaseRule], patterns: List[str]) -> bool:
        """
        Check if rule matches any of the given patterns.

        Supports progressive specificity:
        - "B" matches B001, B002, etc.
        - "B0" matches B001, B002, etc.
        - "B001" matches B001 exactly

        Args:
            rule_class: Rule class to check
            patterns: List of patterns (e.g., ["B", "S701"])

        Returns:
            True if rule matches any pattern
        """
        code = rule_class.code
        for pattern in patterns:
            # Exact match
            if code == pattern:
                return True
            # Prefix match (e.g., "B" matches "B001")
            if code.startswith(pattern):
                return True
            # Category match: the pattern names a RulePrefix value. The lookup is a dict
            # read, not RulePrefix(pattern), which raised and swallowed a ValueError for
            # every non-prefix pattern on every rule (BACK-2134). A pattern that is no
            # prefix matches by code only; unknown_patterns() is where it is disclosed.
            prefix = _RULE_PREFIX_BY_VALUE.get(pattern)
            if prefix is not None and getattr(rule_class, 'category', None) == prefix:
                return True

        return False

    @classmethod
    def list_rules(
        cls,
        select: Optional[List[str]] = None,
        category: Optional[RulePrefix] = None,
        include_disabled: bool = True,
        include_internal: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        List rules with metadata.

        Args:
            select: Filter by patterns (e.g., ["B", "S"])
            category: Filter by category
            include_disabled: When True (default), include opt-in/disabled rules so users
                can discover them. The enabled field in the returned dict indicates status.
            include_internal: When False (default), exclude rules that only ever apply to
                reveal's own source (rule_class.internal is True) from the listing — they
                can never fire against an external user's codebase.

        Returns:
            List of rule metadata dicts
        """
        if not cls._discovered:
            cls.discover()

        if select:
            rules = cls.get_rules(select=select)
        elif include_disabled:
            # Return all rules (enabled + disabled) so the listing is complete
            rules = sorted(cls._rules.copy(), key=lambda r: r.code)
        else:
            rules = cls.get_rules(select=None)

        if category:
            rules = [r for r in rules if r.category == category]

        if not include_internal:
            rules = [r for r in rules if not r.internal]

        sorted_rules = sorted(rules, key=lambda r: r.code)
        from .coverage import rule_row
        return [rule_row(rule_class) for rule_class in sorted_rules]

    @classmethod
    def _configured_rule(cls, rule_class: Type[BaseRule], file_config: Any,
                         test_layout: Optional[TestLayout] = None) -> BaseRule:
        """An instance of *rule_class* configured for one file: ``get_config``/``get_threshold`` read
        that file's config (overrides applied) instead of the cwd's (BACK-1571)."""
        rule = rule_class()
        rule._config = file_config
        rule.test_layout = test_layout
        return rule

    @classmethod
    def check_file(cls,
                   file_path: str,
                   structure: Optional[Dict[str, Any]],
                   content: str,
                   select: Optional[List[str]] = None,
                   ignore: Optional[List[str]] = None,
                   profile: Optional[Dict[str, float]] = None,
                   errors: Optional[List[Dict[str, str]]] = None,
                   coverage: Optional[List[Dict[str, Any]]] = None,
                   test_layout: Optional[TestLayout] = None) -> List[Detection]:
        """
        Run all applicable rules against a file.

        Args:
            file_path: Path to file
            structure: Parsed structure from analyzer
            content: File content
            select: Rules to include (CLI override)
            ignore: Rules to exclude (CLI override)
            profile: When given, accumulates each rule's wall-clock seconds into
                profile[rule.code] (BACK-540). A single real pass, not a serial
                A/B — a rule's cost lands on whichever call actually paid it
                (e.g. I002 gets charged for building its import graph on the
                file that first triggers it), so there is no cross-run cache
                state to contaminate the comparison.
            coverage: Optional execution ledger with run/skipped/failed and reasons.
                This reports rule execution, not completeness of internal fixture coverage.
            test_layout: Request-selected immutable file-role context for adopting rules.
                Does not alter other rules' configuration or project-index roots.
            errors: When given, a rule that raises during check() appends
                {"rule": code, "error": "..."} here instead of the crash being
                visible only in the stderr log (BACK-1083) — callers that want
                the failure surfaced in the check output contract pass a list;
                omitting it preserves the prior log-only behavior.

        Returns:
            List of all detections from all rules
        """
        if not cls._discovered:
            cls.discover()

        # BACK-1571: rules see the file the way a directory check shows it to them -- resolved
        # -- so a walk up for a project marker, .reveal.yaml or docs/ starts from the real
        # directory. The path as typed stopped at '.': `reveal check main.py` from inside a
        # package missed what `reveal check .` found. Detections still name the file as typed.
        spelled = file_path
        file_path = _as_checked(file_path)
        file_config = config_for_file(Path(file_path))

        rules = cls._candidate_rules(select, ignore, file_config)
        detections: List[Detection] = []

        for rule_class in rules:
            # Check if rule applies to this file (classmethod — no instantiation)
            if not rule_class.matches_target(file_path):
                record_coverage(coverage, rule_class.code, "skipped", "target does not match")
                continue

            # Check if rule is enabled by config (unless a typed select overrides)
            if not typed(select) and not cls.runs_by_config(rule_class, file_config, select):
                record_coverage(coverage, rule_class.code, "skipped", "disabled by config")
                logger.debug(
                    f"Rule {rule_class.code} disabled by config for {file_path}"
                )
                continue

            try:
                rule = cls._configured_rule(rule_class, file_config, test_layout)
                if profile is not None:
                    start = time.perf_counter()
                    rule_detections = rule.check(file_path, structure, content)
                    profile[rule_class.code] = profile.get(rule_class.code, 0.0) + (time.perf_counter() - start)
                else:
                    rule_detections = rule.check(file_path, structure, content)
                severity = file_config.get_rule_config(rule_class.code, 'severity')
                for detection in rule_detections:
                    if severity:  # every finding's, one the rule graded itself included
                        detection.severity = Severity(severity)
                    if detection.file_path == file_path:
                        detection.file_path = spelled
                detections.extend(rule_detections)
                record_rule_outcome(coverage, rule_class.code, rule.outcomes)
                num_issues = len(rule_detections)
                logger.debug(
                    f"Rule {rule_class.code} found {num_issues} issues in {file_path}"
                )
            except (TestLayoutValidationError, *CONFIG_FAILURES):
                # Selected policy, or a setting the rule reads, cannot silently become zero findings (BACK-2681).
                raise
            except Exception as e:  # boundary-ok: broad-except -- rule.check runs rules (including user plugins) over arbitrary files; one failing rule must not end the run, and it is recorded as a failed rule in coverage and the errors list, and logged at error (one line; traceback at debug)
                record_coverage(coverage, rule_class.code, "failed", f"{failure_cause(e)}")
                # One line for the user; the traceback goes to debug, or it reaches stderr
                # ahead of the command's own output (BACK-2256).
                logger.error(f"Rule {rule_class.code} failed on {file_path}: {failure_cause(e)}")
                logger.debug(f"Rule {rule_class.code} traceback for {file_path}", exc_info=True)
                if errors is not None:
                    errors.append({"rule": rule_class.code, "error": f"{failure_cause(e)}"})

        return detections


# Export main classes
__all__ = [
    'BaseRule',
    'Detection',
    'RulePrefix',
    'RuleScope',
    'RuleSetting',
    'Severity',
    'RuleRegistry',
    'CoverageTally',
    'coverage_report',
]


def _stripped(words: Iterable[str]) -> List[str]:
    """Rule codes and prefixes as they are matched: spaces and blanks dropped (a blank would match every rule)."""
    return [word.strip() for word in words if word.strip()]


def _named(rules: Dict[str, Any], key: str) -> List[str]:
    """What ``rules.select`` or ``rules.disable`` names, in a merged config."""
    return _stripped(rules.get(key, []))


def _own_enabled(rules: Dict[str, Any], rule_class: Type[BaseRule]) -> Optional[bool]:
    """``rules.<CODE>.enabled`` in a merged config; None when it is not set. A value that is neither true nor false counts
    as true: whether the rule runs hangs on it, so ``require_usable_settings`` fails the request."""
    block = rules.get(rule_class.code, {})
    return block['enabled'] is not False if 'enabled' in block else None


def known_patterns(words: Sequence[str], names_one: bool = False) -> List[str]:
    """*words* as patterns, or ``ValueError`` for one no rule matches and, with *names_one*, for none at all: the one
    judgment of a rule selection, typed or configured."""
    patterns = _stripped(words)
    unknown = RuleRegistry.unknown_patterns(patterns)
    if unknown:
        raise ValueError(f"unknown rule code or prefix: {', '.join(unknown)} "
                         "(reveal help://rules lists them)")
    if names_one and not patterns:
        raise ValueError(f"{','.join(words)!r} names no rule code or prefix (reveal help://rules lists them)")
    return patterns


def parse_rule_selection(value: str) -> List[str]:
    """The rules a typed --select or --ignore names, or ``ValueError`` for a pattern no rule matches (BACK-1605) and for a
    value that names none: an empty selection ran every rule (BACK-2886, BACK-3514)."""
    return known_patterns(value.split(','), names_one=True)
