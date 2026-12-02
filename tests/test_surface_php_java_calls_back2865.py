"""PHP ``fopen`` with a non-literal path (BACK-2865); Java/Kotlin names written with their package (BACK-2866)."""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

PHP = '''<?php
fopen($path, 'w');
fopen("$dir/a.log", "a");
fopen(__DIR__ . '/x', 'r+');
fopen($path, 'r');
fopen($path, $mode);
fopen("php://temp/maxmemory:$n", 'w');
fopen('php://' . $stream, 'w');
'''

JAVA = '''class J {
  void f(String k) throws Exception {
    java.lang.System.getenv("FULL");
    System.getenv("SHORT");
    my.System.getenv("OTHER");
    java.nio.file.Files.write(p, b);
    new java.io.FileWriter("a");
    new java.lang.ProcessBuilder("ls");
    my.io.Files.write(p, b);
  }
}
'''

KOTLIN = '''fun f() {
  java.lang.System.getenv("FULL")
  my.System.getenv("OTHER")
  java.nio.file.Files.write(p, b)
}
'''


def _scan(tmp_path_factory, name, source):
    root = tmp_path_factory.mktemp('s')
    (root / name).write_text(source, encoding='utf-8')
    result = run('surface', str(root), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['surfaces']


def test_a_writing_mode_is_a_write_whatever_the_path_expression_is(tmp_path_factory):
    surfaces = _scan(tmp_path_factory, 'a.php', PHP)
    assert [row['line'] for row in surfaces['fs']] == [2, 3, 4]


def test_java_names_written_with_their_package_are_read(tmp_path_factory):
    surfaces = _scan(tmp_path_factory, 'J.java', JAVA)
    assert [row['name'] for row in surfaces['env']] == ['FULL', 'SHORT']
    assert [row['line'] for row in surfaces['fs']] == [6, 7]
    assert [row['line'] for row in surfaces['subprocess']] == [8]


def test_kotlin_names_written_with_their_package_are_read(tmp_path_factory):
    surfaces = _scan(tmp_path_factory, 'a.kt', KOTLIN)
    assert [row['name'] for row in surfaces['env']] == ['FULL']
    assert [row['line'] for row in surfaces['fs']] == [4]
