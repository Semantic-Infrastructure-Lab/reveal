"""Tests for reveal/config.py's user-config write helpers (BACK-980).

disable_breadcrumbs_permanently() and disable_update_check_permanently() share one writer; what the commands do with a
file they cannot read or write is in test_user_config_write_back3261.py.
"""

from pathlib import Path
from unittest.mock import patch

import yaml

import pytest
import jsonschema

from reveal.errors import ConfigLoadError
from reveal.config import (
    RevealConfig,
    CONFIG_SCHEMA,
    disable_breadcrumbs_permanently,
    disable_update_check_permanently,
    _read_user_config,
)

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


def _patch_user_config_path(tmp_path):
    config_path = tmp_path / 'reveal' / 'config.yaml'
    return patch.object(RevealConfig, '_get_user_config_path', return_value=config_path), config_path


class TestDisableUpdateCheckPermanently:
    def test_creates_config_with_network_section(self, tmp_path):
        patcher, config_path = _patch_user_config_path(tmp_path)
        with patcher:
            disable_update_check_permanently()

        written = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        assert written == {'network': {'no_update_check': True}}

    def test_preserves_existing_unrelated_keys(self, tmp_path):
        config_path = tmp_path / 'reveal' / 'config.yaml'
        config_path.parent.mkdir(parents=True)
        config_path.write_text(yaml.dump({'display': {'breadcrumbs': False}}), encoding='utf-8')

        patcher, _ = _patch_user_config_path(tmp_path)
        with patcher:
            disable_update_check_permanently()

        written = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        assert written == {
            'display': {'breadcrumbs': False},
            'network': {'no_update_check': True},
        }

    def test_write_failure_raises(self, tmp_path):
        patcher, config_path = _patch_user_config_path(tmp_path)
        with patcher:
            with patch.object(Path, 'write_text', side_effect=OSError('disk full')):
                with pytest.raises(ConfigLoadError, match='could not be written'):
                    disable_update_check_permanently()

    def test_written_config_passes_schema_validation(self, tmp_path):
        """BACK-1185: the 'network' key this function writes must be a declared
        CONFIG_SCHEMA property, or every subsequent `reveal` invocation logs a
        spurious 'Invalid config' warning for a file the CLI's own offline
        machinery produced."""
        patcher, config_path = _patch_user_config_path(tmp_path)
        with patcher:
            disable_update_check_permanently()

        written = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        jsonschema.validate(written, CONFIG_SCHEMA)  # raises on failure


class TestDisableBreadcrumbsPermanently:
    def test_creates_config_with_display_section(self, tmp_path):
        patcher, config_path = _patch_user_config_path(tmp_path)
        with patcher:
            disable_breadcrumbs_permanently()

        written = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        assert written == {'display': {'breadcrumbs': False}}


class TestReadUserConfig:
    def test_missing_file_returns_empty_dict(self, tmp_path):
        patcher, _ = _patch_user_config_path(tmp_path)
        with patcher:
            assert _read_user_config() == {}

    def test_malformed_yaml_is_not_an_empty_config(self, tmp_path):
        config_path = tmp_path / 'reveal' / 'config.yaml'
        config_path.parent.mkdir(parents=True)
        config_path.write_text('not: valid: yaml: [', encoding='utf-8')

        patcher, _ = _patch_user_config_path(tmp_path)
        with patcher:
            with pytest.raises(ConfigLoadError, match='could not be loaded'):
                _read_user_config()
