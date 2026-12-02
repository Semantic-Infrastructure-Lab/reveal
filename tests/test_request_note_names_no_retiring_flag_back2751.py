"""A URI request's note never recommends a spelling that itself retires (BACK-2751, COMMAND_MODEL "Retirement notes").

``overview://.?top=3`` was told ``use reveal overview . --top 3`` beside the row saying ``--top`` retires; ``calls ?root=f``
was told ``--root f``. Where the row's replacement is a flag of the same noun that answers the same (overview ``top``), the request is
recommended in it; every other standalone legacy word has no canonical form, so the request says no note and each retired
spelling says its own row.
"""
import json
import re

import pytest

from conftest import _run_reveal_direct as run
from conftest import without_request_notes
from reveal.cli.invocation import RETIREMENTS
from reveal.cli.routing import canonical

pytestmark = pytest.mark.component


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    g()\n\n\ndef g():\n    pass\n', encoding='utf-8')
    return tmp_path


def _request_note(stderr):
    notes = [line for line in stderr.splitlines() if re.search(r'\b(?:a|an) \w+:// (?:request|query string) is deprecated', line)]
    return notes[0] if notes else None


@pytest.mark.parametrize('query, scheme, recommended', [
    ('top=3', 'overview', 'reveal overview {p} --limit 3'),
])
def test_a_standalone_word_is_recommended_in_its_replacement_flag(tree, query, scheme, recommended):
    result = run(f'{scheme}://{tree.as_posix()}?{query}')
    note = _request_note(result.stderr)
    assert note is not None and note.endswith(f'use {recommended.format(p=tree.as_posix())}.'), result.stderr


@pytest.mark.parametrize('query, scheme', [
    ('top=0', 'overview'),            # top=0 shows no graph rows; no limit value spells that
    ('root=f&depth=2', 'calls'),      # --callees answers the same walk in another result type (conformance rule 24)
    ('uncalled=true', 'calls'),       # the language's own dead-code tool
    ('modules=true', 'calls'),        # another noun
    ('external=true', 'calls'),
    ('top=5', 'surface'),             # text entries only; limit also caps the JSON
    ('hotspots=true', 'metrics'),      # --view hotspots lists the files with findings, the legacy word every file
    ('hotspots=true&top=2', 'metrics'),
    ('files_only=true', 'hotspots'),
    ('functions_only=true', 'hotspots'),
])
def test_a_word_with_no_canonical_form_says_no_request_note_but_its_own_row(tree, query, scheme):
    result = run(f'{scheme}://{tree.as_posix()}?{query}')
    assert _request_note(result.stderr) is None, result.stderr
    assert 'is deprecated and works until 1.0' in result.stderr  # the retired spelling's own row


def test_the_recommended_overview_request_answers_as_the_retiring_one_does(tree):
    """Control: the translation is only worth recommending if it is the same answer."""
    path = tree.as_posix()
    old = run(f'overview://{path}?top=3', '--format', 'json')
    new = run('overview', path, '--limit', '3', '--format', 'json')
    assert old.returncode == new.returncode == 0, (old.stderr, new.stderr)
    strip = lambda doc: {k: v for k, v in without_request_notes(doc).items() if k not in ('meta', 'execution')}  # noqa: E731
    assert strip(json.loads(old.stdout)) == strip(json.loads(new.stdout))


def test_the_table_lists_exactly_the_standalone_words_a_flag_spells():
    """Every standalone retiring word of a declared noun that a flag spells is decided in the table, and nothing else is."""
    from reveal.cli.routing.declared import create_declared_parser, declared_adapter_class
    expected = set()
    for key, row in RETIREMENTS.items():
        match = re.match(r'param:([^.]+)\.(.+)$', key)
        if not match or not row.standalone:
            continue
        noun, word = match.groups()
        try:
            adapter, parser = declared_adapter_class(noun), create_declared_parser(noun)
        except Exception:  # noqa: BLE001 - not a declared noun (claude, codex, ast...): no request note to render
            continue
        if any(spec.name in (word, word.replace('-', '_')) and canonical.spec_flag(spec, parser, adapter)
               for spec in adapter.PARAM_SPECS):
            expected.add((noun, word.replace('-', '_')))
    assert set(canonical._LEGACY_REQUEST) == expected
