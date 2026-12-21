"""BACK-1821: `calls --callers` follows a JS/TS default import to the name the target's `export default` binds, and one
caller that renders a name through one spelling and calls it through another keeps both lines."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.adapters.ast.call_graph import build_alias_map
from reveal.analyzers.imports.javascript import JavaScriptExtractor

FILES = {
    'Button.js': 'export default function Button(props) {\n  return props.label;\n}\n',
    'Card.js': 'function Card() { return 1; }\nexport default Card;\n',
    'Panel.tsx': 'export default class Panel { render() { return 1; } }\n',
    'anon.js': 'export default () => 1;\n',
    'App.js': "import Btn from './Button';\nimport Crd from './Card';\n\n"
              "export function App() {\n  return Btn({ label: 'x' }) + Crd();\n}\n",
    'Shop.jsx': "import Btn from './Button';\nimport Button from './Button';\n\n"
                "export function Shop() {\n  const a = <Btn label=\"a\" />;\n  return Button({}) + a;\n}\n",
    'Anon.js': "import thing from './anon';\n\nexport function useIt() {\n  return thing();\n}\n",
}


@pytest.fixture
def project(tmp_path):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('name, exported', [('Button.js', 'Button'), ('Card.js', 'Card'), ('Panel.tsx', 'Panel'),
                                            ('anon.js', None), ('App.js', None)])
def test_default_export_name_per_form(project, name, exported):
    assert JavaScriptExtractor().default_export_name(project / name) == exported


def test_a_default_import_binds_its_local_name_to_the_export(project):
    assert build_alias_map(str(project / 'App.js')) == {'Btn': 'Button', 'Crd': 'Card'}
    assert build_alias_map(str(project / 'Anon.js')) == {}  # an anonymous default binds no name


def _callers(project: Path, name: str):
    proc = subprocess.run([sys.executable, '-m', 'reveal', 'calls', str(project), '--callers', name, '--format', 'json'],
                          capture_output=True, text=True, encoding='utf-8', cwd=project)
    assert proc.returncode == 0, proc.stderr
    return {Path(c['file']).name: c for c in json.loads(proc.stdout)['levels'][0]['callers']}


def test_callers_follow_default_imports(project):
    button = _callers(project, 'Button')
    assert button['App.js']['call_expr'] == 'Btn' and button['App.js']['call_lines'] == [5]
    assert set(_callers(project, 'Card')) == {'App.js'}


def test_jsx_through_the_alias_and_a_call_through_the_name_keep_both_lines(project):
    shop = _callers(project, 'Button')['Shop.jsx']
    assert shop['call_lines'] == [6]
    assert shop['reference_lines'] == [5]
    assert shop['relationship'] == 'call_and_jsx_reference'
