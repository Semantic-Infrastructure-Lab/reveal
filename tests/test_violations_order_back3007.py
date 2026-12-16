"""imports --violations lists its rows in one order on every run: by importing file, then imported file (BACK-3007).

The imported files of one importer came from a set, so their order followed the process's hash seed: CI saw
`--limit 0` and the plain request disagree (test_list_answers_take_limit_back2947 [violations]) on runs whose seeds
differed. Sorting at the source makes the answer a function of the code alone."""
import json
import os
import subprocess
import sys

import pytest

N = 12


@pytest.fixture
def layered(tmp_path):
    """The shape of test_list_answers_take_limit_back2947's tree: each sNN package imports its siblings, and one layer
    denies every sNN, so each importer has several violations whose order the set decided."""
    root = tmp_path / 'pkg'
    root.mkdir()
    (root / '__init__.py').write_text('', encoding='utf-8')
    for i in range(N):
        sub = root / f's{i:02d}'
        sub.mkdir()
        (sub / '__init__.py').write_text('', encoding='utf-8')
        (sub / 'a.py').write_text(f'from pkg.s{i:02d} import b\n', encoding='utf-8')
        (sub / 'b.py').write_text(f'from pkg.s{i:02d} import a\n', encoding='utf-8')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "p"\n', encoding='utf-8')
    (tmp_path / '.reveal.yaml').write_text(
        'architecture:\n  layers:\n    - name: subs\n      paths: ["s"]\n      deny_imports: ['
        + ', '.join(f'"s{i:02d}"' for i in range(N)) + ']\n', encoding='utf-8')
    return tmp_path


def _rows(root, seed):
    env = dict(os.environ, PYTHONHASHSEED=str(seed), REVEAL_DISK_CACHE='0')
    run = subprocess.run([sys.executable, '-m', 'reveal', 'imports', 'pkg', '--violations', '--limit', '0',
                          '--format', 'json'], cwd=root, env=env, capture_output=True, text=True, encoding='utf-8',
                         timeout=120)
    assert run.returncode in (0, 1), run.stderr
    return [(row['from_file'], row['to_file']) for row in json.loads(run.stdout)['violations']]


def test_violation_rows_are_ordered_by_importer_then_imported_file_whatever_the_hash_seed(layered):
    first = _rows(layered, 1)
    assert len(first) >= 6, first  # control: the layer rule fires, so there is an order to keep
    assert first == sorted(first)
    for seed in (2, 3, 4):
        assert _rows(layered, seed) == first
