"""BACK-1427: Swift's and Ruby's own libraries are stdlib, not unresolved packages."""
import pytest

from reveal.analyzers.imports.classify import classify_module


@pytest.mark.parametrize('family,module,expected', [
    ('swift', 'Foundation', ('stdlib', 'Foundation')),
    ('swift', 'Foundation.Thread', ('stdlib', 'Foundation')),
    ('swift', 'UIKit', ('stdlib', 'UIKit')),
    ('swift', 'Alamofire', ('external', 'Alamofire')),
    ('swift', 'Charts', ('external', 'Charts')),        # a popular package shares Apple's name
    ('ruby', 'json', ('stdlib', 'json')),
    ('ruby', 'net/http', ('stdlib', 'net')),
    ('ruby', 'rails', ('external', 'rails')),
    ('ruby', 'sinatra/base', ('external', 'sinatra/base')),
])
def test_language_libraries_are_stdlib(family, module, expected):
    assert classify_module(module, family, frozenset()) == expected
