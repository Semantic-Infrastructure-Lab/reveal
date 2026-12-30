"""BACK-3262: ``check``'s I003 and ``imports --violations`` read the same layers, from every config source.

I003 had its own reader: it opened the nearest ``.reveal.yaml`` itself. Layers in ``pyproject.toml``, in the file
``REVEAL_CONFIG`` names or in the user's config were enforced by ``imports --violations`` and not by ``check`` (no
finding, exit 0); with ``REVEAL_CONFIG`` set, ``check`` still enforced the project file it should not have read; and a
nested ``.reveal.yaml`` without layers hid its parent's. ``imports FILE --violations`` had the root half of the gap: it
judged one file from the folder of the nearest ``.reveal.yaml`` only.

The rule: whatever the source, the two commands name the same files. A project's own ``.reveal.yaml`` is the sibling
that already passed.
"""
import json

import pytest

from conftest import _run_reveal_direct

_YAML = ('architecture:\n  layers:\n    - name: low\n      paths: ["low/**"]\n      deny_imports: ["high"]\n')
_TOML = ('[[tool.reveal.architecture.layers]]\nname = "low"\npaths = ["low/**"]\ndeny_imports = ["high"]\n')
# The reverse layering, which no file of the project violates: what a file that must not be read declares.
_OTHER = _YAML.replace('low', 'none')

# source -> ({file relative to the project: text}, the file REVEAL_CONFIG names)
_SOURCES = {
    'reveal_yaml': ({'.reveal.yaml': _YAML}, None),
    'pyproject': ({'pyproject.toml': _TOML}, None),
    'pyproject_beside_a_reveal_yaml': ({'.reveal.yaml': 'root: false\n', 'pyproject.toml': _TOML}, None),
    'selected': ({'ci.yaml': _YAML}, 'ci.yaml'),
    'selected_in_a_subfolder': ({'config/ci.yaml': _YAML}, 'config/ci.yaml'),
    'selected_outside': ({'../ci.yaml': _YAML}, '../ci.yaml'),
    'selected_beside_a_project_file': ({'ci.yaml': _YAML, '.reveal.yaml': _OTHER}, 'ci.yaml'),
    'user': ({'../xdg/reveal/config.yaml': _YAML}, None),
    'parent_of_a_nested_file': ({'.reveal.yaml': _YAML, 'low/.reveal.yaml': 'rules:\n  disable: [E501]\n'}, None),
}
# Sources that declare nothing for this project: neither command may name a file.
_NO_LAYERS = {
    'none': ({}, None),
    'selected_replaces_the_project_file': ({'ci.yaml': 'rules:\n  disable: [E501]\n', '.reveal.yaml': _YAML}, 'ci.yaml'),
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    monkeypatch.delenv('REVEAL_CONFIG', raising=False)
    root = tmp_path / 'proj'
    (root / '.git').mkdir(parents=True)
    for rel, text in {'low/__init__.py': '', 'low/m.py': 'import high\n', 'high/__init__.py': '',
                      'high/h.py': 'import low\n'}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding='utf-8')
    monkeypatch.chdir(root)

    def write(files, selected):
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding='utf-8')
        if selected is not None:
            monkeypatch.setenv('REVEAL_CONFIG', str(root / selected))
        return root
    return write


def _checked(target):
    run = _run_reveal_direct('check', target, '--select', 'I003', '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
    doc = json.loads(run.stdout)
    if 'files' in doc:
        return sorted(row['file'] for row in doc['files'] if row['detections'])
    return sorted({found['file_path'] for found in doc['detections']})


def _violations(target):
    run = _run_reveal_direct('imports', target, '--violations', '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
    return sorted({row['from_file'] for row in json.loads(run.stdout)['violations']})


@pytest.mark.parametrize('source', sorted(_SOURCES))
def test_both_commands_enforce_the_layers(project, source):
    project(*_SOURCES[source])
    assert (_checked('.'), _violations('.')) == (['low/m.py'], ['low/m.py'])


@pytest.mark.parametrize('source', sorted(_SOURCES))
def test_both_commands_judge_one_file_the_same(project, source):
    project(*_SOURCES[source])
    assert (_checked('low/m.py'), _violations('low/m.py')) == (['low/m.py'], ['low/m.py'])
    assert (_checked('high/h.py'), _violations('high/h.py')) == ([], [])


@pytest.mark.parametrize('source', sorted(_NO_LAYERS))
def test_both_commands_are_silent_without_layers(project, source):
    project(*_NO_LAYERS[source])
    assert (_checked('.'), _violations('.')) == ([], [])
    text = _run_reveal_direct('imports', '.', '--violations').stdout
    assert 'NOT CONFIGURED' in text and 'pyproject.toml' in text  # any config file will do, so no one kind is asked for


@pytest.mark.parametrize('source', ['reveal_yaml', 'pyproject'])
def test_layers_are_read_from_the_folder_that_declares_them(project, source):
    """A package's own layers are relative to the package, not to the repository around it."""
    files, _selected = _SOURCES[source]
    root = project({f'pkg/{name}': text for name, text in files.items()}, None)
    for rel, text in {'__init__.py': '', 'low/__init__.py': '', 'low/m.py': 'from ..high import h\n',
                      'high/__init__.py': '', 'high/h.py': ''}.items():
        (root / 'pkg' / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / 'pkg' / rel).write_text(text, encoding='utf-8')
    assert _checked('.') == ['pkg/low/m.py']
    assert _violations('pkg') == ['low/m.py']


@pytest.mark.parametrize('name,text', [('.reveal.yaml', 'architecture:\n  layers: 5\n'),
                                       ('pyproject.toml', '[tool.reveal.architecture]\nlayers = 5\n')])
def test_an_unusable_layer_setting_names_the_file_that_holds_it(project, name, text):
    project({name: text}, None)
    for argv in (('check', '.', '--select', 'I003'), ('imports', '.', '--violations')):
        run = _run_reveal_direct(*argv)
        assert run.returncode == 2, (argv, run.returncode, run.stdout[-600:], run.stderr[-600:])
        said = run.stdout + run.stderr
        assert name in said and "'architecture.layers' must be a list" in said, said
