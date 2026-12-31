"""A blank value of an ``xlsx`` view option is refused, as a blank ``--importers=`` is (BACK-3540).

``reveal xlsx book.xlsx --powerquery "$Q"`` with Q unset listed the queries, exit 0, as the bare option does. The options
are read from the noun's declaration, so a view added later is tried too.
"""
import json

import pytest

from conftest import _run_reveal_in
from reveal import api
from reveal.adapters.xlsx import PARAM_SPECS
from reveal.errors import RequestValidationError

pytestmark = [pytest.mark.cli, pytest.mark.component]

openpyxl = pytest.importorskip('openpyxl')

# An option that may be given bare: the bare form asks for the view's default mode.
VIEWS = sorted(spec.name for spec in PARAM_SPECS if spec.cli is not None and spec.cli.nargs == '?' and spec.role == 'operation')
BLANKS = ['', ' ', '\t']


@pytest.fixture(scope='module')
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp('book')
    openpyxl.Workbook().save(root / 'book.xlsx')
    return root


def test_the_four_views_are_covered():
    assert {'powerquery', 'powerpivot', 'names', 'connections'} <= set(VIEWS)


@pytest.mark.parametrize('blank', BLANKS)
@pytest.mark.parametrize('target', [('xlsx', 'book.xlsx'), ('xlsx://book.xlsx',)], ids=['noun', 'uri'])
@pytest.mark.parametrize('view', VIEWS)
def test_a_blank_value_is_refused_naming_the_option(folder, view, target, blank):
    run = _run_reveal_in(folder, *target, f'--{view}={blank}', '--format', 'json')
    assert run.returncode == 2, run.stdout[:300]
    answer = json.loads(run.stdout)
    assert [error['code'] for error in answer['meta']['errors']] == ['invalid_request']
    assert answer['error'] == f'{view} needs a value: --{view} MODE'


@pytest.mark.parametrize('view', VIEWS)
def test_the_python_api_refuses_it_too(folder, view):
    with pytest.raises(RequestValidationError, match=f'{view} needs a value'):
        api.query('xlsx', str(folder / 'book.xlsx'), **{view: ''})


@pytest.mark.parametrize('view', VIEWS)
def test_control_the_bare_option_still_answers(folder, view):
    run = _run_reveal_in(folder, 'xlsx', 'book.xlsx', f'--{view}', '--format', 'json')
    assert run.returncode == 0, run.stdout[:300]
    assert json.loads(run.stdout)['type'] == f'xlsx_{view}'
