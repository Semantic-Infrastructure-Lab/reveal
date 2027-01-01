"""A ``jq`` line the documents print for ``reveal diff`` selects no function whose complexity was not measured (BACK-3573).

Such a side is null, and so is ``complexity_delta``. In ``jq`` null is less than every number, so ``.complexity_delta < 0``
listed the function among the improvements.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct

pytestmark = [pytest.mark.cli, pytest.mark.skipif(shutil.which('jq') is None, reason='jq is not installed')]

PACKAGE = Path(reveal.__file__).parent
# Every jq program in a shipped document or help text that compares the delta: (where, program).
PROGRAMS = [(f'{path.name}:{text.count(chr(10), 0, found.start()) + 1}', found.group(1))
            for path in sorted(PACKAGE.rglob('*')) if path.suffix in ('.md', '.yaml', '.py')
            for text in [path.read_text(encoding='utf-8')]
            for found in re.finditer(r"\bjq (?:-\w+ )*'([^']*)'", text)
            if re.search(r'complexity_delta\b[^|]*[<>]', found.group(1))]
NOTHING = {'', '0', 'false'}  # no row, a count of none, and the answer of `length > 0`

DAMAGED = 'fun damaged(\n'
BRANCHES = ''.join(f'    if (a > {n}) {{ return {n} }}\n' for n in range(12))
LONG, SHORT = (f'fun NAME(a: Int): Int {{\n{body}    return 0\n}}\n\n' for body in (BRANCHES, ''))


def _document(folder, old, new):
    (folder / 'old.kt').write_text(old, encoding='utf-8')
    (folder / 'new.kt').write_text(new, encoding='utf-8')
    return _run_reveal_direct('diff', str(folder / 'old.kt'), str(folder / 'new.kt'), '--format', 'json').stdout


def _selected(folder, program, document):
    (folder / 'program.jq').write_text(program, encoding='utf-8')
    done = subprocess.run(['jq', '-r', '-f', str(folder / 'program.jq')], input=document, capture_output=True, text=True,
                          encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.mark.parametrize('where, program', PROGRAMS, ids=[where for where, _ in PROGRAMS])
def test_it_selects_what_was_measured_alone(tmp_path, where, program):
    repaired = LONG.replace('NAME', 'damaged')
    for old, new in ((DAMAGED, repaired), (repaired, DAMAGED)):
        document = _document(tmp_path, old, new)
        row, = json.loads(document)['diff']['functions']
        assert (row['change'], row['complexity_delta']) == ('modified', None)  # the case this test is for
        assert _selected(tmp_path, program, document) in NOTHING
    # The control: with both sides measured, the same line finds the function that got simpler, or the one that did not.
    measured = _document(tmp_path, LONG.replace('NAME', 'simpler') + SHORT.replace('NAME', 'harder'),
                         SHORT.replace('NAME', 'simpler') + LONG.replace('NAME', 'harder'))
    deltas = {row['name']: row['complexity_delta'] for row in json.loads(measured)['diff']['functions']}
    assert deltas == {'simpler': -12, 'harder': 12}
    found = _selected(tmp_path, program, measured)
    assert found not in NOTHING
    if 'length' not in program:
        assert ('simpler' in found, 'harder' in found) == (('< 0' in program), ('< 0' not in program))


def test_the_lines_that_look_for_an_improvement_are_among_them():
    """The control on the pattern above."""
    assert sum('< 0' in program for _, program in PROGRAMS) == 6
    assert len(PROGRAMS) > 15
