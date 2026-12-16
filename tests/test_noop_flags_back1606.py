"""BACK-1606: flags and params the help documents must do something, or not be documented.

Each test here failed on the code before the fix: the flag or param was advertised
and then ignored (with a note at best, silently at worst).
"""

from argparse import Namespace

import pytest

from conftest import _run_reveal_in
from reveal.adapters.architecture import ArchitectureRenderer
from reveal.adapters.deps import DepsAdapter, DepsRenderer
from reveal.adapters.overview import OverviewRenderer
from reveal.cli.routing.uri import _render_structure_top_kwargs


def _cli(*argv, cwd):
    return _run_reveal_in(cwd, *argv)


@pytest.fixture
def pkg(tmp_path):
    """Three modules with different import counts, so 'Top importers' has three rows."""
    root = tmp_path / 'pkg'
    root.mkdir()
    (root / 'a.py').write_text('import os\nimport sys\nimport json\n', encoding='utf-8')
    (root / 'b.py').write_text('import os\nimport sys\n', encoding='utf-8')
    (root / 'c.py').write_text('import os\n', encoding='utf-8')
    return tmp_path


# --- (2) deps://?top=N, and the same seam for overview:// and architecture:// -------------

@pytest.mark.parametrize('renderer', [DepsRenderer, OverviewRenderer, ArchitectureRenderer])
def test_query_top_reaches_the_renderer(tmp_path, renderer):
    adapter = DepsAdapter(str(tmp_path), 'top=3')
    assert _render_structure_top_kwargs(renderer, Namespace(), adapter) == {'top': 3}


def test_no_query_top_leaves_the_renderer_default(tmp_path):
    assert _render_structure_top_kwargs(DepsRenderer, Namespace(), DepsAdapter(str(tmp_path))) == {'top': 10}


def test_all_still_wins_over_query_top(tmp_path):
    kwargs = _render_structure_top_kwargs(DepsRenderer, Namespace(all=True, verbose=False),
                                          DepsAdapter(str(tmp_path), 'top=1'))
    assert kwargs['top'] >= 10**6


# --- (4) reveal PATH --check runs under the flag ledger ------------------------------------

def test_the_check_verb_alone_gets_no_note(pkg):
    run = _cli('check', 'pkg/a.py', cwd=pkg)
    assert 'no effect' not in run.stderr


def test_help_no_longer_teaches_outline_with_check(pkg):
    assert '--outline --check' not in _cli('--help', cwd=pkg).stdout


# --- (1) reveal check --only-failures / --advanced -----------------------------------------

def test_check_help_does_not_advertise_its_no_op_flags(pkg):
    out = _cli('check', '--help', cwd=pkg).stdout
    assert '--only-failures' not in out and '--advanced' not in out


def test_check_still_accepts_them_and_names_them(pkg):
    run = _cli('check', 'pkg/a.py', '--only-failures', '--advanced', cwd=pkg)
    assert run.returncode != 2, run.stderr
    assert "--only-failures, --advanced has no effect on 'reveal check'" in run.stderr


# --- (5) --rules / --languages / --adapters --format json, and the other special modes ----

def _json_of(*argv, cwd):
    import json
    run = _cli(*argv, cwd=cwd)
    assert run.returncode == 0, run.stderr
    assert 'no effect' not in run.stderr
    return json.loads(run.stdout)


def test_rules_topic_json_lists_every_rule_it_counts(tmp_path):
    payload = _json_of('help://rules', '--format', 'json', cwd=tmp_path)
    rows = [row for rules in payload['categories'].values() for row in rules]
    assert payload['rule_count'] == len(rows) > 0
    assert {'code', 'category', 'severity', 'enabled'} <= set(rows[0])
    assert not any(row['internal'] for row in rows)


def test_rules_topic_lists_the_internal_rules_on_request(tmp_path):
    payload = _json_of('help://rules', '--where', 'internal=true', '--format', 'json', cwd=tmp_path)
    rows = [row for rules in payload['categories'].values() for row in rules]
    assert payload['rule_count'] == len(rows) > 0 and all(row['internal'] for row in rows)


def test_languages_topic_json_is_the_languages_catalog(tmp_path):
    from reveal.cli.languages import build_languages_payload
    topic, catalog = _json_of('help://languages', '--format', 'json', cwd=tmp_path), build_languages_payload()
    assert (topic['explicit'], topic['fallback']) == (catalog['explicit'], catalog['fallback'])


def test_adapters_topic_json_names_the_adapters_the_schemas_topic_does(tmp_path):
    listed = _json_of('help://adapters', '--format', 'json', cwd=tmp_path)['adapters']
    schemas = _json_of('help://schemas/all', '--format', 'json', cwd=tmp_path)['adapters']
    names = lambda rows: sorted(rows if isinstance(rows, dict) else (row.get('name') or row['scheme'] for row in rows))
    assert names(listed) == names(schemas) and listed


def test_a_help_topic_refuses_a_flag_it_does_not_read(tmp_path):
    run = _cli('help://profiles', '--only-failures', cwd=tmp_path)
    assert run.returncode == 2
    assert "unsupported control '--only-failures'" in run.stderr


# --- (6) a subcommand's usage line lists the formats it renders ----------------------------

def _subcommands_with_format():
    from reveal.cli.invocation import COMMANDS
    return [name for name in sorted(COMMANDS)
            if any('--format' in a.option_strings for a in COMMANDS[name].load()[0]._actions)]


def test_the_format_inventory_is_not_vacuous():
    """An empty list would parametrize nothing and pass. This test is both directions of the usage
    claim: a listed format that is rejected (BACK-1611 item 6) and an accepted one left out."""
    assert len(_subcommands_with_format()) >= 10, _subcommands_with_format()


def _retiring(name):
    from reveal.cli.invocation import RETIREMENTS
    return f'subcommand:{name}' in RETIREMENTS


def _check_usage_formats(tmp_path, name):
    import re
    usage = _cli(name, '--help', cwd=tmp_path).stdout
    listed = re.search(r'--format \{([^}]*)\}', usage).group(1).split(',')
    from reveal.cli.routing.declared import declared_adapter_class
    adapter = declared_adapter_class(name)
    required = []
    for spec in adapter.PARAM_SPECS if adapter is not None else ():
        if spec.cli is not None and spec.cli.required:
            assert spec.examples, f'{name}/{spec.name}: required format probe needs an example'
            required.extend([spec.cli.flags[0], spec.examples[0].partition('=')[2]])
    target = tmp_path
    if name == 'health':  # code health is retiring (reveal check); an nginx config is a target health keeps
        target = tmp_path / 'site.conf'
        target.write_text('server {\n    listen 80;\n}\n', encoding='utf-8')
    for fmt in ('text', 'json', 'typed', 'grep'):
        err = _cli(name, str(target), *required, '--format', fmt, cwd=tmp_path).stderr
        rejected = 'is not supported by' in err or "invalid choice: '%s'" % fmt in err
        assert (fmt in listed) != rejected, (name, fmt, listed)


@pytest.mark.parametrize('name', [n for n in _subcommands_with_format() if not _retiring(n)])
def test_usage_lists_only_formats_the_subcommand_accepts(tmp_path, name):
    _check_usage_formats(tmp_path, name)


def test_check_typed_is_rejected_not_printed_as_text(pkg):
    run = _cli('check', 'pkg/a.py', '--format', 'typed', cwd=pkg)
    assert run.returncode == 2
    assert 'not supported by reveal check (supported: text, json, grep)' in run.stderr


# --- (7) --help-all does not call adapter options universal -------------------------------

def test_the_flag_catalog_does_not_claim_adapter_options_work_everywhere(tmp_path):
    out = _cli('help://flags', cwd=tmp_path).stdout
    assert 'work with any URI adapter' not in out
    assert 'each adapter reads the ones it supports' in out


def test_an_adapter_that_ignores_only_failures_names_it(tmp_path):
    # reveal:// is undeclared; env:// is declared since BACK-2626 and refuses the flag naming its controls
    assert 'Note: --only-failures has no effect on reveal://' in _cli(
        'reveal://', '--only-failures', cwd=tmp_path).stderr
