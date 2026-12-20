"""Java imports of a type's members resolve to the type's file at any depth (BACK-2511, BACK-2517)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli

C = ('package com.ex.util;\npublic class C { public static class Inner { public static class Deep '
     '{ public static final int X = 1; } } public static final int K = 2; }\n')


def _edges(root, importer_body):
    for rel, text in (('com/ex/util/C.java', C), ('com/ex/app/A.java', 'package com.ex.app;\n' + importer_body + 'public class A {}\n')):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    out = subprocess.run([sys.executable, '-m', 'reveal', 'imports', '.', '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=root, timeout=120)
    return {i['module']: i['resolved'] for i in json.loads(out.stdout)['files']['com/ex/app/A.java']}


@pytest.mark.parametrize('line,module', [
    ('import com.ex.util.C.*;\n', 'com.ex.util.C.*'),
    ('import static com.ex.util.C.*;\n', 'com.ex.util.C.*'),
    ('import static com.ex.util.C.K;\n', 'com.ex.util.C.K'),
    ('import static com.ex.util.C.Inner.Deep.X;\n', 'com.ex.util.C.Inner.Deep.X'),
    ('import com.ex.util.C.Inner.Deep;\n', 'com.ex.util.C.Inner.Deep'),
])
def test_member_imports_resolve_to_the_outer_type(tmp_path, line, module):
    assert _edges(tmp_path, line)[module] == 'com/ex/util/C.java'


def test_a_package_wildcard_and_a_missing_type_stay_unresolved(tmp_path):
    edges = _edges(tmp_path, 'import com.ex.nopkg.*;\nimport com.ex.util.Missing.*;\nimport com.ex.util.*;\n')
    assert edges == {'com.ex.nopkg.*': None, 'com.ex.util.Missing.*': None, 'com.ex.util.*': None}
