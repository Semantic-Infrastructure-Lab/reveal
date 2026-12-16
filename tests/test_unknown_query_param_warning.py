"""BACK-507: adapters warn (to stderr) on unrecognized query params.

Closed-param adapters read a fixed key set via ``.get()`` and silently ignore
the rest, so a typo'd or unsupported param used to return a valid-looking-but-wrong
result with no signal. These tests pin:

  1. every *declared* schema param on a wired adapter stays silent, which also
     guards against schema/code drift (a param the code reads but the schema
     stops declaring would start false-warning, and this test would catch it);
  2. a clearly-unknown param warns, or is rejected by the shared binder.
"""

import io
from contextlib import redirect_stderr

import pytest

# BACK-1149: the module is marked cli; it builds adapters from query strings in process
pytestmark = pytest.mark.cli


def _stderr_of(fn):
    buf = io.StringIO()
    with redirect_stderr(buf):
        try:
            fn()
        except Exception:
            pass  # construction/parse errors are irrelevant; we only inspect stderr
    return buf.getvalue()


def _warns(fn):
    return 'Unknown query param' in _stderr_of(fn)


# ── Schema/code drift guard across every wired adapter ────────────────────────

# (adapter class import path, constructor callable factory). The factory builds
# an instance from a query string so we can feed it each declared param.
def _wired_adapters():
    from reveal.adapters.ssl.adapter import SSLAdapter
    from reveal.adapters.imports import ImportsAdapter
    from reveal.adapters.depends import DependsAdapter
    from reveal.adapters.calls.adapter import CallsAdapter
    from reveal.adapters.patches.adapter import PatchesAdapter
    from reveal.adapters.stats.adapter import StatsAdapter
    from reveal.adapters.git.adapter import GitAdapter

    return {
        'ssl': (SSLAdapter, lambda q: SSLAdapter(f'ssl://example.com?{q}')),
        'imports': (ImportsAdapter, lambda q: ImportsAdapter('.', q)),
        'depends': (DependsAdapter, lambda q: DependsAdapter('.', q)),
        'calls': (CallsAdapter, lambda q: CallsAdapter('.', q)),
        'patches': (PatchesAdapter, lambda q: PatchesAdapter('.', q)),
        'stats': (StatsAdapter, lambda q: StatsAdapter('.', q)),
        'git': (GitAdapter, lambda q: GitAdapter('.', q)),
    }


@pytest.mark.parametrize('adapter_name', list(_wired_adapters().keys()))
def test_declared_params_never_warn(adapter_name):
    """Every param in an adapter's schema must construct without a warning.

    This is the schema/code drift guard: if a param the adapter actually reads
    were dropped from (or never added to) the schema, feeding it here would
    trip the unknown-param warning and fail this test.
    """
    cls, factory = _wired_adapters()[adapter_name]
    schema = cls.get_schema() or {}
    params = (schema.get('query_params') or {})
    assert params, f'{adapter_name} should declare query_params'

    for pname in params:
        # Skip filter-syntax template keys (defensive; wired adapters are fixed-set).
        if any(c in pname for c in '<>~!=*.'):
            continue
        value = 'author==x' if pname == 'where' else 'x'
        stderr = _stderr_of(lambda: factory(f'{pname}={value}'))
        assert 'Unknown query param' not in stderr, (
            f'{adapter_name}: declared param {pname!r} produced an unknown-param '
            f'warning -> schema/code drift. stderr:\n{stderr}'
        )


# BACK-2654 rule 3: these declared nouns reject an unknown key at the shared binder (exit 2 naming the supported
# controls) instead of warning; the others here still warn until their own declarations land.
_REJECTED_BY_THE_BINDER = {'imports', 'calls', 'patches', 'stats', 'git'}


@pytest.mark.parametrize('adapter_name', list(_wired_adapters().keys()))
def test_typo_param_warns(adapter_name):
    """A clearly-unknown param triggers the warning on every wired adapter (or the rule-3 rejection)."""
    cls, factory = _wired_adapters()[adapter_name]
    if adapter_name in _REJECTED_BY_THE_BINDER:
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError,
                           match="unsupported control 'definitely_not_a_real_param_xyz'; supported controls: "):
            factory('definitely_not_a_real_param_xyz=1')
        return
    stderr = _stderr_of(lambda: factory('definitely_not_a_real_param_xyz=1'))
    assert 'Unknown query param' in stderr, (
        f'{adapter_name}: a bogus param did not warn. stderr:\n{stderr}'
    )
