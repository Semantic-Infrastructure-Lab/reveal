"""A refused URI request that is also an invalid request says why it is invalid (BACK-2999).

``calls://P?callers=main&sort=-callers`` answered "a calls:// request was removed; use reveal calls P --callers main
--sort=-callers", and that command exits 2 itself ("callers and sort select different answers"). The refusal names a
replacement only when the request is valid: an invalid one gets the validation error the replacement would, and the
reader fixes the request once, not twice.
"""
import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.expects_refusal  # the in-process guard: these requests are refused (or rejected) on purpose


@pytest.mark.parametrize('uri, because', [
    ('calls://.?callers=main&sort=-callers', 'select different answers'),
    ('claude://sessions?view=agents', 'select different answers'),
])
def test_an_invalid_request_is_told_why_not_given_a_replacement_that_fails(uri, because):
    result = _run_reveal_direct(uri)
    assert result.returncode == 2
    assert because in result.stderr, result.stderr
    assert 'was removed; use' not in result.stderr, result.stderr


def test_a_valid_request_still_names_its_runnable_replacement():
    result = _run_reveal_direct('calls://.?callers=main')
    assert result.returncode == 2
    assert 'a calls:// request was removed; use reveal calls . --callers main.' in result.stderr
