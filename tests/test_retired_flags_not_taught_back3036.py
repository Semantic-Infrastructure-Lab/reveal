"""An answer or help page never teaches a flag its own noun retired: the flag exits 2, so a reader who follows the
text is refused. help://schemas/claude described /message --range (and --head/--tail as 'the convention') after
--range was removed, and the cross-session search footer said '--head N sets the cap' after --head was (BACK-3036)."""
import collections
import json
import re
import subprocess
import sys

import pytest

from reveal.adapters.base import get_adapter_class
from reveal.cli.invocation import RETIREMENTS

# A line that names a retired flag to say it is retired is the replaced-by note, not teaching.
_RETIRED_CONTEXT = re.compile(r'remov|retir|\bwas\b|legacy|exits? 2|replaced|instead of', re.IGNORECASE)


def _retired_flags_by_noun():
    by_noun = collections.defaultdict(set)
    for key, row in RETIREMENTS.items():
        noun, _, flag = key[len('flag:'):].partition('.')
        # A noun's own retired flag (``flag:claude.--head``); a global one (``flag:--verbose``) has no noun page.
        if key.startswith('flag:') and row.stage == 'error' and flag and get_adapter_class(noun) is not None:
            by_noun[noun].add(flag)
    return dict(by_noun)


def _taught(text, flags):
    return [(flag, line.strip()) for line in text.splitlines() for flag in sorted(flags)
            if re.search(re.escape(flag) + r'(?![\w-])', line) and not _RETIRED_CONTEXT.search(line)]


def _reveal(*args):
    return subprocess.run([sys.executable, '-m', 'reveal', *args], capture_output=True, text=True, encoding='utf-8')


@pytest.mark.parametrize('noun, flags', sorted(_retired_flags_by_noun().items()))
def test_schema_page_teaches_no_flag_its_noun_retired(noun, flags):
    page = _reveal(f'help://schemas/{noun}')
    assert page.returncode == 0, page.stderr
    assert _taught(page.stdout, flags) == []


def test_the_guard_sees_a_retired_flag_taught():
    """Negative control: the old schema sentence is caught, its replaced-by form is not."""
    flags = _retired_flags_by_noun()['claude']
    assert _taught('messages sliced by turn number (/message --range)', flags)
    assert not _taught('the legacy --range START-END exits 2 naming them', flags)


def _session(directory, index):
    record = {'type': 'user', 'message': {'role': 'user', 'content': f'auth question {index}'},
              'timestamp': f'2026-12-10T00:00:{index:02d}Z'}
    name = f'{index:08x}-2222-3333-4444-555555555555'
    (directory / f'{name}.jsonl').write_text(json.dumps(record) + '\n', encoding='utf-8')


def test_cross_session_search_footer_names_the_live_cap_flag(tmp_path):
    store = tmp_path / 'store' / 'project'
    store.mkdir(parents=True)
    for index in range(1, 23):
        _session(store, index)
    result = _reveal('claude://sessions/', '--match', 'auth', '--base-path', str(tmp_path / 'store'))
    assert result.returncode == 0, result.stderr
    footer = next(line for line in result.stdout.splitlines() if line.startswith('Showing '))
    assert '--limit N sets the cap' in footer
    assert _taught(footer, _retired_flags_by_noun()['claude']) == []
    capped = _reveal('claude://sessions/', '--match', 'auth', '--limit', '3', '--base-path', str(tmp_path / 'store'))
    assert capped.returncode == 0, capped.stderr
