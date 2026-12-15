"""BACK-2852: the import-edge rules teach the flag form (D20), not the retiring query-string one.

Every imports answer carries a counting rule (edge_rule, BACK-2077) whose text pointed at the other
views as ``&lazy=include``, named a given view's source as ``(&lazy=exclude)`` and described the edges of
unknown scope as 'retained by &lazy=include and &lazy=exclude'. Commands that compose imports answers
(overview, pack, depends://) said '... takes no &lazy; imports:// answers ...'. The same release that
notes ``imports://...?lazy=`` as deprecated taught it in its own answers, and the retired-names ratchet
reads docs, not runtime strings. These assert the rendered rules, on every answer that prints one.
"""
import json
import re

import pytest

from conftest import _run_reveal_direct
from reveal.utils.path_utils import to_posix

pytestmark = pytest.mark.component

# A query-string spelling of an imports control: '&lazy=', '?lazy=', '&scope=', '&tests=', '&lazy ' ...
_QUERY_FORM = re.compile(r'[?&](lazy|scope|tests|root)\b')


def _tree(root, files):
    root.mkdir()
    (root / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    for name, source in files.items():
        (root / name).write_text(source, encoding='utf-8')
    return root.resolve()


@pytest.fixture
def python_project(tmp_path):
    return _tree(tmp_path / 'project', {
        'core.py': 'VALUE = 1\n',
        'app.py': 'import core\n\ndef run():\n    import helper\n    return core.VALUE\n',
        'helper.py': 'import core\n',
    })


@pytest.fixture
def ruby_project(tmp_path):
    return _tree(tmp_path / 'project', {
        'target.rb': '# unknown and local support\n',
        'source.rb': "items.each { require_relative 'target' }\n",
    })


def _answer(*args):
    out = _run_reveal_direct(*args, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _assert_flag_form(text):
    assert not _QUERY_FORM.search(text), f'query-string spelling in rule text: {text!r}'


def test_explicit_lazy_names_its_source_as_the_flag(python_project):
    rule = _answer('imports', to_posix(python_project), '--sort', '-fan-in', '--lazy', 'exclude')['edge_rule']
    assert rule['lazy'] == 'exclude' and rule['lazy_default'] is False
    assert rule['lazy_source'] == '--lazy exclude'
    assert '(--lazy exclude)' in rule['text']
    assert 'other views: --lazy include, --lazy only' in rule['text']
    _assert_flag_form(rule['text'])


def test_default_lazy_points_at_the_other_views_as_flags(python_project):
    rule = _answer('imports', to_posix(python_project), '--sort', '-fan-in')['edge_rule']
    assert rule['lazy_default'] is True and rule['lazy_source'] == 'default'
    assert 'other views: --lazy exclude, --lazy only' in rule['text']
    _assert_flag_form(rule['text'])


def test_unknown_scope_edges_are_described_by_flag(ruby_project):
    rule = _answer('imports', to_posix(ruby_project), '--importers', '--scope', 'path')['edge_rule']
    assert rule['unclassified_edges'] == 1
    assert 'retained by --lazy include and --lazy exclude, and omitted by --lazy only' in rule['text']
    _assert_flag_form(rule['text'])


def test_unknown_scope_sentence_reaches_text_output_as_flags(ruby_project):
    out = _run_reveal_direct('imports', to_posix(ruby_project), '--importers', '--scope', 'path')
    assert out.returncode == 0, out.stderr
    assert 'retained by --lazy include and --lazy exclude, and omitted by --lazy only' in out.stdout
    assert '&lazy' not in out.stdout


def test_overview_points_at_the_imports_subcommand_and_its_flag(python_project):
    rules = _answer('overview', to_posix(python_project))['map']['rules']
    texts = [rules['edge_rule']['text'], *(section['text'] for section in rules['edge_rule_sections'].values())]
    for text in texts:
        assert 'overview takes no --lazy; the same counts by view: reveal imports PATH --lazy include|exclude|only' \
            in text
        assert 'imports://' not in text
        _assert_flag_form(text)


def test_importers_of_one_file_point_at_the_other_views_as_flags(python_project):
    """``depends://FILE``'s answer is ``imports DIR --importers FILE``: its rule names the other views by flag."""
    rule = _answer('imports', to_posix(python_project), '--importers', to_posix(python_project / 'core.py'))['edge_rule']
    assert rule['lazy_default'] is True and rule['lazy_source'] == 'default'
    assert 'other views: --lazy exclude, --lazy only' in rule['text']
    _assert_flag_form(rule['text'])


@pytest.mark.until_cut
def test_depends_rule_points_at_the_imports_subcommand(python_project):
    rule = _answer(f'depends://{to_posix(python_project / "core.py")}')['edge_rule']
    assert 'load-time edges only: reveal imports DIR --sort -fan-in --lazy exclude' in rule['text']
    _assert_flag_form(rule['text'])


@pytest.mark.parametrize('adapter', ['imports', pytest.param('depends', marks=pytest.mark.until_cut)])
def test_schema_notes_teach_lazy_and_scope_as_flags(adapter):
    from reveal.adapters.registry import get_adapter_class
    notes = ' '.join(get_adapter_class(adapter).get_schema()['notes'])
    assert not re.search(r'[?&](lazy|scope)\b', notes), notes
