"""A schema's check runs only when it is made of listed parts, so it cannot reach files, the network or a command (BACK-3159)."""
import pytest

from reveal.main import main
from reveal.rules.frontmatter import safe_eval_validation
from reveal.rules.frontmatter.expressions import expression_problem
from reveal.schemas.frontmatter import list_schemas, load_schema


@pytest.mark.parametrize('check', [
    '().__class__', 'value.__class__.__name__ == "str"', 'len.__self__', 're.compile("a")', 're.sre_parse', '"{0}".format(value)',
    '__builtins__', '(lambda: 1)()', 'f"{value}"', '(x := 1)', '9 ** 9', '[*value]', 'len(value', 'value = 1', '', 'len(value) > ' + '1' * 200,
])
def test_an_expression_outside_the_lists_is_refused(check):
    assert expression_problem(check) and safe_eval_validation(check, {'value': 'text'}) is False


@pytest.mark.parametrize('check, value', [
    ('value.startswith("/") if isinstance(value, str) else True', '/a'), ('all(len(item) > 1 for item in value)', ['ab', 'cd']),
    ('1 <= value <= 5', 3), ('value % 5 == 0', 10), ('value[0] == "a" and value[-1:] == "c"', 'abc'),
    ('value.get("name") == "x"', {'name': 'x'}), ('re.match(r"^a", value, re.IGNORECASE)', 'Abc'), (' len(value) > 0', 'a'),
])
def test_what_the_guide_lists_runs(check, value):
    assert expression_problem(check) == '' and safe_eval_validation(check, {'value': value}) is True


@pytest.mark.parametrize('check, name', [
    ('sorted(value) == value', 'sorted'), ('min(value) > 1', 'min'), ('print(value)', 'print'), ('type(value) == str', 'type'),
    ('open(value)', 'open'), ('title == "a"', 'title'), ('[other for item in value]', 'other'), ('all(t for t in value) and t', 't'),
    ('[1 for item in item]', 'item'), ('any(a == b for a in value for b in c)', 'c'),
])
def test_a_name_a_check_does_not_have_is_refused(check, name):
    """It read as "the check did not hold": F005 blamed a document that was right."""
    assert name in expression_problem(check).replace('.', ' ').replace(',', ' ').split()


@pytest.mark.parametrize('check', ['[1 for re.match in [1]]', '[1 for value[0] in [1]]'])
def test_a_check_assigns_to_nothing_but_its_own_names(check):
    assert expression_problem(check)


@pytest.mark.parametrize('check, value', [
    ('all(a != b for a, b in value)', [(1, 2)]), ('len({k: v for k, v in value.items() if v}) == 1', {'a': 1, 'b': 0}),
    ('any(word == part for word in value for part in word.split("-"))', ['a']), ('list(value) == [1] and dict(a=1)["a"] == 1', (1,)),
    ('len([[y for y in x] for x in value]) == 1', [[1]]),
])
def test_a_name_a_comprehension_binds_is_known_inside_it(check, value):
    assert expression_problem(check) == '' and safe_eval_validation(check, {'value': value}) is True


def test_the_guide_lists_every_function_a_check_has():
    from pathlib import Path

    import reveal
    guide = (Path(reveal.__file__).parent / 'docs/guides/SCHEMA_VALIDATION_HELP.md').read_text(encoding='utf-8')
    listed = guide.split('**Available functions:**', 1)[1].split('**Examples:**', 1)[0]
    from reveal.rules.frontmatter.expressions import FUNCTIONS
    assert [name for name in FUNCTIONS if f'`{name}(' not in listed and f'`{name}.' not in listed] == []


def test_every_built_in_schema_still_runs():
    checks = [rule['check'] for name in list_schemas() for rule in load_schema(name).get('validation_rules', [])]
    assert len(checks) > 10 and [check for check in checks if expression_problem(check)] == []


@pytest.mark.parametrize('check, said', [('value.__class__', '__class__, which a check cannot'), ('sorted(value) == value', 'the name sorted')])
def test_the_command_refuses_the_schema_before_it_reads_a_file(tmp_path, capsys, check, said):
    (tmp_path / 's.yaml').write_text(
        f'name: s\nvalidation_rules:\n  - {{field: tags, check: "{check}", message: m}}\n', encoding='utf-8')
    (tmp_path / 'a.md').write_text('---\ntags: [a, b]\n---\n', encoding='utf-8')
    with pytest.raises(SystemExit) as done:
        main(['reveal', str(tmp_path / 'a.md'), '--validate-schema', str(tmp_path / 's.yaml')])
    printed = capsys.readouterr()
    assert done.value.code == 2 and said in printed.err and 'F005' not in printed.out
