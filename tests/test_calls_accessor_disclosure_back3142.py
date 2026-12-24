"""A callers answer says that calls inside property accessors are not indexed, also when it lists callers (BACK-3142)."""
import json
import subprocess
import sys

import pytest

SOURCES = {
    'csharp': ('c.cs', 'class C {\n  int helper() { return 1; }\n  int A { get { return helper(); } }\n'
                       '  void M() { helper(); }\n}\n'),
    'kotlin': ('c.kt', 'class C {\n  fun helper(): Int = 1\n  val a: Int get() { return helper() }\n'
                       '  fun m() { helper() }\n}\n'),
    'swift': ('c.swift', 'class C {\n  func helper() -> Int { return 1 }\n  var body: Int { return helper() }\n'
                         '  func m() { _ = helper() }\n}\n'),
    'php': ('c.php', '<?php\nclass C {\n  function helper() { return 1; }\n'
                     '  public int $a { get { return $this->helper(); } }\n'
                     '  function m() { $this->helper(); }\n}\n'),
}


def reveal(*args):
    return subprocess.run([sys.executable, '-m', 'reveal', *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8')


def write(tmp_path, language):
    name, source = SOURCES[language]
    (tmp_path / name).write_text(source, encoding='utf-8')
    return tmp_path


def warned(run):
    return [w for w in json.loads(run.stdout)['meta']['warnings'] if w.get('code') == 'W-CALLS-14']


@pytest.mark.parametrize('language', sorted(SOURCES))
def test_a_non_empty_callers_answer_says_accessors_are_not_indexed(tmp_path, language):
    root = write(tmp_path, language)
    document = reveal('calls', root, '--callers', 'helper', '--format', 'json')
    # Only the method is listed: when accessors are indexed, this pin and the warning go together.
    assert json.loads(document.stdout)['total_callers'] == 1
    assert [w['languages'] for w in warned(document)] == [[language]]
    assert 'property accessors are not indexed' in reveal('calls', root, '--callers', 'helper').stdout


def test_a_ranking_says_it_too(tmp_path):
    root = write(tmp_path, 'csharp')
    assert warned(reveal('calls', root, '--sort=-callers', '--format', 'json'))


def test_other_languages_and_callee_answers_say_nothing(tmp_path):
    (tmp_path / 'm.py').write_text('def helper():\n    pass\n\ndef m():\n    helper()\n', encoding='utf-8')
    assert not warned(reveal('calls', tmp_path, '--callers', 'helper', '--format', 'json'))
    root = tmp_path / 'cs'
    root.mkdir()
    write(root, 'csharp')
    assert not warned(reveal('calls', root, '--callees', 'M', '--format', 'json'))
