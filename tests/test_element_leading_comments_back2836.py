"""BACK-2836 negative controls: what the leading-comment rule must NOT attach.

An element read starts at the comment block directly above the declaration
(COMMAND_MODEL rule 9; positive cases per language: tests/fixtures/core_tier/doc_reads and
test_core_tier_golden). For the first member of a body the walk continues above the body
(Python's block, Ruby's body_statement, Dart's method_signature), so these pin where it stops:
the class's own doc comment, a comment trailing code on its line, and a comment a blank line
above.
"""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

# (file, source, line_start == decl_line of `run`)
NOT_ATTACHED = {
    'python-class-doc-above-class-line': ('a.py', '# Box doc.\nclass Box:\n    def run(self):\n        return 1\n', 3),
    'python-trailing-comment-on-class-line': ('b.py', 'class Box:  # note\n    def run(self):\n        return 1\n', 2),
    'python-blank-line-between': ('c.py', 'class Box:\n    # Section.\n\n    def run(self):\n        return 1\n', 4),
    'python-nested-first-statement': ('e.py', 'def outer():\n    def run():\n        return 1\n    return run\n', 2),
    'python-trailing-comment-on-previous-statement': ('g.py', 'x = 1  # note\ndef run():\n    return 1\n', 2),
    'ruby-trailing-comment-on-class-line': ('d.rb', 'class Box # note\n  def run\n    1\n  end\nend\n', 2),
    'ruby-class-doc-above-class-line': ('f.rb', '# Box doc.\nclass Box\n  def run\n    1\n  end\nend\n', 3),
    'dart-class-doc-above-class-line': ('h.dart', '/// Box doc.\nclass Box {\n  int run() { return 1; }\n}\n', 3),
}


@pytest.mark.parametrize('case', NOT_ATTACHED)
def test_comment_that_is_not_the_members_doc_is_not_attached(tmp_path, monkeypatch, case):
    name, source, line = NOT_ATTACHED[case]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct(name, 'run', '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert (data['line_start'], data['decl_line']) == (line, line)
    assert '#' not in data['content'].split('\n')[0] and '//' not in data['content'].split('\n')[0]
