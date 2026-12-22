"""BACK-3092: a NUL-marked sentinel key (``'\\x00name'``) is a label, not a secret."""
import pytest

from reveal.rules.security.S001 import S001


@pytest.mark.parametrize('line,found', [
    (r"_PACKAGE_MANIFEST_CACHE_KEY = '\x00package_manifest_map'", 0),
    (r"CACHE_KEY = 'class_name_index\x00'", 0),
    (r"SECRET_KEY = '\x00q8Zr!2vLx9#mT4'", 1),
    (r"SECRET_KEY = '\x8f\x12q8Zr2vLx9mT4'", 1),
])
def test_a_nul_marked_label_is_not_a_secret(line, found):
    assert len(S001().check('k.py', None, line + '\n')) == found
