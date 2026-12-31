"""BACK-3510 note #3, BACK-3543 point 18 (Scott 2026-12-30): a failed analysis has the error code ``analysis`` on every noun.

``check`` said ``analysis`` when git could not list the changed files and ``pack`` ``adapter_error``; so did ``json`` on a
file that does not parse, and any noun whose input or settings could not be read. ``adapter_error`` is what is left: an
exception no reader or analysis raises on purpose, a fault of reveal's own.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.core.treesitter_parse import GrammarUnavailable
from reveal.errors import AnalysisFailedError, ConfigLoadError, InputParseError, TestLayoutConfigError
from test_router_failure_seam_back1553 import EXITS, _adapter, _run

FAILED_ANALYSIS = {
    'analysis': AnalysisFailedError('git not found'),
    'settings': ConfigLoadError('config x could not be loaded'),
    'test-layout': TestLayoutConfigError('test_layout could not be loaded'),
    'parse': InputParseError('x is not valid JSON'),
    'grammar': GrammarUnavailable('zig', ImportError('no pack')),
    'read': PermissionError(13, 'Permission denied'),
    'decode': UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte'),
}
UNEXPECTED = {'value': ValueError('boom'), 'key': KeyError('boom'), 'type': TypeError('boom'), 'runtime': RuntimeError('boom')}
# Every place an adapter can raise in the router, from the seam's own table.
STAGES = sorted(stage for stage, _, _, code in EXITS if code == 'adapter_error')
KWARGS = {stage: kwargs for stage, _, kwargs, _ in EXITS}
METHOD = {'base_path': 'reconfigure_base_path'}


def _codes(stage, exc):
    _, out, _, _ = _run(_adapter(METHOD.get(stage, stage), exc), fmt='json', **KWARGS[stage])
    return [entry['code'] for entry in json.loads(out)['meta']['errors']]


@pytest.mark.parametrize('stage', STAGES)
@pytest.mark.parametrize('case', sorted(FAILED_ANALYSIS))
def test_a_failed_analysis_is_analysis_wherever_it_is_raised(case, stage):
    assert _codes(stage, FAILED_ANALYSIS[case]) == ['analysis']


@pytest.mark.parametrize('stage', STAGES)
@pytest.mark.parametrize('case', sorted(UNEXPECTED))
def test_sibling_an_unexpected_exception_is_adapter_error(case, stage):
    assert _codes(stage, UNEXPECTED[case]) == ['adapter_error']


def _document(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize('name, data', [('broken.json', b'{'), ('bytes.json', b'{"a": "\xff"}')])
def test_json_on_a_file_that_cannot_be_read_as_json(tmp_path, monkeypatch, name, data):
    monkeypatch.chdir(tmp_path)
    (tmp_path / name).write_bytes(data)
    code, document = _document('json', name)
    assert code == 3 and [entry['code'] for entry in document['meta']['errors']] == ['analysis']


def test_metrics_with_settings_that_cannot_be_loaded(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'proj' / '.reveal').mkdir(parents=True)
    (tmp_path / 'proj' / '.reveal' / 'stats-quality.yaml').write_text('a: [\n', encoding='utf-8')
    (tmp_path / 'proj' / 'app.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    code, document = _document('metrics', 'proj')
    assert code == 3 and [entry['code'] for entry in document['meta']['errors']] == ['analysis']


def test_sibling_a_request_that_names_nothing_is_still_invalid(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, document = _document('json', 'gone.json')
    assert code == 2 and [entry['code'] for entry in document['meta']['errors']] == ['invalid_request']
