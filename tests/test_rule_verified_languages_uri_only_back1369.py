"""A URI-only rule verified no language, so help://rules does not claim thirteen (BACK-1369)."""
import json
import subprocess
import sys

import pytest

from reveal.rules.coverage import derive_verified_languages


class _UriOnly:
    file_patterns: list = []


class _Universal:
    file_patterns = ['*']


def test_no_file_patterns_verifies_no_language_but_a_universal_rule_still_claims_the_tier1_set():
    assert derive_verified_languages(_UriOnly) == []
    assert 'python' in derive_verified_languages(_Universal)


@pytest.mark.cli
def test_a_v_rule_in_help_carries_no_verified_languages():
    out = subprocess.run([sys.executable, '-m', 'reveal', 'help://rules/V014', '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert 'verified_languages' not in out.stdout or json.loads(out.stdout).get('verified_languages') in ([], None)
