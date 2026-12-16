"""BACK-2722: calls and imports ``?format=dot`` (Graphviz) has the flag form ``--format dot``.

The format query parameter retires into the global ``--format`` (COMMAND_MODEL one-vocabulary table, "Output format").
Before this task the subcommand's ``--format`` offered only the global text/json/typed/grep, so a URI request giving
``format=dot`` had no canonical command and said no request note (D20 gap). A noun that declares ``dot`` among its
output formats now offers it on its own ``--format``, and the typed value is that noun's format control, as the URI
spells it: the same graph where the view draws one, and the same exit 2 and message where it does not. Nouns that do
not declare ``dot``, and the path route, still reject it.
"""
import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def calls_project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'app.py').write_text('def sink():\n    return 1\n\n\ndef middle():\n    return sink()\n\n\n'
                                 'def top():\n    return middle()\n\n\ndef orphan():\n    return 0\n', encoding='utf-8')
    (root / 'b.py').write_text('from app import top\n\n\ndef entry():\n    return top()\n', encoding='utf-8')
    monkeypatch.chdir(root)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    return root


@pytest.fixture
def imports_project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    for rel, text in {'pkg/__init__.py': '', 'pkg/a.py': 'import json\n', 'pkg/b.py': 'from pkg import a\n',
                      'main.py': 'from pkg import a\nfrom pkg import b\n'}.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    monkeypatch.chdir(root)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    return root


# Calls: the views that draw a graph (callers, a callees walk, modules) and the ones that do not.
CALLS_GRAPHS = [
    ('callers=sink', ('--callers', 'sink'), '"middle" -> "sink"'),
    ('callees=top&depth=2', ('--callees', 'top', '--depth', '2'), '"top" -> "middle"'),
]
CALLS_REFUSALS = [
    ('callees=top', ('--callees', 'top'), 'callees at depth 1 has none'),
    ('rank=callers', ('--sort=-callers',), "control 'format' is not read by this answer"),
]


@pytest.mark.parametrize('controls, flags, edge', CALLS_GRAPHS, ids=[c for c, _, _ in CALLS_GRAPHS])
def test_calls_format_dot_flag_draws_the_graph(calls_project, controls, flags, edge):
    result = run('calls', str(calls_project), *flags, '--format', 'dot')
    assert result.returncode == 0 and result.stdout.startswith('digraph'), result.stderr
    assert edge in result.stdout, result.stdout


@pytest.mark.parametrize('controls, flags, reason', CALLS_REFUSALS, ids=[c for c, _, _ in CALLS_REFUSALS])
def test_calls_format_dot_flag_refuses_a_view_with_no_graph(calls_project, controls, flags, reason):
    result = run('calls', str(calls_project), *flags, '--format', 'dot')
    assert result.returncode == 2 and reason in result.stderr, result.stderr


def test_calls_help_lists_dot():
    result = run('calls', '--help')
    assert '--format {text,json,dot}' in result.stdout


def test_imports_format_dot_flag_draws_the_graph(imports_project):
    result = run('imports', str(imports_project), '--importers', '--format', 'dot')
    assert result.returncode == 0 and result.stdout.startswith('digraph modules'), result.stderr
    assert '"main.py" -> "pkg/a.py"' in result.stdout, result.stdout


IMPORTS_REFUSAL = "control 'format' is not read by this answer (fan_in_ranking"


def test_imports_format_dot_flag_refuses_a_view_with_no_graph(imports_project):
    result = run('imports', str(imports_project), '--sort=-fan-in', '--format', 'dot')
    assert result.returncode == 2 and IMPORTS_REFUSAL in result.stderr, result.stderr


@pytest.mark.parametrize('argv', [
    ('ast', '.', '--format', 'dot'),          # a declared noun that renders no dot
    ('metrics', '.', '--format', 'dot'),
    ('app.py', '--format', 'dot'),            # the path route: the global --format is unchanged
], ids=lambda a: ' '.join(a))
def test_format_dot_stays_refused_where_no_noun_declares_it(calls_project, argv):
    result = run(*argv)
    assert result.returncode == 2 and 'dot' in result.stderr, result.stderr
    assert result.stdout == ''


# Shared owner (reveal/cli/routing/declared.py, formats.py): the declared parser's --format offers a format the noun
# declares beyond the presentation layer's own, and only that noun's parser does.

def _format_choices(parser):
    return next(action.choices for action in parser._actions if '--format' in action.option_strings)


def test_a_declared_format_beyond_the_presentation_layers_is_offered_by_that_nouns_parser_only(monkeypatch):
    from reveal.adapters.ast import AstAdapter
    from reveal.cli.routing.declared import create_declared_parser
    from reveal.cli.routing.formats import noun_formats
    global_choices = list(_format_choices(create_declared_parser('ast')))
    assert noun_formats(AstAdapter) == ()
    help_data = AstAdapter.get_help()
    monkeypatch.setattr(AstAdapter, 'get_help', staticmethod(
        lambda: {**help_data, 'output_formats': ['text', 'json', 'grep', 'svg']}))
    assert noun_formats(AstAdapter) == ('svg',)  # grep is the presentation layer's own
    assert list(_format_choices(create_declared_parser('ast'))) == [*global_choices, 'svg']
    assert list(_format_choices(create_declared_parser('metrics'))) == global_choices
