"""BACK-1361: `--verbose` was silently dropped on the URI path for `imports://`.

`reveal 'imports://src?circular' --verbose` printed the same truncated output as
without the flag (and the renderer itself advised "Run with --verbose"), while the
spelling `&verbose` worked but made the validator warn that it was "ignored".
Adapters now declare the fragment (`CLI_QUERY_FLAGS['verbose']`), the CLI injects it
for `--verbose`, and the adapter's schema lists the param it has always honored.

BACK-2654 rule 4: on a declared noun the fragment comes from the noun's declarations, never CLI_QUERY_FLAGS: the
noun's legacy word ``verbose`` where it declares one (imports: detail=full), else ``detail=full``.
"""

from argparse import Namespace
from contextlib import redirect_stderr
from io import StringIO

import pytest

from conftest import _run_reveal_direct
from reveal.adapters import base as adapters_base
from reveal.cli.routing.flag_specs import inject_query_flags
from undeclared_plugin import undeclared_plugin  # noqa: F401  (a fixture: the plugin that declares nothing)

pytestmark = pytest.mark.component


def _args(**kw):
    return Namespace(**{'verbose': False, **kw})


def test_default_declares_no_verbose_query():
    assert 'verbose' not in adapters_base.ResourceAdapter.CLI_QUERY_FLAGS


def test_imports_declares_verbose():
    # imports declares the legacy word verbose on detail (detail=full); no CLI_QUERY_FLAGS binding.
    from reveal import adapters  # noqa: F401
    imports = adapters_base.get_adapter_class('imports')
    assert 'verbose' not in imports.CLI_QUERY_FLAGS
    detail = next(spec for spec in imports.PARAM_SPECS if spec.name == 'detail')
    assert detail.canonical_value('verbose', 'true') == 'full'


def test_without_verbose_flag_nothing_changes():
    assert inject_query_flags('src?circular', 'imports', _args()) == 'src?circular'


@pytest.mark.parametrize('scheme', ['undeclared', 'nosuchscheme'])  # a plugin: every core noun is declared (BACK-2214)
def test_adapters_without_declaration_untouched(scheme, undeclared_plugin):
    assert inject_query_flags('src', scheme, _args(verbose=True)) == 'src'


def test_a_declared_noun_without_detail_rejects_verbose():
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match="--verbose is --detail full: unsupported control 'detail'"):
        inject_query_flags('src', 'surface', _args(verbose=True))


def test_ampersand_verbose_does_not_warn_unknown(tmp_path):
    from reveal.adapters.imports import ImportsAdapter

    err = StringIO()
    with redirect_stderr(err):
        ImportsAdapter(str(tmp_path), 'circular&verbose')
    assert 'Unknown query param' not in err.getvalue()


def _cycle_fixture(root, size=5):
    (root / 'pyproject.toml').write_text('[project]\nname = "cyc"\nversion = "0"\n', encoding='utf-8')
    pkg = root / 'pkg'
    pkg.mkdir()
    (pkg / '__init__.py').write_text('', encoding='utf-8')
    for i in range(1, size + 1):
        (pkg / f'm{i}.py').write_text(f'from . import m{i % size + 1}\n', encoding='utf-8')
    return pkg


def test_detail_full_expands_the_cycle_report(tmp_path):
    pkg = _cycle_fixture(tmp_path)

    def report(*flags):
        run = _run_reveal_direct('imports', str(pkg), '--circular', *flags)
        assert run.returncode == 0, run.stderr
        return run.stdout

    terse = report()
    assert '[+2 more files]' in terse and 'cycle:' not in terse
    full = report('--detail', 'full')
    assert 'm5.py' in full and 'cycle:' in full and 'more files' not in full
