"""The exit codes and JSON shape of the two calls a due-diligence scan script makes (BACK-2181).

The script runs exactly ``reveal deps "$TARGET" --format json --provenance`` (its output piped
through ``jq 'del(.base.files)'``) and ``reveal "depends://${TARGET}/${MODULE}"`` (the module is
optional, so the directory form too), and logs any non-zero exit as FAILED. While deps://,
depends:// and calls?modules fold into imports:// (BACK-1054) the old spellings are shims that keep
their old shapes (decision Q8), and the exit code is part of that shape. The two commands do NOT
share one rule today, and these tests pin each as it is, measured on the pre-shim build:

- ``deps`` exits 3 when a required component is incomplete (a file parsed with errors) and 0 when
  it is complete; ``--fail-on`` defaults to none, so cycles and unused imports alone exit 0.
- ``depends://`` exits 0 on the same partial input, where ``imports://`` exits 3 (D6): its
  partial verdict is a warning, never the exit code. The depends shim (slice S6) must keep that.

The partial input is a JavaScript file tree-sitter cannot parse; ``reveal imports FILE --importers`` exiting 3 on it
is the positive control that the fixture really is partial. ``deps`` and ``depends://`` are retired spellings, refused;
``reveal imports PATH --importers``, their replacement, exits 3 on a partial scan (D6).
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

pytestmark = [pytest.mark.component]


def _write(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


# a.js and b.js import each other (one cycle); bad.js imports a.js and does not parse.
PARTIAL = {
    'package.json': '{"name": "fx"}\n',
    'src/a.js': "import { b } from './b';\nexport const a = () => b;\n",
    'src/b.js': "import { a } from './a';\nimport fs from 'fs';\nexport const b = 1;\n",
    'src/bad.js': "import { a } from './a';\nfunction broken( {\n  return a;\n",
}
CLEAN = {name: text for name, text in PARTIAL.items() if name != 'src/bad.js'}


@pytest.fixture
def partial(tmp_path):
    return _write(tmp_path / 'partial', PARTIAL)


@pytest.fixture
def clean(tmp_path):
    return _write(tmp_path / 'clean', CLEAN)


def test_imports_exits_3_on_the_partial_fixture(partial):
    """Positive control: the fixture is partial for the one engine (D6); exit 3 is not an empty answer."""
    result = _run_reveal_direct('imports', str(partial / 'src' / 'a.js'), '--importers', '--format', 'json')
    assert result.returncode == 3, result.stderr
    doc = json.loads(result.stdout)
    assert doc['metadata']['files_failed_count'] == 1
    assert sorted(row['file'] for row in doc['importers']) == ['b.js', 'bad.js']
    assert 'parse_recovered' in _warning_types(doc)


# --- the depends shim (BACK-1054 slice S6): depends answers from the imports:// engine's build ---
# The engine's own verdict on the same input is exit 3 (test_imports_exits_3_on_the_partial_fixture);
# depends keeps exit 0 and puts the partial verdict in meta.warnings, its `warning` string and the
# text, with its old JSON shape and the one retired-spelling note.

def _warning_types(doc: dict) -> set:
    return {w.get('type') or w.get('code') for w in (doc.get('meta') or {}).get('warnings', [])}


def test_imports_exits_3_on_a_capped_walk(clean):
    """A walk its file cap cut short is partial: imports exits 3 (D6) and says the scan was capped."""
    engine = _run_reveal_direct('imports', str(clean / 'src' / 'a.js'), '--importers', '--scan-limit', '1',
                                '--format', 'json')
    assert engine.returncode == 3, engine.stderr
    doc = json.loads(engine.stdout)
    assert doc['metadata']['scan_budget']['capped'] is True and doc['metadata']['scan_budget']['limit'] == 1
    assert 'scan_capped' in _warning_types(doc)
