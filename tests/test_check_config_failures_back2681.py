"""check: a setting a selected rule reads and cannot use fails the request (BACK-2681).

COMMAND_MODEL "Configuration failures" (BACK-2677): an invalid value of a key the answer reads is an invalid request
naming the file and key (exit 2), and a config file that cannot be loaded is lost input (exit 3). ``check`` broke the
first half for rules: I003 marked an unusable ``architecture.layers`` as its own "unavailable" outcome, so
``check --select I003`` printed "No issues found" and exited 0, and a rule setting that failed the schema
(``REVEAL_C901_THRESHOLD=abc``, ``rules: 5``) was recorded as a crashed rule, exit 3.
"""
import pytest

from conftest import _run_reveal_direct

_VALID = ('architecture:\n  layers:\n'
          '    - name: low\n      paths: ["low/**"]\n      deny_imports: ["high"]\n')
_INVALID = {
    'layers_not_a_list': ('architecture:\n  layers: 5\n', "'architecture.layers' must be a list"),
    'layer_not_a_mapping': ('architecture:\n  layers:\n    - 7\n', 'architecture.layers[0]'),
    'architecture_not_a_mapping': ('architecture: 5\n', "'architecture' must be a mapping"),
    'misspelled_layer_key': ('architecture:\n  layers:\n    - nmae: low\n', "did you mean 'name'"),
    'layer_without_name': ('architecture:\n  layers:\n    - paths: ["low/**"]\n      deny_imports: [high]\n',
                           'architecture.layers[0].name'),
    'layer_without_paths': ('architecture:\n  layers:\n    - name: low\n      deny_imports: [high]\n',
                            'architecture.layers[0].paths'),
    'paths_not_a_list': ('architecture:\n  layers:\n    - name: low\n      paths: 5\n      deny_imports: [high]\n',
                         'architecture.layers[0].paths'),
}


def _project(tmp_path, config, extra_files=0):
    root = tmp_path / 'p'
    (root / 'low').mkdir(parents=True)
    (root / 'high').mkdir()
    (root / 'high' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'low' / 'm.py').write_text('import high\n', encoding='utf-8')
    for number in range(extra_files):
        (root / 'low' / f'extra{number}.py').write_text('X = 1\n', encoding='utf-8')
    if config is not None:
        (root / '.reveal.yaml').write_text('root: true\n' + config, encoding='utf-8')
    return root


def _said(run):
    return run.stdout + run.stderr


@pytest.mark.parametrize('case', sorted(_INVALID))
def test_check_with_an_unusable_layer_setting_exits_2_naming_the_file_and_key(tmp_path, case):
    config, key_text = _INVALID[case]
    root = _project(tmp_path, config)
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'I003')
    assert run.returncode == 2, (run.returncode, run.stdout[-600:], run.stderr[-600:])
    assert '.reveal.yaml' in _said(run) and key_text in _said(run), _said(run)[-900:]
    assert 'No issues found' not in run.stdout


@pytest.mark.parametrize('case', sorted(_INVALID))
def test_imports_violations_refuses_the_same_layer_settings(tmp_path, case):
    config, key_text = _INVALID[case]
    root = _project(tmp_path, config)
    run = _run_reveal_direct('imports', root.as_posix(), '--violations')
    assert run.returncode == 2, (run.returncode, run.stdout[-600:], run.stderr[-600:])
    assert key_text in _said(run), _said(run)[-900:]


def test_a_single_file_check_exits_2(tmp_path):
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    run = _run_reveal_direct('check', (root / 'low' / 'm.py').as_posix(), '--select', 'I003')
    assert run.returncode == 2, (run.returncode, _said(run)[-900:])


def test_the_default_rule_set_exits_2(tmp_path):
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    run = _run_reveal_direct('check', root.as_posix())
    assert run.returncode == 2, (run.returncode, _said(run)[-900:])


def test_a_pooled_check_exits_2_and_loses_no_file_quietly(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '4')
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0], extra_files=40)
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'I003')
    assert run.returncode == 2, (run.returncode, _said(run)[-900:])
    assert "'architecture.layers' must be a list" in _said(run)
    assert 'checking the rest serially' not in run.stderr


def test_the_library_raises_the_config_validation_error(tmp_path):
    from reveal import api
    from reveal.errors import ConfigValidationError
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    with pytest.raises(ConfigValidationError, match=r'architecture\.layers'):
        api.check(str(root / 'low' / 'm.py'))


@pytest.mark.parametrize('extra_files', [0, 40], ids=['serial', 'pooled'])
def test_a_non_integer_rule_variable_is_an_invalid_request(tmp_path, monkeypatch, extra_files):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '4')
    monkeypatch.setenv('REVEAL_C901_THRESHOLD', 'abc')
    root = _project(tmp_path, None, extra_files=extra_files)
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'C901')
    assert run.returncode == 2, (run.returncode, _said(run)[-900:])
    assert 'REVEAL_C901_THRESHOLD' in _said(run)


def test_a_rules_setting_that_fails_the_schema_is_an_invalid_request(tmp_path):
    root = _project(tmp_path, 'rules: 5\n')
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'C901')
    assert run.returncode == 2, (run.returncode, _said(run)[-900:])
    assert 'rules' in _said(run) and '.reveal.yaml' in _said(run)


# Controls: what a usable setting, or an unread one, answered before still answers.

def test_valid_layers_still_report_the_violation(tmp_path):
    root = _project(tmp_path, _VALID)
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'I003')
    assert run.returncode == 1, (run.returncode, _said(run)[-900:])
    assert 'I003' in run.stdout


def test_a_check_that_does_not_run_i003_ignores_an_invalid_layer_setting(tmp_path):
    root = _project(tmp_path, _INVALID['layers_not_a_list'][0])
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'C901')
    assert run.returncode == 0, (run.returncode, _said(run)[-900:])


def test_an_unparseable_config_is_still_lost_input_exit_3(tmp_path):
    root = _project(tmp_path, 'architecture: [\n')
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'I003')
    assert run.returncode == 3, (run.returncode, _said(run)[-900:])


@pytest.mark.parametrize('config', [_VALID, _INVALID['layers_not_a_list'][0]], ids=['valid', 'invalid'])
def test_no_config_mode_reads_no_layers(tmp_path, monkeypatch, config):
    """The error text of a config failure offers REVEAL_NO_CONFIG=1; I003 read .reveal.yaml in that mode too."""
    monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    root = _project(tmp_path, config)
    run = _run_reveal_direct('check', root.as_posix(), '--select', 'I003')
    assert run.returncode == 0, (run.returncode, _said(run)[-900:])
