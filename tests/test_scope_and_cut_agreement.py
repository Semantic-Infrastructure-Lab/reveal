"""Two routes to one number give the same number, and it is the one a reader counts (BACK-3149).

``overview DIR`` and ``imports DIR --scope path`` count a package folder's importers; a cut list says the same shown
and total in text and in JSON. Every expected number is read off the planted files, so two equal wrong answers fail.
"""
import json
import re
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal import api

# language: (files, the folder asked about, the imported file, how many files in the folder import it)
PACKAGES = {
    'python': ({'pyproject.toml': '[project]\nname = "pkg"\n', 'pkg/__init__.py': '', 'pkg/core/__init__.py': '',
                'pkg/core/base.py': 'x = 1\n', 'pkg/core/a.py': 'from pkg.core.base import x\n',
                'pkg/core/b.py': 'from .base import x\n', 'pkg/out.py': 'from pkg.core.base import x\n'},
               'pkg/core', 'base.py', 2),
    'java': ({'pom.xml': '<project/>\n', 'src/main/java/p/core/Base.java': 'package p.core;\npublic class Base {}\n',
              'src/main/java/p/core/x/A.java': 'package p.core.x;\nimport p.core.Base;\nclass A { Base b; }\n',
              'src/main/java/p/core/x/B.java': 'package p.core.x;\nimport p.core.Base;\nclass B { Base b; }\n',
              'src/main/java/p/Out.java': 'package p;\nimport p.core.Base;\nclass Out { Base b; }\n'},
             'src/main/java/p/core', 'Base.java', 2),
    'kotlin': ({'src/p/core/Base.kt': 'package p.core\nclass Base\n',
                'src/p/core/x/A.kt': 'package p.core.x\nimport p.core.Base // why\nclass A(val b: Base)\n',
                'src/p/core/x/B.kt': 'package p.core.x\nimport p.core.Base\nclass B(val b: Base)\n',
                'src/p/Out.kt': 'package p\nimport p.core.Base\nclass Out(val b: Base)\n'},
               'src/p/core', 'Base.kt', 2),
    'typescript': ({'package.json': '{"name": "m"}\n', 'tsconfig.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}\n',
                    'src/core/base.ts': 'export const x = 1;\n', 'src/core/a.ts': "import { x } from './base';\nexport const a = x;\n",
                    'src/core/b.ts': "import { x } from '@/core/base';\nexport const b = x;\n",
                    'src/out.ts': "import { x } from './core/base';\nexport const o = x;\n"},
                   'src/core', 'base.ts', 2),
    'rust': ({'Cargo.toml': '[package]\nname = "m"\nversion = "0.1.0"\nedition = "2021"\n', 'src/lib.rs': 'pub mod core;\nuse crate::core::base::f;\n',
              'src/core/mod.rs': 'pub mod base;\npub mod a;\npub mod b;\n', 'src/core/base.rs': 'pub fn f() {}\n',
              'src/core/a.rs': 'use crate::core::base::f;\npub fn a() { f() }\n', 'src/core/b.rs': 'use super::base::f;\npub fn b() { f() }\n'},
             'src/core', 'base.rs', None),  # mod.rs declares it: whether that is an import is the engine's rule, so only agreement
    'c': ({'Makefile': 'all:\n', 'src/core/base.h': 'int f(void);\n', 'src/core/a.c': '#include "base.h"\n', 'src/core/b.c': '#include "base.h"\n',
           'src/out.c': '#include "core/base.h"\n'}, 'src/core', 'base.h', 2),
}


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def _counts(folder, name):
    overview = {Path(row['file']).name: row['fan_in'] for row in api.query('overview', folder)['map']['fan_in']['rows']}
    entries = api.query('imports', folder, sort='-fan-in', scope='path')['entries']
    return overview.get(name, 0), {Path(row['file']).name: row['fan_in'] for row in entries}.get(name, 0)


@pytest.mark.parametrize('language', list(PACKAGES))
def test_overview_and_imports_count_a_folders_importers_alike(tmp_path, language):
    files, folder, name, expected = PACKAGES[language]
    _write(tmp_path, files)
    overview, imports = _counts((tmp_path / folder).as_posix(), name)
    assert overview == imports > 0
    if expected is not None:
        assert overview == expected


def test_the_check_sees_an_importer_that_goes_missing(tmp_path):
    """The broken control: without one of its importers the planted count is no longer the answer."""
    files, folder, name, expected = PACKAGES['python']
    _write(tmp_path, {k: v for k, v in files.items() if not k.endswith('/a.py')})
    assert _counts((tmp_path / folder).as_posix(), name) == (expected - 1, expected - 1)


CUT = {'t.py': 'def t():\n    pass\n', **{f'm{i}.py': f'import t\n\n\ndef f{i}():\n    t.t()\n' for i in range(5)}}
# command, rows shown, rows there are
CUTS = [
    (['calls', '{d}', '--callers', 't'], 2, 5),
    (['ast', '{d}', '--kind', 'function'], 2, 6),
    (['imports', '{d}', '--importers', '{d}/t.py'], 2, 5),
    (['imports', '{d}', '--sort=-fan-in'], 2, 6),
    (['metrics', '{d}'], 2, 6),
]


@pytest.mark.parametrize('command,shown,total', CUTS, ids=[' '.join(c[0]).replace('{d}', 'DIR') for c in CUTS])
def test_text_and_json_say_the_same_cut(tmp_path, command, shown, total):
    _write(tmp_path, CUT)
    argv = [part.replace('{d}', tmp_path.as_posix()) for part in command]
    text = _run_reveal_direct(*argv, '--limit', str(shown))
    said = re.findall(r'showing (\d+) of (\d+)', text.stdout + text.stderr)
    document = json.loads(_run_reveal_direct(*argv, '--limit', str(shown), '--format', 'json').stdout)
    cut = [(w['shown'], w['total']) for w in document['meta']['warnings'] if w.get('type') == 'truncated']
    assert {(int(a), int(b)) for a, b in said} == set(cut) == {(shown, total)}
    whole = _run_reveal_direct(*argv, '--limit', '0')
    assert whole.returncode == 0 and 'showing' not in whole.stdout + whole.stderr
