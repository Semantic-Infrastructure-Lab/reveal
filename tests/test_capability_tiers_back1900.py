"""BACK-1900: Single data-driven capability x language tier table (gated / measured / structure-only),
runtime meta.capability_tier disclosure, and generated scorecard parity."""
import json

from conftest import _run_reveal_direct
from reveal.analyzers.imports.resolution import IMPORT_RECALL_GATED
from reveal.adapters.calls.confidence import SNAPSHOT_LANGUAGES
from reveal.capabilities import (
    PLAN_TIERS,
    SCORECARD_CAPABILITIES,
    SCORECARD_LANGUAGES,
    TIER_GATED,
    TIER_MEASURED,
    TIER_STRUCTURE_ONLY,
    capability_tier,
    capability_tier_table,
    capability_tiers_summary,
    render_capability_scorecard_markdown,
)


def test_capability_tier_table_matches_live_registries():
    table = capability_tier_table()
    assert tuple(table.keys()) == SCORECARD_LANGUAGES
    for lang, caps in table.items():
        assert tuple(caps.keys()) == SCORECARD_CAPABILITIES
        for tier in caps.values():
            assert tier in PLAN_TIERS
    for lang in IMPORT_RECALL_GATED:
        assert capability_tier('imports', lang) == TIER_GATED
    assert capability_tier('calls', 'python') == TIER_GATED
    for lang in SNAPSHOT_LANGUAGES - {'python'}:
        assert capability_tier('calls', lang) == TIER_MEASURED
    assert capability_tier('calls', 'elixir') == TIER_STRUCTURE_ONLY
    assert capability_tier('surface', 'c') == TIER_STRUCTURE_ONLY
    assert capability_tier('surface', 'python') == TIER_MEASURED
    assert capability_tier('patches', 'python') == TIER_MEASURED
    assert capability_tier('patches', 'go') == TIER_STRUCTURE_ONLY


def test_capability_tiers_summary_reports_weakest_tier_in_scope():
    assert capability_tiers_summary('imports', ['python']) == {
        'capability': 'imports', 'tier': TIER_GATED, 'by_language': {'python': TIER_GATED},
    }
    assert capability_tiers_summary('imports', ['python', 'ruby']) == {
        'capability': 'imports', 'tier': TIER_MEASURED,
        'by_language': {'python': TIER_GATED, 'ruby': TIER_MEASURED},
    }
    assert capability_tiers_summary('calls', ['python', 'elixir']) == {
        'capability': 'calls', 'tier': TIER_STRUCTURE_ONLY,
        'by_language': {'elixir': TIER_STRUCTURE_ONLY, 'python': TIER_GATED},
    }
    assert capability_tiers_summary('calls', [])['tier'] == TIER_STRUCTURE_ONLY


def test_generated_scorecard_markdown_contains_every_language_and_capability():
    md = render_capability_scorecard_markdown()
    for cap in SCORECARD_CAPABILITIES:
        assert f'`{cap}`' in md
    for lang in SCORECARD_LANGUAGES:
        assert f'| `{lang}` |' in md


def test_core_nouns_emit_meta_capability_tier(tmp_path):
    (tmp_path / 'util.py').write_text('def helper():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'app.py').write_text(
        'import os\nfrom util import helper\n\nclass Base:\n    pass\n\ndef main():\n    os.environ.get("X")\n    return helper()\n',
        encoding='utf-8',
    )
    tests_dir = tmp_path / 'tests'
    tests_dir.mkdir()
    (tests_dir / 'test_app.py').write_text(
        'from unittest.mock import patch\n\ndef test_x():\n    with patch("util.helper"):\n        pass\n',
        encoding='utf-8',
    )

    checks = [
        (('calls', str(tmp_path), '--callers', 'helper', '--format', 'json'), 'calls', TIER_GATED),
        (('imports', str(tmp_path), '--format', 'json'), 'imports', TIER_GATED),
        (('surface', str(tmp_path), '--format', 'json'), 'surface', TIER_MEASURED),
        (('contracts', str(tmp_path), '--format', 'json'), 'contracts', TIER_MEASURED),
        (('patches', str(tmp_path), '--format', 'json'), 'patches', TIER_MEASURED),
    ]
    for argv, expected_cap, expected_tier in checks:
        res = _run_reveal_direct(*argv)
        assert res.returncode == 0, f'{argv}: {res.stderr}'
        data = json.loads(res.stdout)
        ct = data['meta'].get('capability_tier')
        assert ct is not None, f'{argv} missing meta.capability_tier'
        assert ct['capability'] == expected_cap
        assert ct['tier'] == expected_tier
        assert ct['by_language'].get('python') == expected_tier
