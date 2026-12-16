"""Importer resolution through ``reveal imports FILE --importers`` (BACK-2939).

The scenarios the removed depends:// adapter was tested on: who imports a file, re-export barrels, the honest-decline
caveat on a negative, a Gradle root, star imports. The answers are the imports engine's (one resolution cascade); only
the shape differs from depends' (``importers`` rows, an ``unresolved_imports`` warning, no ``undercount_possible``).
"""

import json
import textwrap
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.imports import ImportsAdapter

pytestmark = pytest.mark.component


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding='utf-8')


def _importers(target: Path) -> dict:
    return ImportsAdapter(str(target), 'importers').get_structure()


def _names(answer: dict) -> set:
    return {Path(row['file']).name for row in answer['importers']}


def _unresolved(answer: dict) -> list:
    return [w for w in answer.get('meta', {}).get('warnings', []) if w.get('type') == 'unresolved_imports']


@pytest.fixture
def simple_pkg(tmp_path):
    """utils (no imports), models imports utils, api imports utils and models, cli imports models."""
    _write(tmp_path / 'pkg' / 'utils.py', 'def helper(): pass\n')
    _write(tmp_path / 'pkg' / 'models.py', 'from .utils import helper\nclass User: pass\n')
    _write(tmp_path / 'pkg' / 'api.py', 'from .utils import helper\nfrom .models import User\ndef handler(): pass\n')
    _write(tmp_path / 'pkg' / 'cli.py', 'from .models import User\ndef main(): pass\n')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "test"\n', encoding='utf-8')
    return tmp_path


@pytest.fixture
def barrel_pkg(tmp_path):
    """target.ts is imported by consumer.ts and re-exported by the index.ts barrel (BACK-548)."""
    _write(tmp_path / 'src' / 'target.ts', 'export class Thing {}\n')
    _write(tmp_path / 'src' / 'consumer.ts', "import { Thing } from './target';\nnew Thing();\n")
    _write(tmp_path / 'src' / 'index.ts', "export * from './target';\nexport { Other } from './other';\n")
    _write(tmp_path / 'src' / 'other.ts', 'export const Other = 1;\n')
    (tmp_path / 'tsconfig.json').write_text('{}\n', encoding='utf-8')
    (tmp_path / 'package.json').write_text('{"name": "demo"}\n', encoding='utf-8')
    return tmp_path


def _ts_project(root: Path, consumer: str) -> Path:
    _write(root / 'target.ts', 'export class Target {}\n')
    _write(root / 'consumer.ts', consumer)
    (root / 'tsconfig.json').write_text('{}\n', encoding='utf-8')
    (root / 'package.json').write_text('{"name": "demo"}\n', encoding='utf-8')
    return root / 'target.ts'


def test_a_file_lists_each_importer_once_with_its_import_line(simple_pkg):
    answer = _importers(simple_pkg / 'pkg' / 'utils.py')
    assert answer['type'] == 'module_importers' and answer['count'] == 2
    assert _names(answer) == {'models.py', 'api.py'}
    for row in answer['importers']:
        assert {'file', 'line', 'names', 'type', 'is_relative'} <= set(row)
    models = next(row for row in answer['importers'] if Path(row['file']).name == 'models.py')
    assert 'helper' in models['names']


def test_a_file_nobody_imports_has_no_importers(simple_pkg):
    answer = _importers(simple_pkg / 'pkg' / 'cli.py')
    assert answer['count'] == 0 and answer['importers'] == []
    assert _names(_importers(simple_pkg / 'pkg' / 'models.py')) == {'api.py', 'cli.py'}


def test_a_missing_file_exits_2(simple_pkg):
    run = _run_reveal_direct('imports', str(simple_pkg / 'pkg' / 'nope.py'), '--importers')
    assert run.returncode == 2, run.stderr


def test_a_star_import_is_typed_as_one(tmp_path):
    _write(tmp_path / 'pkg' / 'constants.py', 'X = 1\n')
    _write(tmp_path / 'pkg' / 'other.py', 'from .constants import *\n')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "test"\n', encoding='utf-8')
    answer = _importers(tmp_path / 'pkg' / 'constants.py')
    assert [row['type'] for row in answer['importers']] == ['star_import']


def test_a_re_export_barrel_is_an_importer_next_to_the_direct_consumer(barrel_pkg):
    answer = _importers(barrel_pkg / 'src' / 'target.ts')
    assert _names(answer) == {'consumer.ts', 'index.ts'}
    assert {Path(row['file']).name: row['type'] for row in answer['importers']}['index.ts'] == 're_export'
    assert _names(_importers(barrel_pkg / 'src' / 'other.ts')) == {'index.ts'}  # negative control: the barrel's other edge


def test_a_negative_with_an_unresolved_intra_project_import_is_caveated(tmp_path):
    target = _ts_project(tmp_path, "import { Gone } from './driver';\nexport const x = new Gone();\n")
    answer = _importers(target)
    assert answer['count'] == 0
    warning, = _unresolved(answer)
    assert 'intra-project' in warning['message'] and 'lower bound' in warning['message']


def test_a_clean_corpus_stays_silent(tmp_path):
    target = _ts_project(tmp_path, "import { Target } from './target';\nexport const x = new Target();\n")
    answer = _importers(target)
    assert answer['count'] == 1 and not _unresolved(answer)


def test_external_imports_do_not_trigger_the_caveat(tmp_path):
    _write(tmp_path / 'app.py', 'import os\nimport sys\nfrom collections import OrderedDict\n')
    _write(tmp_path / 'lonely.py', 'def f(): pass\n')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "t"\n', encoding='utf-8')
    answer = _importers(tmp_path / 'lonely.py')
    assert answer['count'] == 0 and not _unresolved(answer)


def test_a_gradle_root_finds_the_importer_in_a_sibling_package(tmp_path):
    """BACK-498: no .git or pyproject anywhere, only settings.gradle.kts at the true root."""
    (tmp_path / 'settings.gradle.kts').write_text('rootProject.name = "demo"\n', encoding='utf-8')
    _write(tmp_path / 'src/main/java/com/example/util/Helper.java', """\
        package com.example.util;
        public class Helper { public static int add(int a, int b) { return a + b; } }
    """)
    _write(tmp_path / 'src/main/java/com/example/app/Main.java', """\
        package com.example.app;
        import com.example.util.Helper;
        public class Main { public static void main(String[] args) { Helper.add(1, 2); } }
    """)
    answer = _importers(tmp_path / 'src/main/java/com/example/util/Helper.java')
    assert _names(answer) == {'Main.java'}


def test_the_command_answers_the_same_importers_as_json(simple_pkg):
    run = _run_reveal_direct('imports', str(simple_pkg / 'pkg' / 'utils.py'), '--importers', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert _names(json.loads(run.stdout)) == {'models.py', 'api.py'}
