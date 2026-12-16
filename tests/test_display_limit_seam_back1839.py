"""One display-limit seam for overview, deps, architecture and surface (BACK-1839).

``--limit`` caps overview and surface; ``--top`` / ``?top=``, its retiring spelling, is validated at one point: the CLI argparse type and the URI
router both call ``nonnegative_display_limit``, and the URI router keys on the
renderer's ``ACCEPTS_TOP`` declaration rather than a scheme-name list.
"""

import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli


def _run(*args):
    return subprocess.run([sys.executable, '-m', 'reveal', *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8', timeout=120)


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('toplimit')
    (root / 'a.py').write_text(
        'import argparse\nimport b\n\n\ndef small():\n    return b.other()\n\n\n'
        'p = argparse.ArgumentParser()\np.add_argument("--foo")\np.add_argument("--bar")\n',
        encoding='utf-8')
    (root / 'b.py').write_text('def other():\n    return 2\n', encoding='utf-8')
    (root / 'c.js').write_text('function f() { return 1; }\n', encoding='utf-8')
    return root


def _bad_value_message(result, value, control='top'):
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
    err = result.stderr
    assert (f'{control} must be a non-negative integer' in err or
            f'{control} must be a whole number' in err), err
    assert f"'{value}'" in err, err
    assert 'invalid literal' not in err
    assert 'nonnegative_display_limit' not in err
    assert 'Traceback' not in err
    assert 'failed' not in err and 'and 1 more' not in result.stdout


@pytest.mark.parametrize('value', ['-1', 'abc', '1.5'])
@pytest.mark.parametrize('command', ['overview', 'surface'])
def test_cli_limit_rejects_bad_value_with_one_message(tree, command, value):
    _bad_value_message(_run(command, tree, '--limit', value), value, control='limit')


@pytest.mark.parametrize('value', ['2.0', '3', '0'])
@pytest.mark.parametrize('command', ['overview', 'surface'])
def test_cli_valid_limit_still_renders(tree, command, value):
    result = _run(command, tree, '--limit', value)
    assert result.returncode == 0, result.stderr
    assert 'invalid literal' not in result.stderr
