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


def test_every_built_in_schema_still_runs():
    checks = [rule['check'] for name in list_schemas() for rule in load_schema(name).get('validation_rules', [])]
    assert len(checks) > 10 and [check for check in checks if expression_problem(check)] == []


def test_the_command_refuses_the_schema_before_it_reads_a_file(tmp_path, capsys):
    (tmp_path / 's.yaml').write_text(
        'name: s\nvalidation_rules:\n  - {field: title, check: "value.__class__", message: m}\n', encoding='utf-8')
    (tmp_path / 'a.md').write_text('---\ntitle: a\n---\n', encoding='utf-8')
    with pytest.raises(SystemExit) as done:
        main(['reveal', str(tmp_path / 'a.md'), '--validate-schema', str(tmp_path / 's.yaml')])
    assert done.value.code == 2 and '__class__, which a check cannot' in capsys.readouterr().err
