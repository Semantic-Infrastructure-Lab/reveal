"""surface reads a PHP double-quoted literal as the literal it is (BACK-2861).

``getenv("REAL")`` alone in a file answered "No external surfaces detected": the PHP walker accepted only the
single-quoted ``string`` node, for env reads, ``fopen`` write modes and Symfony ``#[Route]`` arguments alike.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''<?php
$a = getenv("DQ_GET");
$b = $_ENV["DQ_ENV"];
$c = getenv("PRE_$x");
$d = $_ENV["PRE_{$x}"];
$e = getenv($name);
$f = fopen("/tmp/dq.log", "w");
$g = fopen("php://output", "w");
$h = fopen("$dir/x", "r");
class C {
  #[Route("/dq", methods: ["POST"])]
  public function a() {}
  #[Route("/item/{id}")]
  public function b() {}
}
'''


@pytest.fixture(scope='module')
def surfaces(tmp_path_factory):
    root = tmp_path_factory.mktemp('php')
    (root / 'a.php').write_text(SOURCE, encoding='utf-8')
    result = run('surface', str(root), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['surfaces']


def test_a_double_quoted_env_key_is_reported_and_an_interpolated_one_is_not(surfaces):
    assert [(row['name'], row['line']) for row in surfaces['env']] == [('DQ_GET', 2), ('DQ_ENV', 3)]


def test_a_double_quoted_fopen_write_is_a_write_and_a_stream_wrapper_is_not(surfaces):
    assert [(row['name'], row['line']) for row in surfaces['fs']] == [('fopen', 7)]


def test_a_double_quoted_route_attribute_keeps_its_path_and_methods(surfaces):
    assert [(row['path'], row['methods']) for row in surfaces['http']] == [('/dq', 'POST'), ('/item/{id}', 'ANY')]
