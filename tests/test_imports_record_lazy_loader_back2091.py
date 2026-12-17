"""Each import record says why its edge is lazy (BACK-2091).

``reveal imports FILE.js --format json`` gave no field for where an import sits or whether it is a loader call, so a
user could not see why ``--lazy exclude`` dropped an edge. Each record now carries ``lazy`` (it sits in a function or
lambda body) and ``loader`` (``import()``, ``require()``); null where the language does not record it.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


def test_js_records_say_lazy_and_loader(tmp_path):
    (tmp_path / 'm.js').write_text("import a from './a.js';\nfunction f() { return import('./b.js'); }\n"
                                   "const c = require('./c.js');\n", encoding='utf-8')
    for name in ('a', 'b', 'c'):
        (tmp_path / f'{name}.js').write_text('export default 1;\n', encoding='utf-8')
    document = json.loads(run('imports', (tmp_path / 'm.js').as_posix(), '--format', 'json').stdout)
    rows = {row['line']: (row['lazy'], row['loader']) for row in document['files']['m.js']}
    assert rows == {1: (False, False), 2: (True, True), 3: (False, True)}


def test_a_language_that_does_not_record_it_says_null(tmp_path):
    (tmp_path / 'm.go').write_text('package m\n\nimport "fmt"\n\nfunc F() { fmt.Println() }\n', encoding='utf-8')
    document = json.loads(run('imports', (tmp_path / 'm.go').as_posix(), '--format', 'json').stdout)
    (row,) = document['files']['m.go']
    assert row['lazy'] is None
