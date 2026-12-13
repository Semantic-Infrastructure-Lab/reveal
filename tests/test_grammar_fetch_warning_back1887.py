"""A file with no tree-sitter grammar gets no network-fetch warning (BACK-1887).

Asking the parser seam for language ``''`` used to warn "tree-sitter grammar for '' not yet
downloaded -- first parse will attempt to fetch it from the network", although the pack
refuses an empty language and fetches nothing. The control: a real grammar that is not in
the cache must still be announced (BACK-979).
"""

from unittest.mock import patch

import pytest

import reveal.core.treesitter_parse as seam

pytestmark = pytest.mark.component


@pytest.fixture(autouse=True)
def _fresh_seam_state():
    seam._warned_uncached.clear()
    seam._ready.clear()
    yield
    seam._warned_uncached.clear()
    seam._ready.clear()


def _fetch_warnings(caplog):
    return [r.getMessage() for r in caplog.records if 'not yet downloaded' in r.getMessage()]


class TestEmptyLanguage:
    def test_empty_language_is_unavailable_without_a_fetch_claim(self, caplog):
        with patch('tree_sitter_language_pack.downloaded_languages', return_value=[]):
            with caplog.at_level('WARNING', logger=seam.__name__):
                with pytest.raises(seam.GrammarUnavailable) as caught:
                    seam.get_parser('')
        assert caught.value.language == ''
        assert _fetch_warnings(caplog) == []

    def test_uncached_real_grammar_still_announces_the_fetch(self, caplog):
        with patch('tree_sitter_language_pack.downloaded_languages', return_value=[]):
            with caplog.at_level('WARNING', logger=seam.__name__):
                seam.get_parser('python')
        assert _fetch_warnings(caplog) == [
            "tree-sitter grammar for 'python' not yet downloaded — first parse will attempt "
            "to fetch it from the network (see INSTALL.md#network-requirements for offline setups)"]
