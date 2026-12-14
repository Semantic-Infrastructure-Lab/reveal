"""Rough edges a new user meets first (BACK-2889 to BACK-2893)."""

import ast
import re
from pathlib import Path

from reveal.api import query
from reveal.cli.scaffold.rule import scaffold_rule
from reveal.display.structure import _print_structureless_body
from reveal.registry import get_analyzer

REPO = Path(__file__).resolve().parents[1]


def test_scaffolded_rule_is_valid_python(tmp_path):
    result = scaffold_rule('C998', 'deep nesting', output_dir=tmp_path)
    for key in ('rule_file', 'test_file'):
        ast.parse(Path(result[key]).read_text(encoding='utf-8'))


def test_readme_links_work_off_github():
    """README.md is the PyPI project page, where a relative target leads nowhere."""
    text = (REPO / 'README.md').read_text(encoding='utf-8')
    targets = re.findall(r'\]\(([^)]+)\)', text)
    assert targets
    assert [t for t in targets if not t.startswith(('https://', '#'))] == []
    prefix = 'https://github.com/Semantic-Infrastructure-Lab/reveal/blob/master/'
    local = [t[len(prefix):].split('#')[0] for t in targets if t.startswith(prefix)]
    assert local
    assert [p for p in local if not (REPO / p).is_file()] == []


def _column_warnings(directory, columns):
    result = query('markdown', directory.as_posix(), columns=','.join(columns))
    return [w for w in result.get('meta', {}).get('warnings', []) if w['type'] == 'unknown_column']


def test_markdown_unknown_column_warns(tmp_path):
    (tmp_path / 'a.md').write_text('---\nowner: me\n---\n# A\n', encoding='utf-8')
    (tmp_path / 'b.md').write_text('# B\n', encoding='utf-8')
    warnings = _column_warnings(tmp_path, ['owner', 'bogus'])
    assert [w['fields'] for w in warnings] == [['bogus']]
    assert "'bogus'" in warnings[0]['message']


def test_markdown_known_columns_do_not_warn(tmp_path):
    (tmp_path / 'a.md').write_text('---\nowner: me\n---\n# A\n', encoding='utf-8')
    assert _column_warnings(tmp_path, ['owner', 'modified']) == []


def test_ts_and_tsx_are_listed_under_different_names(tmp_path):
    (tmp_path / 'a.ts').write_text('export function f(): number { return 1 }\n', encoding='utf-8')
    (tmp_path / 'b.tsx').write_text('export const C = () => <div/>\n', encoding='utf-8')
    names = [row['language'] for row in query('overview', tmp_path.as_posix())['scope']['languages']]
    assert sorted(names) == ['TSX', 'TypeScript']


def test_structureless_code_file_is_not_called_an_unsupported_type(tmp_path, capsys):
    path = tmp_path / 'constants.py'
    path.write_text('X = 1\n' * 60, encoding='utf-8')
    analyzer = get_analyzer(str(path))
    assert analyzer is not None
    _print_structureless_body(analyzer(str(path)), path)
    out = capsys.readouterr().out
    assert 'No structure available' in out
    assert 'file type' not in out
