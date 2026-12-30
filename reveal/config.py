"""Unified configuration system for reveal.

Supports multi-level precedence with deep merge semantics:
1. Command line flags (--select, --ignore, --config)
2. Environment variables (REVEAL_CONFIG, REVEAL_RULES_DISABLE)
3. Project config (.reveal.yaml - walks up directory tree)
4. User config (~/.config/reveal/config.yaml)
5. System config (/etc/reveal/config.yaml)
6. Built-in defaults (hardcoded in rules)

Configuration files are discovered by walking up the directory tree from the
target path until a config with root:true is found or the filesystem root.

YAML is the primary format. TOML support via pyproject.toml [tool.reveal] section.
"""

from .utils.request_cache import register_request_cache, in_host_request
from .utils.atomic_write import replacing
from .utils.config_root import config_file_is_root, folder_asked_about
from .utils.env_settings import (ENV_VARS, EnvVar, config_warning, env_on, env_text, parse_env_int,
                                 parse_env_switch)
from .utils.did_you_mean import did_you_mean
from .utils.invocation_log import record_warning
from pathlib import Path
import errno
import os
import sys
import logging
import json
import re
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple, Union, cast
from dataclasses import dataclass, replace
import functools
import hashlib
from contextvars import ContextVar

from .utils.nested import deep_merge, is_set
from .utils.path_utils import TestLayout, resolve_project_root, failure_of, search_parents_within_ceiling, to_posix
from .errors import ConfigLoadError, ConfigValidationError, TestLayoutValidationError, TestLayoutConfigError

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

import tomllib

logger = logging.getLogger(__name__)


# Source selectors: they choose which files are merged rather than setting a value.
NO_CONFIG_ENV = 'REVEAL_NO_CONFIG'
CUSTOM_CONFIG_ENV = 'REVEAL_CONFIG'

# The codes RevealConfig.require turns into a failure when an answer reads the setting; they are kept on
# the instance (reveal://config shows them) but never recorded as an answer's warning.
_FAILING_CODES = frozenset({'config_file_missing', 'config_load_failed'})
# The top-level keys whose readers go through RevealConfig.require: an invalid value of one fails the answer
# that reads it. Any other key's reader has no such check yet, so its invalid value stays a warning with the
# default used (BACK-2663) rather than vanishing; it joins here when its reader calls require (BACK-2677).
_REQUIRED_KEYS = frozenset({
    'root', 'ignore', 'rules', 'overrides', 'test_layout', 'architecture', 'health', 'profiles', 'display',
})
# Read from the user's own config file and no other (utils/updates.py): unread anywhere else.
_USER_FILE_KEYS = ('network',)

# The entries one RevealConfig load collects, set by RevealConfig.get around the load; each
# instance keeps them, and every get() of it records them in the running invocation.
_LoadNote = Tuple[Dict[str, Any], int, str, Tuple[Any, ...]]  # (entry, log level, log format, its args)
_LOAD_NOTES: ContextVar[Optional[List[_LoadNote]]] = ContextVar('reveal_config_load_notes', default=None)
# The invalid values one load met: (file or variable, top-level key, the entry that said it).
_InvalidValue = Tuple[str, str, Dict[str, Any]]
_LOAD_INVALID: ContextVar[Optional[List[_InvalidValue]]] = ContextVar('reveal_config_load_invalid', default=None)


def _note_invalid_value(source: str, key: str, entry: Dict[str, Any]) -> None:
    """Keep an invalid value for the load that met it: an answer that reads *key* fails (BACK-2677)."""
    invalid = _LOAD_INVALID.get()
    if invalid is not None:
        invalid.append((source, key, entry))


def _config_note(entry: Dict[str, Any], level: int, log_format: str, *log_args: Any) -> None:
    """Say a configuration problem: into the load that met it, which hands it to the invocation;
    into the running invocation for a reader outside a load; logged as before outside both."""
    notes = _LOAD_NOTES.get()
    if notes is not None:
        notes.append((entry, level, log_format, log_args))
    elif not record_warning(entry):
        logger.log(level, log_format, *log_args)


def note_config_warning(entry: Dict[str, Any], level: int, log_format: str, *log_args: Any) -> None:
    """A config reader outside the loader (a rule's settings) reports a problem it met."""
    _config_note(entry, level, log_format, *log_args)


def config_load_failed_warning(path: Path, why: str) -> Dict[str, Any]:
    return config_warning('config_load_failed',
                          f"config {to_posix(path)} could not be loaded ({why}): its settings were not applied, "
                          "so this run used the defaults for them", to_posix(path), reason=why)


def _missing_selected_message(path: str) -> str:
    return f"REVEAL_CONFIG names {to_posix(path)}, which does not exist; point it at a config file or unset it"


def require_selected_config() -> None:
    """A request selects its config file through ``REVEAL_CONFIG``; one that does not exist is an invalid request
    on every noun, whether or not its answer reads a setting (COMMAND_MODEL "Configuration failures", BACK-2677).
    The declared request path calls this before analysis; ``RevealConfig.require`` says the same to any reader."""
    if env_on(NO_CONFIG_ENV):
        return
    selected = env_text(CUSTOM_CONFIG_ENV)
    if selected and not os.path.exists(selected):
        raise ConfigValidationError(_missing_selected_message(selected))


# The env layer: the variables that set a config value, in the order applied. `_load_from_env` reads exactly
# these and reveal://config lists exactly these plus the two selectors above, so a variable cannot be read
# without being shown, nor shown without being read (BACK-2275; tests/test_config_sources_back2275.py checks
# both ways).
_ENV_LAYER: Tuple[EnvVar, ...] = tuple(row for row in ENV_VARS.values() if row.config_key)

CONFIG_ENV_VARS: Tuple[str, ...] = (NO_CONFIG_ENV, CUSTOM_CONFIG_ENV) + tuple(row.name for row in _ENV_LAYER)


def _parse_env_list(row: EnvVar, raw: str) -> Tuple[List[str], str]:
    return [part.strip() for part in raw.split(',')], ''


_ENV_PARSERS: Dict[str, Callable[[EnvVar, str], Tuple[Any, str]]] = {
    'list': _parse_env_list, 'switch': parse_env_switch, 'integer': parse_env_int}


def _env_layer_value(row: EnvVar, raw: str) -> Any:
    """The config value the env-layer variable *row* gives for *raw*; None, with the problem noted, when it is no value."""
    value, why = _ENV_PARSERS[row.kind](row, raw)
    if why:  # an answer that reads the key fails (BACK-2677)
        key = row.config_key[0]
        entry = config_warning('config_env_invalid', f"{row.name}={raw!r} {why}", row.name, key=key)
        _note_invalid_value(row.name, key, entry)
        _config_note(entry, logging.WARNING, "Invalid %s value: %s", row.name, raw)
    return value


def config_env_vars() -> Dict[str, str]:
    """The configuration variables that are set to a non-empty value, in CONFIG_ENV_VARS order."""
    return {name: value for name in CONFIG_ENV_VARS if (value := env_text(name))}


class RuleWords(NamedTuple):
    """Rule codes and prefixes as one setting names them. Which exist is the rule registry's to say
    (``RuleRegistry.require_known_rules``): this module only knows where they were written."""
    source: str  # the config file (POSIX), or the variable's name
    key: str     # 'rules.select', 'overrides.0.rules.disable', 'profiles.NAME.ignore'; '' for a variable
    use: str     # 'select', 'disable' (a profile calls it ignore), or 'settings' for a rule's own block
    words: Tuple[str, ...]
    settings: Optional[Dict[str, Any]] = None  # what a rule's own block sets


def _rule_words(source: str, config: Dict[str, Any]) -> Iterator[RuleWords]:
    """Every rule named in one config file."""
    blocks = [('rules', config.get('rules'))]
    blocks += [(f'overrides.{index}.rules', override.get('rules'))
               for index, override in enumerate(config.get('overrides', []))]
    for where, block in blocks:
        for name, value in (block or {}).items():
            if name in ('select', 'disable'):
                yield RuleWords(source, f'{where}.{name}', name, tuple(value))
            elif RULE_CODE.match(str(name)):
                yield RuleWords(source, f'{where}.{name}', 'settings', (name,), value)
    for profile, lists in config.get('profiles', {}).items():
        for name, use in (('select', 'select'), ('ignore', 'disable')):
            if name in lists:
                yield RuleWords(source, f'profiles.{profile}.{name}', use, tuple(lists[name]))


def _env_rule_words() -> Iterator[RuleWords]:
    """The rules ``REVEAL_RULES_SELECT`` and ``REVEAL_RULES_DISABLE`` name."""
    for row in _ENV_LAYER:
        raw = env_text(row.name)
        if raw is not None and row.config_key in (('rules', 'select'), ('rules', 'disable')):
            yield RuleWords(row.name, '', row.config_key[1], tuple(raw.split(',')))


@dataclass(frozen=True)
class ConfigSource:
    """One config file that was read into a RevealConfig (BACK-2275).

    *layer* is 'system', 'user', 'project' (a .reveal.yaml or a pyproject.toml [tool.reveal])
    or 'custom' (the file REVEAL_CONFIG names); *root* is its ``root: true``, *sets_layers* whether it
    declares ``architecture.layers`` (or an ``architecture`` no reader can use), *rule_words* the rules it names.
    """
    layer: str
    path: Path
    root: bool = False
    test_layout_json: Optional[str] = None
    test_layout_error: Optional[str] = None
    sets_layers: bool = False
    rule_words: Tuple[RuleWords, ...] = ()


def _capture_test_layout(config: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Freeze only this declaration while its layer is already in memory.

    JSON rejects YAML-only values and cycles; non-string mapping keys must also
    be rejected rather than coerced by JSON into selector field names.
    """
    if 'test_layout' not in config:
        return None, None
    value = config['test_layout']
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True, allow_nan=False)
        _validate_declaration_keys(value)
    except (TypeError, ValueError) as exc:
        return None, f'test_layout must contain JSON-compatible values and string keys ({type(exc).__name__})'
    return encoded, None


def _validate_declaration_keys(value: Any) -> None:
    """Called after JSON serialization has already rejected cycles and YAML types."""
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError('non-string key')
            _validate_declaration_keys(child)
    elif isinstance(value, list):
        for child in value:
            _validate_declaration_keys(child)


def _config_source(layer: str, path: Path, config: Dict[str, Any]) -> ConfigSource:
    raw, error = _capture_test_layout(config)
    return ConfigSource(layer, Path(os.path.abspath(path)), config_file_is_root(path), raw, error,
                        config.get('architecture') not in (None, {}, {'layers': []}),
                        tuple(_rule_words(to_posix(path), config)))


_ResolveKey = Union[Path, Tuple[str, Path]]  # absolute path, or (cwd, relative path)
_path_resolve_cache: Dict[_ResolveKey, Path] = {}


def _cached_resolve(path: Path) -> Path:
    """Resolve a path, caching the result to avoid repeated lstat chains.

    Path.resolve() traverses every path component via lstat to canonicalize
    symlinks. With many files and override patterns this adds up fast.

    A relative path is keyed with the cwd it was resolved in. Keyed alone ('.', 'build')
    it pinned the cwd of its first caller, so a process that changes directory (the test
    suite, any in-process host) got the first directory's config, and its ignore
    patterns, for every later '.' (BACK-1568).
    """
    key: _ResolveKey = path if path.is_absolute() else (os.getcwd(), path)
    resolved = _path_resolve_cache.get(key)
    if resolved is None:
        resolved = path.resolve()
        _path_resolve_cache[key] = resolved
    return resolved


@functools.lru_cache(maxsize=512)
def _compile_glob_regex(pattern: str) -> re.Pattern:
    """Compile an `overrides.files` glob to a regex anchored at both ends (cached).

    Patterns are fixed across a run, so each is compiled once. The segment rules are the
    `.gitignore` ones (`gitignore.glob_path_regex`); the anchoring is not: the pattern is matched
    against the whole project-relative path, so a pattern without `**` never matches deeper.
    """
    from .utils.gitignore import glob_path_regex
    return re.compile('^' + glob_path_regex(pattern) + '$', re.DOTALL)


def glob_match(path: Path, pattern: str) -> bool:
    """Match a project-relative path against an `overrides.files` glob.

    Supports:
    - * matches anything except /
    - ? matches any single character except /
    - [...] matches one character of the set, never /
    - ** as a whole segment matches zero or more path components (`a/**/b`, `**/b`, `a/**`)

    The pattern is anchored at the project root: `*.py` matches `b.py` but not `a/b.py`
    (write `**/*.py`). Unlike `ignore:` (`.gitignore` rules), a bare name does not match at
    any depth.

    Args:
        path: Path to match (relative to the project root)
        pattern: Glob pattern

    Returns:
        True if path matches pattern
    """
    path_str = str(path).replace(os.sep, '/')
    return _compile_glob_regex(pattern).match(path_str) is not None


# Keys whose reader validates them and fails the request naming the config file, so a schema
# failure there is only reported: test_layout (TestLayoutValidationError) and architecture
# (LayerConfig.from_dict, BACK-1059). Every other invalid value falls back to its default (BACK-2663).
_SELF_VALIDATED_KEYS = ('test_layout', 'architecture')

# What a rule code looks like: a rule module's file name, and the name of a rule's own block under ``rules``.
RULE_CODE = re.compile(r'^[A-Z]+[0-9]+$')

_RULE_BLOCK = {"type": "object"}  # what it may set is the rule's to say (rules/settings.py)
_PROFILE_NAME = {"type": "string"}  # ``--profile`` names it as text; YAML reads 2024 and yes as something else
_RULES_SCHEMA = {  # ``rules``, and an override's ``rules``
    "type": "object",
    "properties": {
        "enabled": {"type": "boolean"},
        "disable": {"type": "array", "items": {"type": "string"}},
        "select": {"type": "array", "items": {"type": "string"}},
    },
    # Any other name is a rule's own block. propertyNames, not patternProperties, which raises on a name YAML
    # reads as a number.
    "propertyNames": {"type": "string", "pattern": f"^(enabled|disable|select)$|{RULE_CODE.pattern}"},
    "additionalProperties": _RULE_BLOCK,
}

# JSON Schema for .reveal.yaml validation: every key something reads, and no other (BACK-3266;
# tests/test_config_keys_back3266.py holds it to that).
CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "root": {"type": "boolean"},
        "ignore": {
            "type": "array",
            "items": {"type": "string"}
        },
        "rules": _RULES_SCHEMA,
        "overrides": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["files"],
                "properties": {
                    "files": {"type": "string"},
                    "rules": _RULES_SCHEMA
                },
                "additionalProperties": False
            }
        },
        "architecture": {
            "type": "object",
            "properties": {
                "layers": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "paths"],
                        "properties": {
                            "name": {"type": "string"},
                            "paths": {"type": "array"},
                            "allow_imports": {"type": "array", "items": {"type": "string"}},
                            "deny_imports": {"type": "array", "items": {"type": "string"}}
                        }
                    }
                }
            }
        },
        "test_layout": {
            "type": "object",
            "properties": {"additional_paths": {"type": "array", "items": {"type": "string", "minLength": 1}}},
            "additionalProperties": False,
        },
        "health": {  # `reveal health --all` reads health.targets
            "type": "object",
            "properties": {"targets": {"type": "array", "items": {"type": "string"}}},
            "additionalProperties": False,
        },
        "display": {
            "type": "object",
            "properties": {
                "breadcrumbs": {"type": "boolean"}
            },
            "additionalProperties": False
        },
        "network": {
            "type": "object",
            "properties": {
                "no_update_check": {"type": "boolean"}
            },
            "additionalProperties": False
        },
        "profiles": {
            "type": "object",
            "propertyNames": _PROFILE_NAME,
            "additionalProperties": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "select": {"type": "array", "items": {"type": "string"}},
                    "ignore": {"type": "array", "items": {"type": "string"}}
                },
                "additionalProperties": False
            }
        }
    },
    "additionalProperties": False
}


def _unknown_names(error: Any) -> List[Tuple[str, List[str]]]:
    """``(name, the names known beside it)`` for each name the schema *error* says is not a setting; [] when the error
    is about a value."""
    if error.schema is not _PROFILE_NAME and 'propertyNames' in error.absolute_schema_path:
        return [(str(error.instance), list(_RULES_SCHEMA['properties']))]
    if error.validator == 'additionalProperties':
        known = list(error.schema['properties'])
        return [(str(name), known) for name in error.instance if name not in known]
    return []


def _value_problem(error: Any) -> str:
    """What the schema *error* says is wrong with a value; '' for the value of a name that is itself no setting."""
    if error.schema is _PROFILE_NAME:
        return f'the name {error.instance} is not text; quote it'
    if error.schema is not _RULE_BLOCK:
        return str(error.message)
    if not RULE_CODE.match(str(error.absolute_path[-1])):
        return ''
    hint = '; to turn a rule off, list it in rules.disable' if error.instance is False else ''
    return f"{error.instance!r} is not a mapping of the rule's settings{hint}"


def _lookup_rule_config(config: Dict[str, Any], rule_code: str, key: str,
                        default: Optional[Any] = None) -> Any:
    """Get configuration value for a rule from a config dict."""
    rules = config.get('rules', {})
    rule_config = rules.get(rule_code, {})
    return rule_config.get(key, default)


@dataclass
class Override:
    """Per-directory configuration override."""

    files_pattern: str
    config: Dict[str, Any]

    def matches(self, file_path: Path, project_root: Optional[Path] = None) -> bool:
        """Check if this override matches the given file path.

        Args:
            file_path: File to check
            project_root: Project root for relative matching

        Returns:
            True if pattern matches file_path
        """
        if project_root:
            try:
                # Resolve both paths to handle symlinks consistently (macOS /var vs /private/var)
                resolved_file = _cached_resolve(file_path)
                resolved_root = _cached_resolve(project_root)
                rel_path = resolved_file.relative_to(resolved_root)
            except ValueError:
                rel_path = file_path
        else:
            rel_path = file_path

        # Use glob_match for proper ** support
        return glob_match(rel_path, self.files_pattern)


@dataclass
class FileConfig:
    """Configuration effective for a specific file (after applying overrides)."""

    _config: Dict[str, Any]
    _file_path: Path
    settings: 'RevealConfig'  # the config it was taken from

    def get_rule_config(self, rule_code: str, key: str, default: Optional[Any] = None) -> Any:
        """Get configuration value for a specific rule.

        Args:
            rule_code: Rule code (e.g., "E501")
            key: Config key (e.g., "max_length")
            default: Default value if not set

        Returns:
            Config value or default
        """
        return _lookup_rule_config(self._config, rule_code, key, default)


class RevealConfig:
    """Unified configuration manager with multi-level precedence."""

    # Config instances share a project anchor but may discover different nested layers.
    # Cache each discovery directory and CLI override set until the request resets it.
    _cache: Dict[Tuple[Path, Path, str, bool, Tuple[Tuple[str, str], ...], Optional[str], Optional[str]],
                 'RevealConfig'] = {}

    @classmethod
    def reset_request_cache(cls) -> None:
        """Start a host request with fresh config discovery and merged values.

        Long-lived hosts call this at their serialized request boundary. Config
        instances and root discovery are reused within the request, so edits,
        additions, removals and root:true changes are visible on the next one.
        Analysis, grammar and disk caches have separate owners and lifetimes.
        """
        global _config
        cls._cache.clear()
        _path_resolve_cache.clear()
        _config = None

    # Path resolution is handled by module-level _cached_resolve() (shared with
    # FileConfig.matches) so there is no separate _resolve_cache here.

    def __init__(self, merged_config: Dict[str, Any], project_root: Optional[Path] = None):
        """Initialize with merged configuration.

        Args:
            merged_config: Final merged configuration dict
            project_root: Project root directory (where root:true config lives)
        """
        self._config = merged_config
        self._project_root = project_root or Path.cwd()
        # Where a rule this config names may be kept (``<folder>/.reveal/rules``); the first is where the run's own are.
        self.plugin_roots: Tuple[Path, ...] = (self._project_root,)
        # (config file, why) for each file that exists but could not be loaded, so its
        # settings are NOT in this config; ``check`` discloses them (BACK-1857).
        self.load_failures: List[Tuple[str, str]] = []
        # The config_warning entries its load met (BACK-2659), recorded by every get().
        self.warnings: List[Dict[str, Any]] = []
        # The files that were read into this config, lowest precedence first (BACK-2275).
        self.sources: List[ConfigSource] = []
        # Every rule those files and the REVEAL_RULES_* variables name (BACK-3258).
        self.rule_words: Tuple[RuleWords, ...] = ()
        self._selected_custom_config: Optional[str] = None
        self._selected_custom_failure: Optional[str] = None
        self._selected_custom_missing = False
        # (file or variable, top-level key, entry) for each value that failed the schema (BACK-2677).
        self.invalid_values: List[_InvalidValue] = []
        self._overrides = self._parse_overrides()

    def require(self, *keys: str) -> None:
        """Fail the request when a setting it reads could not be used (COMMAND_MODEL "Configuration failures",
        BACK-2677). Every answer-reading accessor calls this with the top-level keys it reads.

        ``REVEAL_CONFIG`` naming no file is an invalid request (exit 2) whatever is read; a config file that
        exists but could not be read or parsed leaves every setting unknown (exit 3); a value of a read key
        that failed the schema is an invalid request naming the file and key (exit 2). Never a fallback to
        the defaults: ``ignore: 5`` used to walk the trees the user meant to hide and exit 0.
        """
        if self._selected_custom_missing:
            raise ConfigValidationError(_missing_selected_message(self._selected_custom_config or ''))
        if self.load_failures:
            path, why = self.load_failures[0]
            more = f" (and {len(self.load_failures) - 1} more config file(s))" if len(self.load_failures) > 1 else ''
            raise ConfigLoadError(f"config {to_posix(path)} could not be loaded ({why}){more}, so the settings in it "
                                  "are unknown; fix the file, or set REVEAL_NO_CONFIG=1 to run without config")
        for source, key, entry in self.invalid_values:
            if key in keys or key == 'root':  # the root is where every other setting is found and matched from
                raise ConfigValidationError(f"{entry['message']}; fix or remove that value"
                                            if entry['message'].startswith('config ') else
                                            f"{entry['message']}; fix or unset {source}")

    def apply_test_layout(self, layout: TestLayout) -> TestLayout:
        """Bind the highest present declaration eligible for the selected anchor.

        Sources are already in low-to-high precedence order. A root-local empty
        list replaces lower additions independently of global list merging.
        """
        self.require('test_layout')
        self._require_test_layout_sources(layout)
        selected = self._test_layout_source(layout)
        if selected is None:
            return layout
        if selected.test_layout_error:
            raise TestLayoutValidationError(selected.test_layout_error)
        block = json.loads(selected.test_layout_json or 'null')
        if not isinstance(block, dict) or set(block) != {'additional_paths'}:
            raise TestLayoutValidationError('test_layout must be a mapping with additional_paths')
        try:
            paths = TestLayout.normalize_additional_paths(block['additional_paths'])
        except ValueError as exc:
            raise TestLayoutValidationError(str(exc)) from exc
        digest = hashlib.sha256((selected.test_layout_json or '').encode('utf-8')).hexdigest()
        return replace(layout, additional_paths=paths,
                       declaration=(selected.layer, to_posix(selected.path), digest))

    def _require_test_layout_sources(self, layout: TestLayout) -> None:
        """A failed eligible read cannot establish that the policy was absent."""
        if self._selected_custom_failure:
            raise TestLayoutConfigError(f'Required test_layout configuration could not be loaded: {self._selected_custom_failure}')
        for path, why in self.load_failures:
            source = Path(path)
            if (source.parent == layout.anchor and source.name in ('.reveal.yaml', 'pyproject.toml')):
                raise TestLayoutConfigError(f'Required test_layout configuration could not be loaded: {why}')

    def _test_layout_source(self, layout: TestLayout) -> Optional[ConfigSource]:
        """Select from captured layers, also shared by configuration inspection."""
        selected = None
        for source in self.sources:
            if source.layer != 'custom' and not (source.layer == 'project' and source.path.parent == layout.anchor):
                continue
            if source.test_layout_error is not None:
                selected = source
            elif source.test_layout_json is not None:
                block = json.loads(source.test_layout_json)
                if not isinstance(block, dict) or block:
                    selected = source
        return selected

    def inspect_test_layout(self, layout: TestLayout) -> Dict[str, Any]:
        """Describe only declarations actually read by this config instance."""
        effective = self.apply_test_layout(layout)
        selected = self._test_layout_source(layout)
        declarations = []
        for source in self.sources:
            if source.test_layout_json is None and source.test_layout_error is None:
                continue
            eligible = source.layer == 'custom' or (source.layer == 'project' and source.path.parent == layout.anchor)
            declarations.append({'layer': source.layer, 'path': to_posix(source.path),
                                 'status': 'selected' if source is selected else ('eligible' if eligible else 'ignored'),
                                 'value': json.loads(source.test_layout_json) if source.test_layout_json is not None else None,
                                 'invalid_capture': source.test_layout_error})
        return {'inspection_scope': 'current_directory', 'effective': effective.as_dict(Path.cwd()),
                'declarations': declarations}

    @classmethod
    def require_conventional_test_layout(cls, path: Path, operation: str) -> None:
        """Decline an unsupported configured filter only at its adopting operation."""
        target = path.resolve()
        layout = TestLayout.for_path(target, fallback_root=target)
        layout = cls.get(layout.anchor).apply_test_layout(layout)
        if layout.additional_paths:
            raise TestLayoutValidationError(
                f'{operation} does not yet support test_layout.additional_paths; '
                'use imports/overview for configured test-support policy')

    def _parse_overrides(self) -> List[Override]:
        """Parse override sections into Override objects."""
        overrides = []
        for override in self._config.get('overrides', []):
            overrides.append(Override(
                files_pattern=override['files'],
                config=override
            ))
        return overrides

    @classmethod
    def get(cls,
            start_path: Optional[Path] = None,
            cli_overrides: Optional[Dict[str, Any]] = None,
            no_config: bool = False,
            anchor: Optional[Path] = None) -> 'RevealConfig':
        """Get or create config for a discovery directory and actual loader inputs.

        Args:
            start_path: Starting path for config discovery (default: cwd)
            cli_overrides: Command-line overrides (highest precedence)
            no_config: If True, skip all config files (defaults, environment variables and *cli_overrides* apply)
            anchor: Where patterns match from when nothing says where the project starts (default: *start_path*)

        Environment variables:
            REVEAL_NO_CONFIG: On (1, true, yes, on) skips all config files, as *no_config* does
            REVEAL_CONFIG: Path to a specific config file to load instead of discovery

        Returns:
            RevealConfig instance
        """
        no_config = no_config or env_on(NO_CONFIG_ENV)

        if start_path is None:
            start_path = Path.cwd()

        # Normalize to absolute path (module-level _cached_resolve avoids repeated lstat chains)
        start_path = _cached_resolve(start_path)
        if start_path.is_file():
            start_path = start_path.parent

        selected_custom = env_text(CUSTOM_CONFIG_ENV) if not no_config else None

        project_root = cls._find_project_root(start_path, no_config)
        # Make cli_overrides hashable by converting to JSON string
        cli_key = json.dumps(cli_overrides or {}, sort_keys=True)
        env_key, custom_identity, user_identity = cls._cache_inputs()
        cache_key = (project_root or anchor or start_path, start_path, cli_key, no_config, env_key, custom_identity, user_identity)
        cached = cls._cache.get(cache_key)
        if cached is not None:
            cached._record_warnings()
            return cached

        instance = cls._load_instance(start_path, project_root, cli_overrides, no_config, anchor)
        instance._note_selected_custom(selected_custom)
        cls._cache[cache_key] = instance
        return instance

    @classmethod
    def _load_instance(cls, start_path: Path, project_root: Optional[Path], cli_overrides: Optional[Dict[str, Any]],
                       no_config: bool, anchor: Optional[Path] = None) -> 'RevealConfig':
        """Load and merge the configs for *start_path* into a new instance, with the problems the
        load met kept on it (``warnings``) and recorded in the running invocation. Without a declared or git
        *project_root*, its patterns match from the topmost config file read, else from *anchor*."""
        failures: List[Tuple[str, str]] = []
        sources: List[ConfigSource] = []
        notes: List[_LoadNote] = []
        invalid: List[_InvalidValue] = []
        token, invalid_token = _LOAD_NOTES.set(notes), _LOAD_INVALID.set(invalid)
        try:
            merged = cls._load_and_merge(start_path, cli_overrides, no_config, failures, sources)
        finally:
            _LOAD_NOTES.reset(token)
            _LOAD_INVALID.reset(invalid_token)
        instance = cls(merged, project_root or cls._topmost_read(start_path, sources) or anchor or start_path)
        instance.load_failures = failures
        instance.invalid_values = invalid
        instance.warnings = [entry for entry, _level, _format, _args in notes]
        for entry, level, log_format, log_args in notes:
            if instance._fails(entry):
                continue  # require() fails the answer that reads it (BACK-2677)
            if not record_warning(entry):  # outside an invocation: logged once per load, as before
                logger.log(level, log_format, *log_args)
        instance.sources = sources
        if project_root is None:  # a file above the project moves what patterns match from, not whose code runs
            instance.plugin_roots = (start_path, *(_cached_resolve(source.path.parent) for source in sources
                                                   if source.layer in ('project', 'custom')))
        instance.rule_words = (*(words for source in sources for words in source.rule_words), *_env_rule_words())
        return instance

    def _note_selected_custom(self, selected: Optional[str]) -> None:
        """Remember the ``REVEAL_CONFIG`` file this config selected and, when it was not read, whether it is missing
        (an invalid request) or failed to load (unknown settings), whatever the environment says later."""
        self._selected_custom_config = os.path.abspath(selected) if selected else None
        if selected and not any(source.layer == 'custom' for source in self.sources):
            failed = next((why for path, why in self.load_failures if path == selected), None)
            self._selected_custom_missing = failed is None
            self._selected_custom_failure = failed or 'FileNotFoundError: selected configuration file was not found'

    def _fails(self, entry: Dict[str, Any]) -> bool:
        """Whether *entry* is a setting require() turns into a failure rather than a warning."""
        return entry.get('code') in _FAILING_CODES or any(entry is said for _s, _k, said in self.invalid_values)

    def _record_warnings(self) -> None:
        """Record this config's problems in the running invocation (once per invocation however
        many get() calls reach it, and whichever request filled the cache)."""
        for entry in self.warnings:
            if not self._fails(entry):
                record_warning(entry)

    @classmethod
    def _cache_inputs(cls) -> Tuple[Tuple[Tuple[str, str], ...], Optional[str], Optional[str]]:
        """Host contexts snapshot on first use; direct calls have no reset boundary.

        Only actual loader inputs separate direct-call contexts. abspath binds a
        relative selector to cwd lexically, without reading or resolving aliases.
        """
        if in_host_request():
            return (), None, None
        custom = env_text(CUSTOM_CONFIG_ENV)
        custom_identity = os.path.abspath(custom) if custom else None
        user_identity = os.path.abspath(cls._get_user_config_path()) if not custom else None
        return tuple(config_env_vars().items()), custom_identity, user_identity

    @classmethod
    def _find_project_root(cls, start_path: Path, no_config: bool = False) -> Optional[Path]:
        """Find project root (where a ``root: true`` config lives, or the git root).

        BACK-612: uses the shared, ceiling-bounded resolver — tier 0
        a config's ``root: true`` then tier 2 VCS root — the same two tiers
        config has always used, but with the *correct* unsafe-root ceiling
        (``is_unsafe_scan_root`` + mount boundary) instead of the stale hand-
        copied ``{/, /tmp, /var, /var/tmp}`` frozenset it carried (missing
        ``$HOME``/``/usr``/macOS-symlink cases). The package-marker tier is
        deliberately left off: a config-hierarchy boundary is a distinct
        question from "nearest import package" — a bare ``pyproject.toml`` is
        not a config root. None when nothing matches: ``_load_instance`` then
        anchors at the topmost config file read. The resolver caches the climb per
        directory.
        """
        return resolve_project_root(
            start_path,
            honor_reveal_root=not no_config,  # a file that is not read declares nothing
            use_package_markers=False,
            use_vcs=True,
        )

    @staticmethod
    def _topmost_read(start_path: Path, sources: List[ConfigSource]) -> Optional[Path]:
        """The highest folder on the way up from *start_path* that holds a config file read for it, a project's own or the
        one ``REVEAL_CONFIG`` names; None when none does. The climb ends where every root search does, so a file in the
        home folder does not make that the project (BACK-3262)."""
        folders = {_cached_resolve(source.path.parent)
                   for source in sources if source.layer in ('project', 'custom')}
        for folder in sorted(folders, key=lambda folder: len(folder.parts)):
            if search_parents_within_ceiling(start_path, folder.__eq__):
                return folder
        return None

    @classmethod
    def _load_and_merge(cls,
                        start_path: Path,
                        cli_overrides: Optional[Dict[str, Any]] = None,
                        no_config: bool = False,
                        failures: Optional[List[Tuple[str, str]]] = None,
                        sources: Optional[List[ConfigSource]] = None) -> Dict[str, Any]:
        """Load all configs and merge with precedence rules.

        *failures* collects ``(path, why)`` for each config file that exists but could not
        be loaded (BACK-1857); *sources* collects each file that was read, lowest precedence
        first (BACK-2275).

        Precedence (high to low):
        1. CLI overrides
        2. Environment variables
        3. REVEAL_CONFIG custom file (if specified)
        4. Project configs (walk up tree)
        5. User config
        6. System config
        7. Built-in defaults
        """
        configs: List[Dict[str, Any]] = []
        read: List[ConfigSource] = sources if sources is not None else []

        if not no_config:
            # Check for REVEAL_CONFIG environment variable
            custom_config_path = env_text(CUSTOM_CONFIG_ENV)

            if custom_config_path:
                # Load only the specified config file
                custom_config, why = cls._read_layer('custom', Path(custom_config_path),
                                                     configs, read, failures)
                if custom_config is None and why is None:
                    _config_note(config_warning(
                        'config_file_missing',
                        f"REVEAL_CONFIG names {to_posix(custom_config_path)}, which does not exist: "
                        "no config file was read, so this run used the defaults",
                        to_posix(custom_config_path)),
                        logging.WARNING, "REVEAL_CONFIG specified but file not found: %s", custom_config_path)
            else:
                # Normal config discovery: 1. system config, 2. user config
                cls._read_layer('system', Path('/etc/reveal/config.yaml'), configs, read, failures)
                cls._read_layer('user', cls._get_user_config_path(), configs, read, failures)

                # 3. Project configs (walk up from start_path)
                project_read: List[ConfigSource] = []
                project_configs = cls._discover_project_configs(start_path, failures, project_read)
                configs.extend(reversed(project_configs))  # Reverse so nearest is last
                read.extend(reversed(project_read))

        # 4. Environment variables (always loaded, even with REVEAL_CONFIG or REVEAL_NO_CONFIG)
        env_config = cls._load_from_env(cli_overrides)
        if env_config:
            configs.append(env_config)

        # 5. CLI overrides (highest precedence)
        if cli_overrides:
            configs.append(cli_overrides)

        # Merge all configs (later configs override earlier)
        merged: Dict[str, Any] = {}
        for config in configs:
            merged = deep_merge(merged, config)

        return merged

    @classmethod
    def _read_layer(cls, layer: str, path: Path, configs: List[Dict[str, Any]],
                    read: List[ConfigSource], failures: Optional[List[Tuple[str, str]]]
                    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Load one config file: record it in *read* when it loads (an empty file included)
        and add it to *configs* when it sets anything. Returns ``_load_file_outcome``'s pair."""
        config, why = cls._load_file_outcome(path, failures)
        if config is not None:
            read.append(_config_source(layer, path, config))
        if config:
            configs.append(config)
        return config, why

    @classmethod
    def _try_load_pyproject_reveal(cls, pyproject: Path,
                                   failures: Optional[List[Tuple[str, str]]] = None) -> Optional[Dict[str, Any]]:
        """Load [tool.reveal] section from a pyproject.toml, returning None on error (which
        is recorded in *failures*: an unreadable pyproject.toml hides its [tool.reveal])."""
        if not os.path.exists(pyproject):  # unsearchable directory: no config (BACK-3015)
            return None
        try:
            with open(pyproject, 'rb') as f:
                data = tomllib.load(f)
            tool = data.get('tool', {})
            section = tool.get('reveal') if isinstance(tool, dict) else None
            if section is None:
                return None
            if not isinstance(section, dict):  # read like a .reveal.yaml: a mapping, schema-checked (BACK-2663)
                raise ValueError(f"[tool.reveal] must be a table, not {type(section).__name__}")
            cls._validate_config_schema(section, pyproject)
            return section
        except (OSError, ValueError) as e:  # unreadable, or tomllib.TOMLDecodeError / UnicodeDecodeError
            cause = failure_of(e).cause
            _config_note(config_load_failed_warning(pyproject, cause), logging.DEBUG, "Failed to load %s: %s", pyproject, e)
            if failures is not None:
                failures.append((str(pyproject), cause))
            return None

    @classmethod
    def _discover_project_configs(cls, start_path: Path,
                                  failures: Optional[List[Tuple[str, str]]] = None,
                                  sources: Optional[List[ConfigSource]] = None) -> List[Dict[str, Any]]:
        """Walk up directory tree finding .reveal.yaml files.

        *sources* collects a ConfigSource for each file read, in walk order (nearest first).

        Returns:
            List of configs from start_path upward (nearest first)
        """
        configs = []
        current = start_path

        while current != current.parent:
            # Check .reveal.yaml first. os.path.exists, not Path.exists: in a directory the user
            # cannot search, no config can be read, and Path.exists raised PermissionError (BACK-3015);
            # whatever then reads that directory discloses the loss.
            config_file = current / '.reveal.yaml'
            if os.path.exists(config_file):
                config, _why = cls._load_file_outcome(config_file, failures)
                if config is not None and sources is not None:
                    sources.append(_config_source('project', config_file, config))
                if config:
                    configs.append(config)
                if config_file_is_root(config_file):
                    break

            pyproject = current / 'pyproject.toml'
            pyproject_config = cls._try_load_pyproject_reveal(pyproject, failures)
            if isinstance(pyproject_config, dict) and sources is not None:
                sources.append(_config_source('project', pyproject, pyproject_config))
            if pyproject_config:
                configs.append(pyproject_config)
            if config_file_is_root(pyproject):
                break

            current = current.parent

        return configs

    @classmethod
    def _validate_config_schema(cls, config: Dict[str, Any], path: Path) -> None:
        """Validate config against the schema if jsonschema is available (never raises).

        A value that fails the schema is removed here, so no reader meets a shape it cannot read
        (``ignore: 5`` crashed every walking noun with a traceback, BACK-2663), and kept as an invalid
        value: an answer that reads its key fails, exit 2 naming the file and key (``require``,
        BACK-2677), never a silent fallback to the default. A name the schema does not know, at any level, is only
        a ``config_schema_invalid`` warning (nothing reads it), and a key whose reader validates it and
        fails the request naming the file (``_SELF_VALIDATED_KEYS``) keeps that.

        Validation repeats until nothing more is removed: dropping a required value (an override's
        ``files: 5``) leaves its object invalid, and the next pass drops the object too.
        """
        try:
            import jsonschema  # deferred: ~25 ms, and only a run that finds a config file validates
        except ImportError:
            return
        # jsonschema.validate() re-checks CONFIG_SCHEMA against the metaschema on every
        # call (~20 ms, once per config file); the schema is ours and tests check it once.
        validator = jsonschema.validators.validator_for(CONFIG_SCHEMA)(CONFIG_SCHEMA)
        said: set = set()
        if os.path.abspath(path) != os.path.abspath(cls._get_user_config_path()):
            for name in _USER_FILE_KEYS:
                if name in config:
                    cls._note_unread(path, name, "read only from the user's own config file", said)
        while True:
            removed = cls._schema_pass(validator, config, path, said)
            if not removed:
                return
            # Deepest and highest list index first, so an earlier removal never moves a later one.
            for where in sorted(removed, key=lambda parts: [(1, p) if isinstance(p, int) else (0, str(p)) for p in parts],
                                reverse=True):
                container: Any = config
                for part in where[:-1]:
                    container = container[part]
                del container[where[-1]]

    @staticmethod
    def _note_unread(path: Path, key: str, why: str, said: set) -> None:
        """Say once that nothing reads *key* in the file *path*."""
        message = f"config {to_posix(path)}: {key}: {why}, so it was ignored"
        if message not in said:
            said.add(message)
            _config_note(config_warning('config_schema_invalid', message, to_posix(path), key=key),
                         logging.WARNING, "%s", message)

    @classmethod
    def _schema_pass(cls, validator: Any, config: Dict[str, Any], path: Path, said: set) -> List[List[Any]]:
        """One validation pass: note each problem not already *said*, and return the paths of the
        values that fall back to their defaults."""
        removed: List[List[Any]] = []
        for error in validator.iter_errors(config):
            where = [*error.absolute_path, *([error.instance] if error.schema is _PROFILE_NAME else [])]
            unknown = _unknown_names(error)
            for name, known in unknown:
                cls._note_unread(path, '.'.join(map(str, [*where, name])),
                                 f"not a setting reveal reads{did_you_mean(name, known)}", said)
            problem = '' if unknown else _value_problem(error)
            if not problem:
                continue
            key = '.'.join(str(part) for part in where)
            invalid = bool(where) and where[0] not in _SELF_VALIDATED_KEYS
            required = invalid and where[0] in _REQUIRED_KEYS
            message = (f"config {to_posix(path)}: {key}: {problem}; that value was ignored and its default used"
                       if invalid and not required else f"config {to_posix(path)}: {key}: {problem}")
            if message not in said:
                said.add(message)
                entry = config_warning('config_schema_invalid', message, to_posix(path), key=key)
                if required:  # its reader fails the answer (BACK-2677)
                    _note_invalid_value(to_posix(path), str(where[0]), entry)
                _config_note(entry, logging.WARNING, "Invalid config in %s: %s", path, problem)
            if invalid and where not in removed:
                removed.append(where)
        return removed

    @classmethod
    def _load_file(cls, path: Path) -> Optional[Dict[str, Any]]:
        """Load and validate a config file; None when absent or unloadable."""
        return cls._load_file_outcome(path)[0]

    @classmethod
    def _load_file_outcome(cls, path: Path,
                           failures: Optional[List[Tuple[str, str]]] = None
                           ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """``(config, failure)``: *failure* is why a file that exists could not be loaded
        (also appended to *failures*), None when it loaded or is simply absent. A caller must
        not read a None config with a failure as "no config here" (BACK-1857)."""
        if not os.path.exists(path):  # unsearchable directory: no config (BACK-3015)
            return None, None
        if not yaml:
            why = 'PyYAML is not installed'
            _config_note(config_load_failed_warning(path, why), logging.WARNING, "PyYAML not installed, cannot load %s", path)
        else:
            try:
                config = _read_yaml_mapping(path)
                if config:
                    cls._validate_config_schema(config, path)
                return config, None
            except (OSError, ValueError, yaml.YAMLError) as e:  # unreadable, not UTF-8, or not YAML
                why = _unreadable_reason(e)
                _config_note(config_load_failed_warning(path, why), logging.ERROR, "Failed to load config %s: %s", path, e)
        if failures is not None:
            failures.append((str(path), why))
        return None, why

    @classmethod
    def load_standalone_file(cls, name: str) -> Optional[Dict[str, Any]]:
        """An adapter's own YAML file *name*, outside the merged config (BACK-2270).

        The first of ``./.reveal/<name>``, ``~/.config/reveal/<name>`` and
        ``/etc/reveal/<name>`` that loads wins whole; files are not merged, because a merge
        would concatenate lists such as mysql's ``checks``. None when no file loads (a
        malformed one is logged at WARNING and skipped).
        """
        if not yaml:
            return None
        for path in (Path.cwd() / '.reveal' / name,
                     Path.home() / '.config' / 'reveal' / name,
                     Path('/etc/reveal') / name):
            if path.exists():
                result = _try_load_yaml_file(path)
                if result is not None:
                    return result
        return None

    @classmethod
    def _get_user_config_path(cls) -> Path:
        """Get user config path following XDG spec."""
        xdg_config = os.getenv('XDG_CONFIG_HOME')
        if xdg_config:
            return Path(xdg_config) / 'reveal' / 'config.yaml'
        return Path.home() / '.config' / 'reveal' / 'config.yaml'

    @classmethod
    def _load_from_env(cls, typed: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The config the environment gives: the set variables of ``_ENV_LAYER``, each at its row's ``config_key``. One whose
        setting the command line *typed* is left unread, a value that cannot be used included (BACK-3519), but for a list,
        which adds to the typed one."""
        config: Dict[str, Any] = {}
        for row in _ENV_LAYER:
            if row.kind != 'list' and is_set(typed or {}, row.config_key):
                continue
            raw = env_text(row.name)
            value = None if raw is None else _env_layer_value(row, raw)
            if value is None:
                continue
            section = config
            for part in row.config_key[:-1]:
                section = section.setdefault(part, {})
            section[row.config_key[-1]] = value
        return config

    def get_file_config(self, file_path: Path) -> FileConfig:
        """Get effective configuration for a specific file.

        Applies overrides matching the file path.

        Args:
            file_path: File to get config for

        Returns:
            FileConfig instance with merged configuration
        """
        self.require('rules', 'overrides')
        # Start with base config
        effective = self._config.copy()

        # Apply matching overrides
        for override in self._overrides:
            if override.matches(file_path, self._project_root):
                effective = deep_merge(effective, override.config)

        return FileConfig(effective, file_path, self)

    def get_rule_config(self, rule_code: str, key: str, default: Optional[Any] = None) -> Any:
        """Get configuration for a specific rule.

        Args:
            rule_code: Rule code (e.g., "C901")
            key: Config key (e.g., "threshold")
            default: Default value

        Returns:
            Configuration value or default
        """
        self.require('rules')
        return _lookup_rule_config(self._config, rule_code, key, default)

    def should_ignore(self, path: Path, is_dir: bool = False) -> bool:
        """True if *path* matches a REVEAL_IGNORE / config ``ignore:`` pattern.

        Patterns are gitignore syntax (BACK-1576, ``utils.gitignore.PatternSet``), matched
        against the path relative to the project root. The walk seam also matches them
        against the analysed path (``utils.exclusions.dispatch_scope``), as the docs say.
        *is_dir* lets a directory-only pattern (``gen/``) prune the directory itself.
        """
        self.require('ignore')
        ignore_patterns = self._config.get('ignore', [])
        if not ignore_patterns:
            return False

        # Normalize to relative path
        if self._project_root:
            try:
                # Resolve both paths to handle symlinks consistently (macOS /var vs /private/var)
                resolved_path = _cached_resolve(path)
                resolved_root = _cached_resolve(self._project_root)
                rel_path = resolved_path.relative_to(resolved_root)
            except ValueError:
                rel_path = path
        else:
            rel_path = path

        from .utils.gitignore import pattern_set
        return pattern_set(tuple(ignore_patterns)).matches(
            str(rel_path).replace(os.sep, '/'), is_dir)  # noqa: V026 -- separators normalised on the spot; hot path

    def ignore_matcher(self, walk_root: Path) -> Optional[Callable[[str, bool], bool]]:
        """``should_ignore`` for a walk: a matcher on posix paths relative to *walk_root*,
        which is resolved once rather than every path a walk visits (BACK-1581; two
        ``resolve()`` calls per file were a walk's largest cost). None when there is nothing
        to match or the root is outside the project; callers then use ``should_ignore``.
        """
        self.require('ignore')
        patterns = self._config.get('ignore', [])
        if not patterns or not self._project_root:
            return None
        try:
            prefix = _cached_resolve(walk_root).relative_to(
                _cached_resolve(self._project_root)).as_posix()
        except ValueError:
            return None
        from .utils.gitignore import pattern_set
        compiled = pattern_set(tuple(patterns))
        prefix = '' if prefix == '.' else prefix + '/'
        return lambda rel, is_dir: compiled.matches(prefix + rel, is_dir)

    def ignore_patterns(self) -> List[str]:
        """The raw REVEAL_IGNORE / config.yaml ``ignore:`` pattern list, if
        any (BACK-1266) -- for callers that need the patterns themselves
        rather than a single should_ignore(path) verdict, e.g. merging them
        into utils.exclusions' active --exclude scope, which the shared
        walker matches relative to the analysed path (BACK-1223).
        """
        self.require('ignore')
        return list(self._config.get('ignore', []))

    def get_layers(self) -> List[Dict[str, Any]]:
        """Get architectural layers configuration (for I003).

        Returns:
            List of layer definitions
        """
        return cast(List[Dict[str, Any]], self.get_architecture().get('layers', []))

    def get_architecture(self) -> Dict[str, Any]:
        """Get the whole `architecture` section, so a loader can reject keys it does not read."""
        self.require('architecture')
        return cast(Dict[str, Any], self._config.get('architecture', {}))

    def dump(self) -> str:
        """Dump merged configuration as YAML for debugging.

        Returns:
            YAML string of merged config
        """
        if yaml:
            return yaml.dump(self._config, default_flow_style=False)
        return str(self._config)

    @property
    def project_root(self) -> Path:
        """Get project root directory."""
        return self._project_root

    @property
    def user_data_dir(self) -> Path:
        """Get user data directory (backwards compatibility for rule discovery).

        This is ~/.local/share/reveal/ — get_data_path('') already resolves to
        it, so do NOT take .parent here: that yields ~/.local/share/ and sends
        user rule discovery to ~/.local/share/rules/, a path nothing writes.
        """
        return get_data_path('')

    @property
    def project_config_dir(self) -> Path:
        """Get project config directory (backwards compatibility for rule discovery).

        The declared or git root's, so that project-local rules resolve identically no matter which
        subdirectory reveal runs from; without one the folder asked about, as for the other plugins.
        """
        return self.plugin_roots[0] / '.reveal'

    def get_legacy_paths(self) -> Dict[str, Path]:
        """Get legacy config paths for migration (backwards compatibility).

        Returns:
            Dict mapping old locations to their purposes
        """
        return {
            'rules_user': Path.home() / '.reveal' / 'rules',
            'rules_project': Path.cwd() / '.reveal' / 'rules',
        }

    def require_hints(self, output_format: str) -> None:
        """Judge the hint setting before an answer that ends in hints (a text one) prints anything (BACK-3265)."""
        if output_format == 'text':
            self.require('display')

    def is_breadcrumbs_enabled(self) -> bool:
        """Check if breadcrumbs are enabled.

        Breadcrumbs are navigation hints printed after reveal output.
        They can be disabled via config, environment, or CLI.

        TTY Detection:
            When stdout is not a TTY (piped to file, AI agent, etc.),
            breadcrumbs are automatically suppressed.

        First-run hint:
            On first use in a terminal, shows a hint about --breadcrumbs off.

        Returns:
            True if breadcrumbs should be displayed (default: True for TTY)
        """
        self.require('display')
        display_config = self._config.get('display', {})

        # Explicit config always wins
        if 'breadcrumbs' in display_config:
            return cast(bool, display_config['breadcrumbs'])

        # TTY detection: suppress breadcrumbs when output is piped
        if not sys.stdout.isatty():
            return False

        return True


# Global singleton instance
_config: Optional[RevealConfig] = None


def get_config(start_path: Optional[Path] = None, **kwargs) -> RevealConfig:
    """Get global config instance (convenience function).

    Args:
        start_path: Starting path for discovery
        **kwargs: Additional arguments passed to RevealConfig.get()

    Returns:
        RevealConfig instance
    """
    global _config
    if _config is None or start_path is not None:
        _config = RevealConfig.get(start_path, **kwargs)
    return _config


def config_for_file(path: Path) -> FileConfig:
    """The config in effect for one checked file: the config files that govern it, plus the overrides that match it."""
    folder = _cached_resolve(path.parent)
    return get_config(start_path=folder, anchor=folder_asked_about(folder)).get_file_config(path)


def _read_yaml_mapping(path: Path) -> Dict[str, Any]:
    """The settings in the YAML file *path* as they are written, {} for an empty one. Raises OSError, ValueError or
    yaml.YAMLError for a file that cannot be read as a mapping."""
    with open(path, encoding='utf-8') as f:
        config = yaml.safe_load(f)
    if config is None:
        return {}
    if not isinstance(config, dict):
        raise ValueError(f"top level must be a mapping, not {type(config).__name__}")
    return config


def _unreadable_reason(error: Exception) -> str:
    """Why ``_read_yaml_mapping`` failed, on one line."""
    first_line = failure_of(error).cause.split('\n', 1)[0]
    return f"{type(error).__name__}: {first_line}".rstrip(': ')


def _try_load_yaml_file(path: Path) -> Optional[Dict[str, Any]]:
    """Try to load a YAML file; return parsed dict or None on failure."""
    try:
        with open(path, encoding='utf-8') as f:
            loaded = yaml.safe_load(f)
            return cast(Dict[str, Any], loaded) if loaded is not None else None
    except (OSError, ValueError, yaml.YAMLError) as e:  # unreadable, not UTF-8, or not YAML
        # A malformed config file must not look identical to "no config file
        # here" — the caller silently falls through to its default otherwise.
        logger.warning(f"Failed to load config file {path}: {e}")
        return None


# Backwards compatibility functions (for existing code)
def load_config(name: str, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """DEPRECATED: Load YAML config file with defaults.

    This function maintains backwards compatibility with old code.
    New code should use RevealConfig.get() instead.

    Args:
        name: Config filename (e.g., 'mysql-health-checks.yaml')
        default: Default config if not found

    Returns:
        Config dict
    """
    logger.warning(f"load_config('{name}') is deprecated. Use RevealConfig.get() instead.")
    result = RevealConfig.load_standalone_file(name)
    return result if result is not None else (default or {})


def get_cache_path(name: str) -> Path:
    """Get cache file path (convenience function).

    Args:
        name: Cache filename

    Returns:
        Path to cache file in ~/.cache/reveal/
    """
    # An empty XDG variable is unset (XDG spec): '' would be the current directory (BACK-2766).
    cache_dir = Path(os.getenv('XDG_CACHE_HOME') or Path.home() / '.cache') / 'reveal'
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / name


def get_data_path(name: str) -> Path:
    """Get data file path (convenience function).

    Args:
        name: Data filename

    Returns:
        Path to data file in ~/.local/share/reveal/
    """
    # An empty XDG variable is unset (XDG spec): '' would be the current directory (BACK-2766).
    data_dir = Path(os.getenv('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'reveal'
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / name


def _read_user_config() -> Dict[str, Any]:
    """The user's config file as it is written, {} when there is none; ``ConfigLoadError`` for one that cannot be read."""
    path = RevealConfig._get_user_config_path()
    if not os.path.exists(path):
        return {}
    try:
        return _read_yaml_mapping(path)
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise ConfigLoadError(f"config {to_posix(path)} could not be loaded ({_unreadable_reason(e)}); "
                              "fix the file first") from e


def _set_in_user_config(section: str, key: str, value: Any) -> Path:
    """Set ``section.key`` in the user's config file, created when there is none, and return its path: the one writer of
    that file (BACK-3261).

    Every other setting is written back as it was read, one the schema refuses included; comments are not kept. A file
    that cannot be read is left alone (``ConfigLoadError``, exit 3), and so is one whose *section* is no mapping
    (``ConfigValidationError``, exit 2). A write that fails is a ``ConfigLoadError`` too, and leaves the file as it was.
    """
    path = RevealConfig._get_user_config_path()
    config = _read_user_config()
    settings = config.get(section)
    if settings is None:
        settings = config[section] = {}
    if not isinstance(settings, dict):
        raise ConfigValidationError(f"config {to_posix(path)}: {section}: {settings!r} is not of type 'object'; "
                                    "fix or remove that value")
    settings[key] = value
    text = yaml.dump(config, default_flow_style=False)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        target = path.resolve()  # a link stays one
        if target.exists() and not os.access(target, os.W_OK):  # replacing a file does not ask for its own mode
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
        with replacing(target, keep_mode=True) as file:
            file.write(text.encode('utf-8'))
    except OSError as e:
        raise ConfigLoadError(f"config {to_posix(path)} could not be written ({failure_of(e).cause})") from e
    return path


def disable_breadcrumbs_permanently() -> None:
    """``reveal --disable-breadcrumbs``: ``display.breadcrumbs: false`` in the user's config file."""
    print(f"Breadcrumbs disabled in {_set_in_user_config('display', 'breadcrumbs', False)}")


def disable_update_check_permanently() -> None:
    """``reveal offline --disable-update-check``: ``network.no_update_check: true`` in the user's config file, which
    check_for_updates() (reveal/utils/updates.py) reads beside REVEAL_NO_UPDATE_CHECK (BACK-980)."""
    print(f"Update check disabled in {_set_in_user_config('network', 'no_update_check', True)}")


# A host request owns discovery and merged configuration, including legacy get_config().
register_request_cache(__name__, RevealConfig.reset_request_cache)
