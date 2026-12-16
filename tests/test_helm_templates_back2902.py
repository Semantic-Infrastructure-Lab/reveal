"""A Helm chart's templates are not analyzed, and the answer says so (BACK-2902).

Everything under a chart's ``templates/`` directory (Helm's own definition: a ``templates/``
whose parent holds ``Chart.yaml``, subcharts' too) is Go template text that ``helm template``
renders, not YAML. Parsed as YAML, ``templates/deploy.yaml`` was ``parse_recovered``, so
``reveal check`` and ``reveal metrics`` exited 3 on any repository with a chart, the same code a
genuinely broken file gets, while the same text in ``_helpers.tpl`` was skipped as having no
analyzer. Now every template is skipped and disclosed with its reason; the rule is layout only,
so a broken plain YAML file still exits 3 and a ``templates/`` directory outside a chart is
still analyzed.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

from reveal.registry import get_analyzer, not_analyzed

TEMPLATED = 'apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: {{ .Release.Name }}\n' \
            '{{- if .Values.x }}\n  labels:\n    a: b\n{{- end }}\n'


@pytest.fixture
def repo(tmp_path):
    chart = tmp_path / 'deploy' / 'chart'
    (chart / 'templates' / 'sub').mkdir(parents=True)
    (chart / 'charts' / 'db' / 'templates').mkdir(parents=True)
    (chart / 'Chart.yaml').write_text('apiVersion: v2\nname: demo\nversion: 0.1.0\n', encoding='utf-8')
    (chart / 'values.yaml').write_text('x: true\n', encoding='utf-8')
    (chart / 'templates' / 'deploy.yaml').write_text(TEMPLATED, encoding='utf-8')
    (chart / 'templates' / 'sub' / 'svc.yaml').write_text(TEMPLATED, encoding='utf-8')
    (chart / 'templates' / '_helpers.tpl').write_text('{{- define "demo.name" -}}\ndemo\n{{- end }}\n',
                                                      encoding='utf-8')
    (chart / 'charts' / 'db' / 'Chart.yaml').write_text('apiVersion: v2\nname: db\nversion: 0.1.0\n',
                                                        encoding='utf-8')
    (chart / 'charts' / 'db' / 'templates' / 'sts.yaml').write_text(TEMPLATED, encoding='utf-8')
    (tmp_path / 'app.py').write_text('def f(x):\n    return x\n', encoding='utf-8')
    return tmp_path


TEMPLATES = ['deploy/chart/templates/deploy.yaml', 'deploy/chart/templates/sub/svc.yaml',
             'deploy/chart/templates/_helpers.tpl', 'deploy/chart/charts/db/templates/sts.yaml']
ANALYZED = ['deploy/chart/Chart.yaml', 'deploy/chart/values.yaml', 'deploy/chart/charts/db/Chart.yaml', 'app.py']


def test_registry_names_every_template_and_nothing_else(repo, monkeypatch):
    monkeypatch.chdir(repo)
    for rel in TEMPLATES:
        for spelling in (rel, str(repo / rel)):
            reason = not_analyzed(spelling)
            assert reason and reason.label == 'Helm chart template', spelling
            assert get_analyzer(spelling) is None, spelling
    for rel in ANALYZED:
        assert not_analyzed(rel) is None and get_analyzer(rel) is not None, rel


def test_check_exits_0_and_counts_the_templates_as_not_analyzed(repo, monkeypatch):
    monkeypatch.chdir(repo)
    result = run('check', '.', '--format', 'json')
    assert result.returncode == 0, (result.stdout[-600:], result.stderr)
    doc = json.loads(result.stdout)
    assert doc['scope']['skipped_no_analyzer'] == len(TEMPLATES)
    assert 'parse' not in json.dumps(doc.get('meta', {}).get('warnings', [])), doc['meta']


def test_metrics_exits_0_and_names_the_reason(repo, monkeypatch):
    monkeypatch.chdir(repo)
    result = run('metrics', '.', '--format', 'json')
    assert result.returncode == 0, (result.stdout[-600:], result.stderr)
    doc = json.loads(result.stdout)
    assert doc['summary']['excluded_by_extension'] == {'Helm chart template': len(TEMPLATES)}
    assert doc['summary']['total_files'] == len(ANALYZED)
    text = run('metrics', '.')
    assert text.returncode == 0
    assert f'Helm chart template ({len(TEMPLATES)})' in text.stdout + text.stderr
    assert '.yaml (' not in text.stdout + text.stderr   # not "no YAML analyzer"


def test_a_direct_read_refuses_naming_the_reason(repo, monkeypatch):
    monkeypatch.chdir(repo)
    result = run('deploy/chart/templates/deploy.yaml')
    assert result.returncode == 2, (result.stdout[-400:], result.stderr)
    assert 'Helm chart template' in result.stderr, result.stderr
    assert 'Request support for .yaml' not in result.stderr
    doc = json.loads(run('deploy/chart/templates/deploy.yaml', '--format', 'json').stdout)
    assert 'Helm chart template' in doc['meta']['errors'][0]['message']


def test_control_broken_plain_yaml_still_exits_3(tmp_path, monkeypatch):
    (tmp_path / 'broken.yaml').write_text('key: [unclosed\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert run('check', '.').returncode == 3
    assert run('metrics', '.').returncode == 3


def test_control_templates_dir_outside_a_chart_is_still_analyzed(tmp_path, monkeypatch):
    # Layout, not content: '{{' in a file under a templates/ with no Chart.yaml beside it is read as YAML.
    (tmp_path / 'templates').mkdir()
    (tmp_path / 'templates' / 'x.yaml').write_text(TEMPLATED, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert not_analyzed('templates/x.yaml') is None
    assert run('check', '.').returncode == 3
