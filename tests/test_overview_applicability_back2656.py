"""Overview declare which answers read each control (COMMAND_MODEL
"Applicability", BACK-2656).

``against=REF`` selects the comparison answer (``overview_diff``); without it the answer is the project map
(``overview``). The map's own controls, ``imports`` (legacy word ``no_imports``) and ``all`` (legacy word ``verbose``), are not read by the
comparison: given there, even false, the request is refused before analysis with the shared message on every form,
as the comparison's own hand check refused them before. ``--all`` is a satisfied no-op on the comparison, which has no
cap it lifts (Scott 2026-11-18): it answers quietly as without it. ``top`` is read by both answers.
"""
import json

import pytest

pygit2 = pytest.importorskip('pygit2')

from conftest import _run_reveal_direct as run  # noqa: E402
from reveal import api  # noqa: E402
from reveal.errors import RequestValidationError  # noqa: E402
REFUSAL = ("control '{control}' is not read by this answer (overview_diff, against, against=HEAD); "
           "{control} is read by: overview; controls this answer reads: ")


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    root.mkdir()
    repo = pygit2.init_repository(str(root))
    (root / 'app.py').write_text('from helper import VALUE\n\ndef choose(v):\n    return VALUE\n', encoding='utf-8')
    (root / 'helper.py').write_text('VALUE = 1\n', encoding='utf-8')
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature('fixture', 'fixture@example.invalid')
    repo.create_commit('HEAD', signature, signature, 'fixture', repo.index.write_tree(), [])
    (root / 'helper.py').write_text('import app\nVALUE = 1\n', encoding='utf-8')  # a change to compare
    monkeypatch.chdir(tmp_path)
    return root


def _json(response):
    return json.loads(response.stdout) if response.stdout.strip().startswith('{') else {}


def _without_volatile(doc):
    doc = json.loads(json.dumps(doc))
    for key in ('execution', 'timing', 'elapsed', 'generated_at'):
        doc.pop(key, None)
    (doc.get('meta') or {}).pop('timing', None)
    return doc


def _forbid_analysis(monkeypatch):
    from reveal.adapters import overview
    from reveal.diff import architecture_diff

    def forbidden(*args, **kwargs):
        raise AssertionError('a refused comparison reached analysis')
    for owner, name in ((overview, '_run_scope'), (overview, '_run_imports_analysis'),
                        (architecture_diff, 'run_architecture_diff')):
        monkeypatch.setattr(owner, name, forbidden)


def _assert_refused(response, control):
    assert response.returncode == 2, (response.returncode, response.stderr)
    assert REFUSAL.format(control=control) in response.stderr, response.stderr
    answer = _json(response)  # the invalid-request document keeps the comparison's identity
    assert answer['type'] == 'overview_diff' and answer['error'], answer


def test_the_comparison_refuses_a_map_control(project):
    _assert_refused(run('overview', 'proj', '--against', 'HEAD', '--imports', 'off', '--format', 'json'), 'imports')


@pytest.mark.parametrize('value', ['off', 'on'])
def test_the_comparison_refuses_a_map_control_on_the_api_before_analysis(project, monkeypatch, value):
    _forbid_analysis(monkeypatch)
    with pytest.raises(RequestValidationError, match="'imports' is not read by this answer"):
        api.query('overview', 'proj', against='HEAD', imports=value)


def test_the_comparison_refuses_a_map_control_on_mcp(project):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_run
    text = reveal_run(['overview', 'proj', '--against', 'HEAD', '--imports', 'off'])
    assert REFUSAL.format(control='imports') in text, text


def test_all_is_satisfied_quietly_on_the_comparison(project):
    """The comparison has no cap --all lifts: --all answers as without it, exit 0, no note (Scott 2026-11-18)."""
    form = ('overview', 'proj', '--against', 'HEAD')
    plain, lifted = run(*form, '--format', 'json'), run(*form, '--all', '--format', 'json')
    assert plain.returncode == lifted.returncode == 0, (plain.stderr, lifted.stderr)
    assert _without_volatile(_json(lifted)) == _without_volatile(_json(plain))
    assert _json(plain)['type'] == 'overview_diff'
    assert '--all' not in lifted.stderr, lifted.stderr


# --- negative controls: the answers that read these controls answer as before -------------------------------------

@pytest.mark.parametrize('flags', [('--imports', 'off'), ('--imports', 'on'), ('--all',), ('--limit', '2')])
def test_the_map_reads_its_controls(project, flags):
    response = run('overview', 'proj', *flags, '--format', 'json')
    assert response.returncode == 0, response.stderr
    assert _json(response)['type'] == 'overview'
    assert 'not read by this answer' not in response.stderr


def test_the_comparison_reads_limit(project):
    response = run('overview', 'proj', '--against', 'HEAD', '--limit', '2', '--format', 'json')
    assert response.returncode == 0, response.stderr
    answer = _json(response)
    assert answer['type'] == 'overview_diff'
    assert answer['deltas']['complexity_centroid']['top_n'] == 8  # max(limit, 1) * 4
    assert api.query('overview', 'proj', against='HEAD', limit=1)['deltas']['complexity_centroid']['top_n'] == 4


@pytest.mark.parametrize('against', [('--against', 'HEAD'), ()])
def test_an_obsolete_control_keeps_its_own_message_on_both_answers(project, against):
    response = run('overview', 'proj', *against, '--no-git', '--format', 'json')
    assert response.returncode == 2
    assert 'overview no longer collects Git history' in response.stderr, response.stderr
