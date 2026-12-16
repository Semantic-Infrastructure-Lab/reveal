"""Global --verbose on the declared nouns (BACK-2654 rule 4, COMMAND_MODEL "Detail", amended by note #17).

``--verbose`` is ``--detail full`` with its replaced-by note. Where a noun's ``verbose`` only lifts its caps
(Overview, Architecture, Hotspots, Testability, Deps) it is not detail: the noun declares ``verbose`` as a legacy word
of the control that lifts them, translated because the answers are identical (rule 16, proven below on a fixture whose
caps bind, in JSON and text, on the URI and the subcommand). One declared path carries the global flag: no noun binds
it through ``CLI_QUERY_FLAGS`` or a ``cli_flags`` opt-in.
"""
import json

import pytest

from conftest import _run_reveal_direct, without_retirement_notes
from undeclared_plugin import undeclared_plugin  # noqa: F401  (a fixture: the plugin that declares nothing)
from reveal.adapters.base import get_adapter_class
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import declared_adapter_class

NOUNS = ('architecture', 'ast', 'calls', 'claude', 'codex', 'contracts', 'deps', 'git', 'imports', 'json',
         'markdown', 'metrics', 'overview', 'pack', 'patches', 'surface', 'testability', 'trace')


def _adapter(noun):
    return declared_adapter_class(noun) if noun in COMMANDS else get_adapter_class(noun)


def test_one_declared_path_carries_the_global_verbose():
    for noun in NOUNS:
        adapter = _adapter(noun)
        assert 'verbose' not in (getattr(adapter, 'CLI_QUERY_FLAGS', None) or {}), noun
        for spec in adapter.PARAM_SPECS:
            assert 'verbose' not in dict(spec.cli_flags), (noun, spec.name)
    assert RETIREMENTS['flag:--verbose'].replacement.startswith('--detail full')


# (noun, the control declaring the legacy word verbose, what verbose=true translates to)
OWNERS = [('imports', 'detail', 'full'), ('git', 'detail', 'full'), ('pack', 'detail', 'full'),
          ('overview', 'all', True), ('architecture', 'all', True),
          ('testability', 'limit', 0), ('deps', 'top', 0)]  # limit is their cap (BACK-2673)


@pytest.mark.parametrize('noun,owner,value', OWNERS)
def test_verbose_is_declared_once_on_the_control_it_stands_for(noun, owner, value):
    specs = _adapter(noun).PARAM_SPECS
    owners = [spec for spec in specs if 'verbose' in spec.spellings]
    assert [spec.name for spec in owners] == [owner]
    assert owners[0].canonical_value('verbose', 'true') == value
    assert f'param:{noun}.verbose' in RETIREMENTS


# --- rule 16 parity: verbose answers as the uncapping control, on a fixture where the caps bind ----------------

N = 25


@pytest.fixture
def capped(tmp_path, monkeypatch):
    """25 chained modules, each with a complexity-13 function, and 25 mock targets patched three times each: more
    rows than every default cap (overview 5, deps 10, testability 20)."""
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'tests').mkdir()
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    for i in range(N):
        body = '\n'.join(f'    if x == {k}:\n        return {k}' for k in range(12))
        imported = f'from pkg import mod{i - 1}\n' if i else ''
        (root / 'pkg' / f'mod{i}.py').write_text(f'{imported}import os\n\n\ndef work{i}(x):\n{body}\n    return os.sep\n',
                                                 encoding='utf-8')
    tests = ['from unittest import mock\n']
    tests += [f"@mock.patch('pkg.mod{i}.work{i}')\ndef test_{i}_{j}(m):\n    assert m\n\n"
              for i in range(N) for j in range(3)]
    (root / 'tests' / 'test_all.py').write_text('\n'.join(tests), encoding='utf-8')
    return 'proj'


def _json(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    return result.returncode, without_retirement_notes(json.loads(result.stdout))


def _text(*argv):
    result = _run_reveal_direct(*argv)
    return result.returncode, result.stdout


def test_the_uncapping_controls_lift_the_caps_that_bind(capped):
    """What verbose stands for on the capping nouns, on their current flags: overview's --all (equal to --limit 0) and
    --limit 0 on testability's answer (``patches --view pressure``) lift a default cap that binds on this fixture (25
    patch targets, 20 shown)."""
    default, lifted = _text('overview', capped), _text('overview', capped, '--all')
    assert default[0] == lifted[0] == 0 and default != lifted
    assert lifted == _text('overview', capped, '--limit', '0')
    assert _json('overview', capped, '--all') == _json('overview', capped, '--limit', '0')
    rc, report = _json('patches', capped, '--view', 'pressure')
    assert rc == 0 and report['type'] == 'patches_pressure' and len(report['patch_hotspots']) == 20
    rc, report = _json('patches', capped, '--view', 'pressure', '--limit', '0')
    assert rc == 0 and len(report['patch_hotspots']) == N


# --- Caps row: 0 is uncapped on every noun (manager ruling at the L1b hand-over, epic-sorcerer-1116) -------------

@pytest.fixture
def surfaced(tmp_path, monkeypatch):
    """Three environment-variable reads in three directories: more entries and directories than a one-row cap."""
    monkeypatch.chdir(tmp_path)
    for i in range(3):
        (tmp_path / 'sproj' / f'd{i}').mkdir(parents=True)
        (tmp_path / 'sproj' / f'd{i}' / f'm{i}.py').write_text(f'import os\n\n\ndef f{i}():\n    return os.getenv("VAR_{i}")\n',
                                                    encoding='utf-8')
    return 'sproj'


@pytest.mark.parametrize('view', [(), ('--view', 'dir')])
def test_surface_limit_zero_is_uncapped(surfaced, view):
    """surface's ``--limit 0`` is the uncapped answer, its default; ``--limit 1`` binds here and says so."""
    default = ['surface', surfaced, *view]
    zero = [*default, '--limit', '0']
    capped = _text(*default, '--limit', '1')
    assert capped != _text(*default) and 'showing 1 of 3' in capped[1], 'positive control: a cap must bind here'
    assert _json(*zero) == _json(*default)
    assert _text(*zero) == _text(*default)

# --- Pack: detail=full is its per-file breakdown, keeping the JSON verbose key ------------------------------------

def test_pack_detail_full_is_its_breakdown(capped):
    rc, full = _json('pack', capped, '--detail', 'full')
    assert rc == 0 and full.get('verbose') is True and full['files']
    rc, normal = _json('pack', capped, '--detail', 'normal')
    assert rc == 0 and 'verbose' not in normal and _json('pack', capped) == (rc, normal)


# --- a detail noun: --verbose is detail=full with the note; one without full exits 2 --------------------------------

@pytest.fixture
def claude_home(tmp_path, monkeypatch):
    from claude_session_fixture import build_claude_home
    adapter = declared_adapter_class('claude')
    home = build_claude_home(tmp_path / 'home')
    monkeypatch.setattr(adapter, 'CLAUDE_HOME', home)
    monkeypatch.setattr(adapter, 'CONVERSATION_BASE', home / 'projects')


@pytest.mark.parametrize('flags', [('--detail', 'full')])
def test_claude_full_detail_on_a_view_without_full_exits_2(claude_home, flags):
    result = _run_reveal_direct('claude://session/my-session', *flags)
    assert result.returncode == 2 and 'detail' in result.stderr


def test_two_different_details_conflict(claude_home):
    result = _run_reveal_direct('claude://session/my-session/messages', '--detail', 'summary', '--detail', 'full')
    assert result.returncode == 2 and '--detail summary and --detail full' in result.stderr


def test_a_noun_without_detail_names_it(capped):
    result = _run_reveal_direct('surface', capped, '--detail', 'full')
    assert result.returncode == 2 and "unsupported control '--detail'" in result.stderr
    assert 'supported controls' in result.stderr


def test_an_undeclared_scheme_keeps_its_own_verbose(monkeypatch, undeclared_plugin):
    """Negative control: a scheme with no declarations is not a noun; --verbose stays its own business. env:// is
    declared since BACK-2626 and refuses it naming detail, as every noun without one does. The undeclared scheme is a
    plugin (tests/undeclared_plugin.py): reveal:// and diff:// are declared since BACK-2767 and BACK-2214."""
    result = _run_reveal_direct(f'{undeclared_plugin}://x', '--verbose')
    assert result.returncode == 0 and 'detail' not in result.stderr
    refused = _run_reveal_direct('reveal://', '--verbose')
    assert refused.returncode == 2 and "'detail'" in refused.stderr
    monkeypatch.setenv('REVEAL_VERBOSE_PROBE', 'x')
    declared = _run_reveal_direct('env://REVEAL_VERBOSE_PROBE', '--verbose')
    assert declared.returncode == 2 and "'detail'" in declared.stderr
