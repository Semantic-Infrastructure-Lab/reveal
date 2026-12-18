"""The first screen teaches no retired spelling (BACK-2196).

Retired spellings still run and print a "replaced by" note, so the executable-docs gate cannot see a
README that teaches them. This ratchet reads the one ``RETIREMENTS`` table and fails when a teaching
surface names a retired spelling outside a sentence that says it is retired:

- ``README.md`` and ``ROADMAP.md`` (the public face),
- the first section of ``AGENT_HELP.md`` (everything before "Common Tasks"),
- ``help://quick`` and every ``help://examples/<task>`` recipe.

The scanner is scripts/check_retired_names.py, run by ci-local.sh (also with --no-tests) and CI; this file
holds its controls. A new ``RETIREMENTS`` row is covered the day it lands: the patterns are derived from the key's kind
(``subcommand:``, ``scheme:``, ``param:``, ``value:``, ``flag:``, ``target:``), and a kind this file does
not know fails ``test_every_row_has_a_pattern``. Each row also has a positive control: a spelling built
from the row must be found, so a pattern that silently matches nothing cannot pass.

Spellings that are due to retire but have no row yet (``hotspots``) join the ratchet
when their rows land (BACK-2149).
"""
import pytest


def test_health_usage_summary_is_not_a_code_target():
    from scripts.check_retired_names import scan
    assert scan('  reveal health [URI...]      Ops health: SSL and DNS') == []
    assert any(key == 'target:health.code' for _, key, _ in
               scan('  reveal health src/      Inspect source'))

from scripts.check_retired_names import RETIREMENTS, SURFACES, _patterns, _sample, scan, surface_hits

# --- the scanner itself: patterns exist, find their spelling, and spare the live ones ----------

def test_every_row_has_a_pattern():
    assert [key for key in RETIREMENTS if not _patterns(key)] == []


@pytest.mark.parametrize('key', sorted(RETIREMENTS))
def test_each_row_is_found_when_a_doc_teaches_it(key):
    assert [hit[1] for hit in scan(_sample(key))].count(key) == 1, _sample(key)


@pytest.mark.parametrize('key', sorted(k for k in RETIREMENTS if k.startswith('subcommand:')))
def test_a_bare_backticked_subcommand_in_a_prose_list_is_found(key):
    name = key.partition(':')[2]
    assert [hit[1] for hit in scan(f'`check` 0 clean; `{name}` 0 pass, 1 findings; `health` 0 pass')] == [key]


@pytest.mark.parametrize('key', sorted(RETIREMENTS))
def test_each_row_is_spared_in_a_replaced_by_sentence(key):
    assert scan(f'{_sample(key)}  # was: the old spelling, retired') == []
    assert scan(f'`{_sample(key)}` is retired.\nUse something else.') == []


def test_the_generated_bare_shared_name_rows_are_scanned():
    """The generated family (BACK-2654 rule 8) is not in RETIREMENTS: a doc teaching ``markdown://docs?kind=guide``
    (now noted ``where=kind=guide``) was invisible to a scan of the table's keys."""
    from reveal.cli.invocation import generated_retirements
    rows = generated_retirements()
    assert 'param:markdown.kind' in rows and 'param:json.match' in rows
    assert 'param:ast.kind' not in rows and 'param:markdown.match' not in rows  # declared controls: no family row
    assert not set(rows) & set(RETIREMENTS)
    assert [hit[1] for hit in scan("reveal 'markdown://docs/?kind=guide'")] == ['param:markdown.kind']
    assert [hit[1] for hit in scan("reveal 'json://data.json?match=a'")] == ['param:json.match']
    assert scan("reveal 'markdown://docs/?where=kind=guide'") == []
    assert scan("reveal 'ast://src/?kind=function'") == []
    assert scan('`markdown://docs/?kind=guide` is deprecated: use where=kind=guide') == []


def test_a_noun_flag_row_is_found_on_the_subcommand_and_after_a_quoted_uri():
    """A flag:<noun>.<flag> row (LEGACY_CLI_MODIFIERS, BACK-2673) is the same spelling on both forms of the request."""
    assert [hit[1] for hit in scan('reveal claude session/NAME/message --range 10-20')] == ['flag:claude.--range']
    assert [hit[1] for hit in scan("reveal 'claude://session/NAME/message?detail=full' --range 10-20")] \
        == ['flag:claude.--range']
    assert [hit[1] for hit in scan('reveal git://. --check')] == ['flag:git.--check']


@pytest.mark.parametrize('line', ['reveal calls src --callees main --depth 2 --detail',
                                  'reveal calls src --callees main --detail  # with params',
                                  'reveal calls src --callees main --detail --format json',
                                  'reveal calls src --callees main --detail true',
                                  "reveal 'calls://src/?callees=main&detail'",
                                  "reveal 'calls://src/?callees=main&detail=true'"])
def test_a_true_value_row_finds_the_bare_key_and_the_bare_flag(line):
    """value:calls.detail=true (BACK-2774 ruling S1): a bare ``?detail`` binds true and the bare ``--detail`` carries it, so
    the valueless forms a doc would teach are the same retired spelling as ``detail=true``."""
    assert [hit[1] for hit in scan(line)] == ['value:calls.detail=true']


def test_a_list_item_is_judged_without_its_neighbours():
    text = '- `review` 0 pass, 1 findings\n- `deps` is retired, use imports'
    assert [hit[1] for hit in scan(text)] == ['subcommand:review']


@pytest.mark.parametrize('line', [
    'reveal ssl://example.com --check',
    'reveal @domains.txt --check',
    'nginx.conf --extract domains | reveal --stdin --batch --check',
    'reveal health ssl://api.example.com domain://example.com',
    'reveal health nginx.conf',
    'reveal check src/ --changed main..HEAD',
    "reveal 'calls://src/?callers=fn&depth=3'",
    'reveal calls src --callees main --depth 2 --detail full',
    "reveal 'calls://src/?callees=main&detail=full'",
    "reveal 'imports://src/?importers'",
    "reveal 'metrics://src/?view=hotspots'",  # hotspots=true is retired (BACK-2621)
    "reveal 'patches://tests/?view=pressure'",
    "reveal 'ast://src/?kind=function&complexity>10'",  # type is kind's legacy word since BACK-2654
    'reveal src/app.py --check-only',
    '| `reveal health [path]` | Ops health | `reveal health --help` |',
    # flag:<noun>.<flag> rows name a flag on that noun only: a path read keeps --head/--range, a file named like a
    # noun is a path, and the replacements are live (BACK-2673)
    'reveal src/app.py --head 10',
    'reveal ast.py --head 5',
    'reveal ssl://example.com --check --advanced',
    "reveal 'claude://session/NAME/message' --offset 9 --limit 11",
    'reveal ast src/ --limit 3',
    '### 4. Unified Health Checks (`reveal health`)',
    '# `reveal health --all` checks the `health.targets` list in .reveal.yaml',
    'reveal health ssl://api.example.com && deploy.sh || alert_oncall.sh',
    'reveal health ssl://api.example.com --format json | jq .overall_exit',
    'reveal health TARGET [TARGET ...]',
    '## reveal health — Ops Health Check',
    'Each entry is the result `reveal <uri> --check --format json` gives for that URI.',
])
def test_the_live_spellings_are_not_flagged(line):
    assert scan(line) == []


# --- the surfaces --------------------------------------------------------------------------

@pytest.mark.parametrize('surface', sorted(SURFACES))
def test_the_surface_teaches_no_retired_spelling(surface):
    hits = surface_hits(surface)
    assert hits == [], f'{surface} teaches a retired spelling (name it only in a "replaced by" sentence):\n' + \
        '\n'.join(f'  line {n}: {key}: {line}' for n, key, line in hits)


def test_the_script_exits_0_on_the_current_tree():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, 'scripts/check_retired_names.py'], cwd=root, capture_output=True,
                          text=True, encoding='utf-8', check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'ratchet OK' in done.stdout


# ---------------------------------------------------------------- BACK-2546: every shipped doc

def test_shipped_docs_cover_the_guides_and_skip_the_changelog():
    from scripts.check_retired_names import shipped_docs
    docs = shipped_docs()
    assert 'reveal/docs/adapters/CALLS_ADAPTER_GUIDE.md' in docs
    assert 'ARCHITECTURE.md' in docs
    assert not any('CHANGELOG' in d or d.startswith('tests/') for d in docs)


def test_a_doc_over_its_baseline_or_new_is_reported():
    from scripts.check_retired_names import docs_over_baseline
    counts = {'reveal/docs/guides/A.md': 2, 'reveal/docs/guides/NEW.md': 1, 'reveal/docs/guides/B.md': 1}
    baseline = {'reveal/docs/guides/A.md': 1, 'reveal/docs/guides/B.md': 3}
    assert docs_over_baseline(counts, baseline) == [
        ('reveal/docs/guides/A.md', 2, 1), ('reveal/docs/guides/NEW.md', 1, 0)]


def test_the_docs_baseline_matches_the_tree():
    """The committed baseline is exactly the current counts: a fixed doc lowers it in the same commit."""
    import json
    from scripts.check_retired_names import DOCS_BASELINE, doc_counts
    assert json.loads(DOCS_BASELINE.read_text(encoding='utf-8')) == doc_counts()


def test_a_nouns_own_guide_reads_its_bare_keys_as_that_noun():
    """BACK-2213: the claude guide taught `?raw`, `?summary` and `?search=` as bare keys, which no pattern matched
    (they need SCHEME://). A noun's own adapter guide is read with its bare keys as that noun's, as its schema page is;
    a guide of another kind, or a line saying the key is retired, is not."""
    from scripts.check_retired_names import _bare_keys_as, _guide_scheme
    guide = 'reveal/docs/adapters/CLAUDE_ADAPTER_GUIDE.md'
    assert _guide_scheme(guide) == 'claude'
    assert _guide_scheme('reveal/docs/guides/UX_GUIDE.md') is None
    taught = scan(_bare_keys_as('claude', 'Add `?raw` to see every raw record.'))
    assert [key for _, key, _ in taught] == ['param:claude.raw']
    assert scan('Add `?raw` to see every raw record.') == []  # without the noun, no pattern can claim the key
    assert scan(_bare_keys_as('claude', '### Legacy ?raw (removed)')) == []
    assert scan(_bare_keys_as('json', 'The old `?gron` selector exits 2 naming `--view flatten`.')) == []
