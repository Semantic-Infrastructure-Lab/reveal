"""Independent Depends consumers disclose actual required directory loss."""

import json
import os
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.utils.exclusions import exclusion_scope


def write(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    return path


def tree(root, *, positive=False, marker=True):
    if marker:
        write(root / 'pyproject.toml', '[project]\nname="depends-fixture"\n')
    target = write(root / 'target.py', 'VALUE = 1\n')
    child = root / 'included_child'
    write(child / 'hidden.py', 'import target\n')
    if positive:
        write(root / 'visible.py', 'import target\n')
    return target, child


def deny(monkeypatch, children, *, unknown=False):
    real = os.scandir
    children = {child.resolve() for child in children}
    attempts = []

    def scandir(path):
        if Path(path).resolve() in children:
            attempts.append(Path(path))
            if unknown:
                raise PermissionError('independent Depends unlocated enumeration loss')
            raise PermissionError(13, 'independent Depends required directory loss', str(path))
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    return attempts


# imports --importers is the current route; depends:// is refused. BACK-2944 accepted what differs: the
# replacement exits 3 on a partial scan, has no _meta.confidence or undercount_possible (meta.warnings says it) and
# writes a dot answer's warning to stderr.
ROUTES = ['imports']
PARTIAL_EXIT = {'imports': 3, 'depends': 0}


def warning(result, route='depends'):
    warnings = [entry for entry in result.get('meta', {}).get('warnings', [])
                if entry.get('type') == 'analysis_incomplete']
    assert len(warnings) == 1, 'one shared structured directory warning must reach the public answer'
    entry = warnings[0]
    assert entry['unit'] == 'directories'
    assert 'missing file population is unknown' in entry['message']
    assert 'PermissionError' in entry['message']
    if route == 'depends':
        assert result['warning'].count(entry['message']) == 1
    return entry


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('positive', [False, True])
@pytest.mark.parametrize('scope', ['file', 'directory'])
def test_actual_text_qualifies_negative_and_positive_counts(tmp_path, monkeypatch, positive, scope, route):
    target, child = tree(tmp_path, positive=positive)
    deny(monkeypatch, [child])
    resource = target if scope == 'file' else tmp_path
    argv = ('imports', resource, '--importers', '--limit', '1') if route == 'imports' else (f'depends://{resource}?top=1',)
    response = run(*argv, '--format', 'text')
    assert response.returncode == PARTIAL_EXIT[route]
    assert response.stdout.count('missing file population is unknown') == 1
    assert 'nothing imports this module' not in response.stdout
    assert 'No internal imports found.' not in response.stdout
    assert 'No importers found.' not in response.stdout
    if route == 'depends':
        if positive:
            assert 'observed' in response.stdout.lower()
    elif positive:
        # The replacement does not call the count "observed": its warning stands above the count.
        assert response.stdout.index('missing file population is unknown') < response.stdout.index('Importers')
    else:
        assert 'No importers observed' in response.stdout and 'may be incomplete' in response.stdout


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('output_format', ['text', 'json'])
def test_public_global_formats_retain_single_loss_disclosure_and_exit(tmp_path, monkeypatch, output_format, route):
    target, child = tree(tmp_path, positive=True)
    deny(monkeypatch, [child])
    argv = ('imports', target, '--importers') if route == 'imports' else (f'depends://{target}',)
    response = run(*argv, '--format', output_format)
    assert response.returncode == PARTIAL_EXIT[route]
    if output_format == 'json':
        result = json.loads(response.stdout)
        assert result['count'] == 1
        warning(result, route)
    else:
        assert response.stdout.count('missing file population is unknown') == 1


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('positive', [False, True])
def test_dot_loss_is_commented_once_and_preserves_observed_edges(tmp_path, monkeypatch, positive, route):
    _, child = tree(tmp_path, positive=positive)
    deny(monkeypatch, [child])
    argv = ('imports', tmp_path, '--importers', '--limit', '1', '--format', 'dot') if route == 'imports' \
        else (f'depends://{tmp_path}?format=dot&top=1', '--format', 'text')
    response = run(*argv)
    assert response.returncode == PARTIAL_EXIT[route]
    assert response.stdout.startswith('digraph modules {' if route == 'imports' else 'digraph depends {')
    assert response.stdout.rstrip().endswith('}')
    said = response.stderr if route == 'imports' else response.stdout
    messages = [line for line in said.splitlines() if 'missing file population is unknown' in line]
    assert len(messages) == 1
    if route == 'imports':
        assert 'missing file population is unknown' not in response.stdout
    else:
        assert messages[0].lstrip().startswith('//')
    assert ('"visible.py" -> "target.py";' in response.stdout) == positive


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('output_format', ['grep', 'typed'])
def test_unsupported_global_formats_keep_existing_rejection_without_discovery(tmp_path, monkeypatch, output_format,
                                                                             route):
    target, child = tree(tmp_path, positive=True)
    if route == 'depends':
        argv = (f'depends://{target}', '--format', output_format)
    else:
        flags = ('--format', 'grep') if output_format == 'grep' else ('--typed', '--format', 'json')
        argv = ('imports', target, '--importers', *flags)
    clean = run(*argv)
    attempts = deny(monkeypatch, [child])
    lost = run(*argv)
    assert attempts == []
    assert clean.returncode == lost.returncode == 2
    assert clean.stdout == lost.stdout and clean.stderr == lost.stderr


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('provenance', [False, True])
def test_decorated_mcp_retains_normal_answer_with_loss(tmp_path, monkeypatch, provenance, route):
    from reveal.mcp_server import _ToolFailure, reveal_query, reveal_run
    target, child = tree(tmp_path)
    deny(monkeypatch, [child])
    if route == 'depends':
        answer = reveal_query(f'depends://{target}', provenance=provenance)
    else:
        flags = ['--format', 'json', '--provenance'] if provenance else []
        answer = reveal_run(['imports', str(target), '--importers', *flags])
    assert isinstance(answer, str) and not isinstance(answer, _ToolFailure)
    if provenance:
        result = json.loads(answer)
        warning(result, route)
        if route == 'depends':
            assert result['_meta']['confidence'] == 'reduced'
    else:
        assert answer.count('missing file population is unknown') == 1


@pytest.mark.parametrize('route', ROUTES)
def test_json_sidecar_and_provenance_keep_the_same_loss_evidence(tmp_path, monkeypatch, route):
    target, child = tree(tmp_path / 'project', positive=True)
    sidecar = tmp_path / 'answer.json'
    deny(monkeypatch, [child])
    if route == 'imports':
        argv = ('imports', target, '--importers', '--limit', '1', '--provenance', '--output', f'json={sidecar}')
    else:
        argv = (f'depends://{target}?top=1', '--provenance', '--also-json', sidecar)
    response = run(*argv)
    assert response.returncode == PARTIAL_EXIT[route]
    result = json.loads(sidecar.read_text(encoding='utf-8'))
    assert result['count'] == 1
    warning(result, route)
    assert response.stdout.count('missing file population is unknown') == 1


