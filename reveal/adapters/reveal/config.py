"""Configuration retrieval for reveal adapter."""

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from ...utils.env_settings import env_on, env_text
from ...utils.path_utils import TestLayout, to_posix
from ...utils.secrets import redact_secrets

if TYPE_CHECKING:
    from ...config import RevealConfig


def _invalid_values(config: 'RevealConfig') -> List[Tuple[str, str, str]]:
    """(file or variable, top-level key, what is wrong): the values that failed the schema, then the rule selections
    that name no rule (unless a rule of the project's own may be missing: then they are no failure), then the rule
    settings no rule can use."""
    from ...rules import RuleRegistry
    found = [(source, key, entry['message']) for source, key, entry in config.invalid_values]
    unknown = RuleRegistry.unknown_rules(config)
    if unknown and not RuleRegistry.rules_not_loaded(config):
        found += [(named.source, named.key.partition('.')[0] or 'rules', problem) for named, problem in unknown]
    found += [(named.source, named.key.partition('.')[0], problem)
              for named, problem in RuleRegistry.unusable_settings(config)]
    return found


def _architecture_problem() -> List[Tuple[str, str, str]]:
    """The ``_invalid_values`` row of an ``architecture`` its reader refuses: the schema leaves that judgment to it."""
    from ...analyzers.imports.layers import LayerConfigError, layers_declared_in, load_layer_config
    from ...errors import CONFIG_FAILURES
    try:
        load_layer_config(Path.cwd())
    except LayerConfigError as exc:
        return [(layers_declared_in(Path.cwd()), 'architecture', str(exc))]
    except CONFIG_FAILURES:  # a file that did not load, or a root that is none: listed where that is
        pass
    return []


def get_config(reveal_root: Optional[Path] = None) -> Dict[str, Any]:
    """Get current configuration with full transparency.

    Every source listed is one RevealConfig actually read (``RevealConfig.sources``) and every
    variable under ``env_vars`` is one its loader reads (``CONFIG_ENV_VARS``), so the view
    cannot drift from the loader (BACK-2275).

    Args:
        reveal_root: Unused; the config shown is the one for the current directory

    Returns:
        Dict containing active config, sources, and metadata
    """
    from ...config import CONFIG_ENV_VARS, CUSTOM_CONFIG_ENV, NO_CONFIG_ENV, RevealConfig, config_env_vars
    from ...errors import ConfigLoadError, ConfigValidationError, TestLayoutValidationError

    # Get current config instance
    config = RevealConfig.get()

    layout = TestLayout.for_path(Path.cwd(), fallback_root=Path.cwd())
    # This view is where a config that cannot be used is diagnosed, so it shows the failure an answer would
    # meet (BACK-2677) instead of failing with it.
    test_layout: Dict[str, Any]
    self_judged = _architecture_problem()
    try:
        test_layout = config.inspect_test_layout(layout)
    except (ConfigLoadError, ConfigValidationError) as exc:
        test_layout = {'error': redact_secrets(str(exc))}
    except TestLayoutValidationError as exc:
        test_layout = {'error': redact_secrets(str(exc))}
        declared = config._test_layout_source(layout)
        source = to_posix(declared.path) if declared else ''
        self_judged.append((source, 'test_layout', f'config {source}: {exc}'))

    env_vars = config_env_vars()
    # Set REVEAL_* variables the config loader does not read (cache, workers, a misspelling):
    # shown apart so a variable that has no effect on the config is not mistaken for one.
    other_env_vars = {
        name: value for name, value in sorted(os.environ.items())
        if name.startswith('REVEAL_') and name not in CONFIG_ENV_VARS and value
    }

    def read_file(layer: str) -> Optional[str]:
        return next((to_posix(s.path) for s in config.sources if s.layer == layer), None)

    # nearest first, the order discovery walks
    project_configs = [
        {'path': to_posix(s.path), 'root': s.root}
        for s in reversed(config.sources) if s.layer == 'project'
    ]

    custom_config = env_text(CUSTOM_CONFIG_ENV)

    return {
        'test_layout': test_layout,
        'active_config': redact_secrets({
            'rules': config._config.get('rules', {}),
            'ignore': config._config.get('ignore', []),
            'root': config._config.get('root', False),
            'overrides': config._config.get('overrides', []),
            'architecture': config._config.get('architecture', {}),
        }),
        'sources': {
            'env_vars': redact_secrets(env_vars),
            'other_env_vars': redact_secrets(other_env_vars),
            'custom_config': custom_config,
            'project_configs': project_configs,
            'user_config': read_file('user'),
            'system_config': read_file('system'),
            'load_failures': [
                {'path': to_posix(path), 'reason': redact_secrets(why)} for path, why in config.load_failures
            ],
            # Values an answer that reads the key fails on, naming it (BACK-2677).
            'invalid_values': [
                {'source': source, 'key': key, 'message': redact_secrets(message)}
                for source, key, message in _invalid_values(config) + self_judged
            ],
        },
        'metadata': {
            'project_root': to_posix(config.project_root),
            'test_layout_anchor': to_posix(layout.anchor),
            'working_directory': to_posix(Path.cwd()),
            'no_config_mode': env_on(NO_CONFIG_ENV),
            'env_vars_count': len(env_vars),
            'config_files_count': len(config.sources),
            'custom_config_used': custom_config is not None,
        },
        'precedence_order': [
            '1. CLI flags (--select, --ignore)',
            '2. Environment variables',
            '3. Custom config file (REVEAL_CONFIG)',
            '4. Project configs (from cwd upward)',
            '5. User config (~/.config/reveal/config.yaml)',
            '6. System config (/etc/reveal/config.yaml)',
            '7. Built-in defaults'
        ]
    }
