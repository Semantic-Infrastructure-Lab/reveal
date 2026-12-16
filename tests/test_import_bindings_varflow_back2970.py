"""An import statement binds names; it reads none (BACK-2970).

Variable flow walked an import like any expression, so every identifier in it was a READ: a function's own
``import subprocess`` listed ``subprocess`` under ``--view boundary``'s INPUTS (first read at the import line), and so
did the module path (``json``, ``xml``, ``etree``), the imported name behind an alias (``loads`` in
``from json import loads as ld``) and, in Rust, the path of a ``use`` (``std``, ``Write`` in ``Write as W``). An import
now writes the names it binds (``import a.b`` binds ``a``; an alias binds the alias; a Rust ``use`` its last segment
or alias; JS default, namespace and named specifiers) and reads nothing. A module-level import read inside the
function is still an input: the function does not bind it.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

PYTHON = '''import os


def local(cmd):
    import subprocess
    from json import loads as ld, dumps
    import xml.etree.ElementTree as ET
    import a.b.c
    return subprocess.run(cmd), ld(cmd), dumps(cmd), ET, a, os
'''

RUST = '''fn f(n: u8) -> u8 {
    use std::fmt::{self, Write as W, Display};
    use std::io::Read;
    let total = n + k;
    total
}
'''

JS = '''import d from "m";
import * as ns from "m";
import { a, b as c } from "m";
const y = d(a) + c + ns + z;
'''


def boundary_inputs(path, *element):
    result = run(str(path), *element, '--view', 'boundary', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return [row['var'] for row in json.loads(result.stdout)['findings'] if row['kind'] == 'input']


def test_python_function_level_imports_are_not_inputs(tmp_path):
    path = tmp_path / 'm.py'
    path.write_text(PYTHON, encoding='utf-8')
    assert boundary_inputs(path, 'local') == ['cmd', 'os']


def test_python_varflow_starts_with_the_binding(tmp_path):
    path = tmp_path / 'm.py'
    path.write_text(PYTHON, encoding='utf-8')
    result = run(str(path), 'local', '--varflow', 'subprocess')
    assert result.returncode == 0, result.stderr
    kinds = [line.split()[0] for line in result.stdout.splitlines() if line.strip()[:5] in ('READ ', 'WRITE')]
    assert kinds == ['WRITE', 'READ'], result.stdout


def test_rust_use_inside_a_function_is_not_an_input(tmp_path):
    path = tmp_path / 'm.rs'
    path.write_text(RUST, encoding='utf-8')
    assert boundary_inputs(path, 'f') == ['n', 'k']


def test_js_import_bindings_in_a_line_range(tmp_path):
    path = tmp_path / 'm.js'
    path.write_text(JS, encoding='utf-8')
    assert boundary_inputs(path, ':1-4') == ['z']
