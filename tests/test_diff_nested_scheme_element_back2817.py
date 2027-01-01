"""``reveal diff://env://:env:// PATH`` is read as the pair ``env://`` and ``env:///PATH`` (BACK-2817).

The positional element joins the resource after a ``/`` (``declared.legacy_element_resource``, the
``target:diff.element`` row), but the join stripped every trailing ``/`` first, so a right side spelled ``env://`` lost
its own slashes: ``env://:env://`` and ``PATH`` became ``env://:env:/PATH``, which the pair parser reads as the left
``env://:env`` and the right ``/PATH``. The answer was "Element ':env' not found", exit 2, source ``/PATH``; before the
element became a join (D4) the request declined, exit 0. A path that ends in ``://`` now keeps it: the element follows
it (``env://:env:///PATH``), and diff does not split a non-git URI side. That side names the variable ``/PATH``, which is not
there, so the request is invalid, exit 2, as ``reveal env:///PATH`` and the same side on the left are: diff judges both sides
before it declines a pair (BACK-3573; it declined on the left one alone).

Shared owner: ``cli/routing/declared.py`` (``legacy_element_resource``). Effect on other nouns: only a noun with a
``target:NOUN.element`` row joins (diff, help, reveal), and help's and reveal's paths never end in ``://``.

The API's element form answered through its own ``get_element`` route, which raised NotApplicableError; since BACK-2813
it takes the CLI's join.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import RequestValidationError

pytestmark = [pytest.mark.component]

JOINED = 'diff://env://:env:///PATH'  # the spelling the row names: what the join builds, typed whole


def _warnings(doc):
    return (doc.get('meta') or {}).get('warnings') or []


def _noted(doc):
    return [w.get('field') for w in _warnings(doc) if w.get('code') == 'retired_spelling']


def _declined(doc):
    assert doc['type'] == 'diff_comparison', doc
    assert doc['applicable'] is False and 'functions, classes and imports' in doc['reason'], doc
    assert 'not_applicable' in [w.get('code') for w in _warnings(doc)], doc


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, (json.loads(run.stdout) if run.stdout.strip() else None), run.stderr


# --- the shared join (cli/routing/declared.py) ----------------------------------------------------------------------


# --- the transports ------------------------------------------------------------------------------------------------


def test_cli_env_pair_without_an_element_declines():
    """Sibling: the pair alone, and the element in the right side's own path, already declined."""
    for argv in (('diff', 'env://', 'env://'), ('diff://env://:env://PATH',)):
        code, doc, stderr = _json(*argv)
        assert code == 0, (argv, stderr)
        _declined(doc)


MISSING = "Element '/PATH' not found"  # the right side's own variable, not ``:env`` of a pair split wrongly


def test_cli_the_joined_spelling_names_a_variable_that_is_not_there():
    for argv in ((JOINED,), ('diff', 'env:///PATH', 'env://'), ('env:///PATH',)):
        code, doc, _ = _json(*argv)
        assert (code, doc['error'], doc.get('applicable')) == (2, MISSING, None), argv
        assert _noted(doc) == [], doc


@pytest.mark.mcp
def test_mcp_the_joined_spelling_says_the_same():
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_run
    assert MISSING in reveal_run([JOINED, '--format', 'json'])


def test_api_the_joined_spelling_says_the_same():
    with pytest.raises(RequestValidationError, match=MISSING):
        api.query(JOINED)
