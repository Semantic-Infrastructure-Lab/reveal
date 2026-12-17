"""imports --violations: an unusable architecture.layers setting is an invalid request, exit 2 (BACK-2681).

COMMAND_MODEL "Configuration failures" (BACK-2677): a config file that cannot be loaded is lost input (exit 3), and an
invalid value of a key the answer reads is an invalid request naming the file and key (exit 2), never a fallback.
The violations view read ``architecture.layers`` through ``load_layer_config``, which broke both halves:

- an invalid layer (``layers: 5``, a layer without ``name``, an unknown key) raised ``LayerConfigError``, a plain
  ``ValueError`` that the router answered as an adapter error, exit 3;
- a failure of the shared config load was caught, warned about and replaced by a direct read of the nearest
  ``.reveal.yaml``.

The error is now a ``ConfigValidationError`` and the shared load is the only read.
"""
import json

import pytest

from conftest import _run_reveal_direct

_LAYERS = ('architecture:\n  layers:\n'
           '    - name: core\n      paths: [core/]\n      allow_imports: []\n'
           '    - name: app\n      paths: [app/]\n      allow_imports: [core]\n')
_INVALID = {
    'layers_not_a_list': ('architecture:\n  layers: 5\n', "'architecture.layers' must be a list"),
    'layer_not_a_mapping': ('architecture:\n  layers:\n    - 7\n', 'architecture.layers[0]'),
    'unknown_architecture_key': ('architecture:\n  layerz: []\n', 'unknown key'),
    # A glob other than a trailing /** matched nothing, silently: layer paths are prefixes (BACK-2989).
    'glob_path': ('architecture:\n  layers:\n    - name: core\n      paths: [\"c*/**\"]\n      allow_imports: []\n',
                  "architecture.layers[0].paths[0] 'c*/**' is a glob"),
    'mid_path_double_star': ('architecture:\n  layers:\n    - name: core\n      paths: [\"**/core\"]\n'
                             '      allow_imports: []\n', "paths[0] '**/core' is a glob"),
}


def _project(tmp_path, config):
    root = tmp_path / 'p'
    (root / 'core').mkdir(parents=True)
    (root / 'app').mkdir()
    (root / 'core' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'app' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'core' / 'c.py').write_text('X = 1\n', encoding='utf-8')
    (root / 'app' / 'a.py').write_text('from core import c\n', encoding='utf-8')
    if config is not None:
        (root / '.reveal.yaml').write_text('root: true\n' + config, encoding='utf-8')
    return root


def _violations(root, *extra):
    return _run_reveal_direct('imports', root.as_posix(), '--violations', *extra, '--format', 'json')


@pytest.mark.parametrize('case', sorted(_INVALID))
def test_an_invalid_layer_setting_exits_2_naming_the_file_and_key(tmp_path, case):
    config, key_text = _INVALID[case]
    root = _project(tmp_path, config)
    run = _violations(root)
    assert run.returncode == 2, (run.returncode, run.stdout[-600:], run.stderr[-600:])
    said = run.stdout + run.stderr
    assert '.reveal.yaml' in said and key_text in said


def test_api_query_raises_the_config_validation_error(tmp_path):
    from reveal import api
    from reveal.errors import ConfigValidationError
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    with pytest.raises(ConfigValidationError, match=r"architecture\.layers"):
        api.query('imports', root.as_posix(), violations=True)


def test_a_failed_config_load_is_not_replaced_by_a_direct_read(tmp_path, monkeypatch):
    """The shared load is the only read: its failure reaches the caller, never a warning plus the nearest file."""
    from reveal.analyzers.imports.layers import load_layer_config
    from reveal.config import RevealConfig
    from reveal.errors import ConfigLoadError
    root = _project(tmp_path, _LAYERS)

    def broken(cls, *args, **kwargs):
        raise ConfigLoadError('config .reveal.yaml could not be loaded (PermissionError: Permission denied)')

    monkeypatch.setattr(RevealConfig, 'get', classmethod(broken))
    with pytest.raises(ConfigLoadError):
        load_layer_config(root)


# Controls: what a usable setting, or none, answered before still answers.

def test_valid_layers_answer_exit_0(tmp_path):
    run = _violations(_project(tmp_path, _LAYERS))
    assert run.returncode == 0, run.stderr[-400:]
    assert json.loads(run.stdout)['type'] == 'layer_violations'


def test_no_layer_config_answers_exit_0(tmp_path):
    run = _violations(_project(tmp_path, None))
    assert run.returncode == 0, run.stderr[-400:]


def test_an_unparseable_config_is_still_lost_input_exit_3(tmp_path):
    root = _project(tmp_path, None)
    (root / '.reveal.yaml').write_text('architecture: [\n', encoding='utf-8')
    run = _violations(root)
    assert run.returncode == 3
    assert 'could not be loaded' in run.stdout + run.stderr


def test_a_view_that_reads_no_layers_ignores_an_invalid_layer_setting(tmp_path):
    """Only the answer that reads architecture.layers fails: the fan-in ranking does not read it."""
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    run = _run_reveal_direct('imports', root.as_posix(), '--sort=-fan-in', '--format', 'json')
    assert run.returncode == 0, run.stderr[-400:]


def test_a_trailing_double_star_is_still_a_prefix(tmp_path):
    """The supported form (src/app/**) still names the layer's directory (BACK-2989 control)."""
    root = _project(tmp_path, 'architecture:\n  layers:\n    - name: core\n      paths: [\"core/**\"]\n'
                              '      allow_imports: [app]\n    - name: app\n      paths: [app/]\n'
                              '      allow_imports: []\n')
    run = _violations(root)
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-400:])
    assert 'is a glob' not in run.stdout + run.stderr
