"""BACK-1447: the Haskell and Objective-C outlines name their functions.

Haskell listed each type signature as a function called ``Int`` and none of the functions; Objective-C listed
``bar(int)bar`` and ``baz(void)baz:(int)x``.
"""

import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

HASKELL = '''module M where

add :: Int -> Int -> Int
add a b = a + b

neg :: Int -> Int
neg x = 0 - x

class Area a where
  area :: a -> Double

instance Area Shape where
  area (Circle r) = r
'''
OBJC = '''#import <Foundation/Foundation.h>
@interface Foo : NSObject
- (int)bar;
@end

@implementation Foo
- (int)bar { return 1; }
+ (void)baz:(int)x with:(int)y { }
@end

int cfun(int a) { return a; }
'''


@pytest.mark.parametrize('file, source, expected', [
    ('a.hs', HASKELL, [(4, 'add'), (7, 'neg'), (13, 'area')]),
    ('a.m', OBJC, [(3, 'bar'), (7, 'bar'), (8, 'baz:with:'), (11, 'cfun')]),
])
def test_the_outline_names_the_functions(tmp_path, file, source, expected):
    path = tmp_path / file
    path.write_text(source, encoding='utf-8')
    out = _run_reveal_direct(str(path), '--format', 'json')
    functions = json.loads(out.stdout)['structure']['functions']
    assert [(f['line'], f['name'].rsplit('.', 1)[-1]) for f in functions] == expected


@pytest.mark.parametrize('file, source, name, body', [
    ('a.hs', HASKELL, 'add', 'add a b = a + b'), ('a.m', OBJC, 'baz:with:', '+ (void)baz:(int)x with:(int)y { }'),
])
def test_a_listed_name_reads_its_function(tmp_path, file, source, name, body):
    path = tmp_path / file
    path.write_text(source, encoding='utf-8')
    out = _run_reveal_direct(str(path), name)
    assert out.returncode == 0, out.stderr
    assert body in out.stdout


def test_an_objc_method_prints_its_selector_alone(tmp_path):
    path = tmp_path / 'a.m'
    path.write_text(OBJC, encoding='utf-8')
    text = _run_reveal_direct(str(path)).stdout
    assert ' baz:with: ' in text and 'baz(void)' not in text and 'cfun(int a)' in text


def test_a_haskell_pattern_is_no_parameter_list(tmp_path):
    path = tmp_path / 'a.hs'
    path.write_text(HASKELL, encoding='utf-8')
    assert 'Circle' not in _run_reveal_direct(str(path)).stdout
