"""surface reads a C# BCL call or constructor written with its namespace (BACK-2864).

``System.Environment.GetEnvironmentVariable("X")`` answered "No external surfaces detected": the rules matched
the receiver as written, so only the form under ``using System;`` counted.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''class A {
  void F(string k) {
    var a = System.Environment.GetEnvironmentVariable("FULL");
    var b = global::System.Environment.GetEnvironmentVariable("GLOBAL");
    var c = Environment.GetEnvironmentVariable("SHORT");
    var d = My.Environment.GetEnvironmentVariable("OTHER");
    var e = System.Environment.GetEnvironmentVariable(k);
    System.IO.File.WriteAllText("/tmp/a", "x");
    var s = new System.IO.StreamWriter("a");
    System.Diagnostics.Process.Start("ls");
    var p = new global::System.Diagnostics.ProcessStartInfo("ls");
    var t = new System.Net.Sockets.TcpClient("a", 1);
    var w = new System.Net.WebSockets.ClientWebSocket();
    My.IO.File.WriteAllText("/tmp/a", "x");
    var m = new My.StreamWriter("a");
  }
}
'''


@pytest.fixture(scope='module')
def surfaces(tmp_path_factory):
    root = tmp_path_factory.mktemp('cs')
    (root / 'a.cs').write_text(SOURCE, encoding='utf-8')
    result = run('surface', str(root), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['surfaces']


def _lines(surfaces, category):
    return sorted(row['line'] for row in surfaces.get(category, []))


def test_the_namespaced_env_read_counts_and_a_user_type_of_the_same_name_does_not(surfaces):
    assert [(row['name'], row['line']) for row in surfaces['env']] == [('FULL', 3), ('GLOBAL', 4), ('SHORT', 5)]


@pytest.mark.parametrize('category,lines', [('fs', [8, 9]), ('subprocess', [10, 11]), ('network', [12, 13])])
def test_the_other_csharp_rules_read_the_namespaced_spelling_too(surfaces, category, lines):
    assert _lines(surfaces, category) == lines
