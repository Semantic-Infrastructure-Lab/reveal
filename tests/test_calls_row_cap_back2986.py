"""calls --callers and --callees rows can be capped, and the text view caps itself (BACK-2986).

'reveal calls . --callers get' printed every row (199 KB on reveal itself), refused --limit, and ignored
--max-items without a word: the router cut the list of levels, which holds one entry.
"""
import json
import subprocess
import sys

import pytest

CALLERS = 130
TEXT_CAP = 100


@pytest.fixture(scope='module')
def wide(tmp_path_factory):
    """hub() called by 130 functions, caller_0 called by 5 more, and hub2() defined in 130 files."""
    root = tmp_path_factory.mktemp('wide')
    body = ['def hub():\n    return 1\n']
    body += [f'def caller_{i}():\n    return hub()\n' for i in range(CALLERS)]
    body += [f'def outer_{i}():\n    return caller_0()\n' for i in range(5)]
    body += ['def fan():\n' + ''.join(f'    caller_{i}()\n' for i in range(CALLERS))]
    (root / 'app.py').write_text('\n\n'.join(body), encoding='utf-8')
    for i in range(CALLERS):
        (root / f'mod_{i}.py').write_text('def hub2():\n    return step()\n', encoding='utf-8')
    return root


def _run(root, *args):
    return subprocess.run([sys.executable, '-P', '-m', 'reveal', 'calls', '.', *args], cwd=root,
                          capture_output=True, text=True, encoding='utf-8', timeout=120)


def _json(root, *args):
    done = _run(root, *args, '--format', 'json')
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _rows(document, key='callers'):
    return [row for level in document['levels'] for row in level[key]]


def _cut(document, field):
    return [(w['shown'], w['total'], w['cause']) for w in document['meta']['warnings']
            if w['type'] == 'truncated' and w['field'] == field]


def test_json_lists_every_caller_unless_asked(wide):
    """The control: recall gates and scripts read every row from JSON."""
    document = _json(wide, '--callers', 'hub')
    assert len(_rows(document)) == document['total_callers'] == CALLERS
    assert _cut(document, 'callers') == []


@pytest.mark.parametrize('flag, cause', [('--limit', 'limit'), ('--max-items', 'max_items')])
def test_callers_are_capped_and_the_total_is_kept(wide, flag, cause):
    document = _json(wide, '--callers', 'hub', flag, '7')
    whole = _json(wide, '--callers', 'hub')
    assert _rows(document) == _rows(whole)[:7]
    assert document['total_callers'] == CALLERS
    assert _cut(document, 'callers') == [(7, CALLERS, cause)]


def test_limit_zero_is_uncapped(wide):
    assert len(_rows(_json(wide, '--callers', 'hub', '--limit', '0'))) == CALLERS


def test_limit_fills_the_nearest_level_first(wide):
    whole = _json(wide, '--callers', 'caller_0', '--depth', '2')
    assert len(whole['levels']) == 1 and len(_rows(whole)) == 6  # fan and the five outer_ functions
    deep = _json(wide, '--callers', 'hub', '--depth', '2', '--limit', str(CALLERS + 2))
    assert [len(level['callers']) for level in deep['levels']] == [CALLERS, 2]
    near = _json(wide, '--callers', 'hub', '--depth', '2', '--limit', '3')
    assert [(level['level'], len(level['callers'])) for level in near['levels']] == [(1, 3)]


def test_text_caps_itself_and_says_how_to_see_the_rest(wide):
    done = _run(wide, '--callers', 'hub')
    assert done.returncode == 0, done.stderr
    assert done.stdout.count('(calls hub)') == TEXT_CAP
    assert f'Total:      {CALLERS}' in done.stdout
    assert f'showing {TEXT_CAP} of {CALLERS}' in done.stdout and '--limit 0' in done.stdout


@pytest.mark.parametrize('extra, shown', [(('--limit', '0'), CALLERS), (('--all',), CALLERS), (('--limit', '120'), 120),
                                          (('--max-items', '120'), 120)])
def test_an_explicit_cap_replaces_the_text_cap(wide, extra, shown):
    done = _run(wide, '--callers', 'hub', *extra)
    assert done.returncode == 0, done.stderr
    assert done.stdout.count('(calls hub)') == shown
    assert done.stdout.count('showing') == (0 if shown == CALLERS else 1)


def test_a_short_answer_prints_no_cut(wide):
    assert 'showing' not in _run(wide, '--callers', 'caller_0').stdout


@pytest.mark.parametrize('extra', [('--limit', '2'), ('--max-items', '2'), ()])
def test_a_name_with_several_definitions_keeps_its_definition_sites(tmp_path, extra):
    """A callers answer's own ``definitions`` (where the name is defined) are not the walk's."""
    (tmp_path / 'a.py').write_text('def get():\n    return 1\n\n\n' + '\n\n'.join(
        f'def use_{i}():\n    return get()\n' for i in range(CALLERS)), encoding='utf-8')
    (tmp_path / 'b.py').write_text('def get():\n    return 2\n', encoding='utf-8')
    whole = _json(tmp_path, '--callers', 'get')
    assert len(whole['definitions']) == 2
    if extra:
        assert _json(tmp_path, '--callers', 'get', *extra)['definitions'] == whole['definitions']
    text = _run(tmp_path, '--callers', 'get', *extra)
    assert text.returncode == 0, text.stderr
    assert 'Defined in: 2 places' in text.stdout and f'Truncated callers: showing {extra[1] if extra else TEXT_CAP} of' in text.stdout


def test_callees_definitions_are_capped(wide):
    assert len(_json(wide, '--callees', 'hub2')['matches']) == CALLERS  # control
    document = _json(wide, '--callees', 'hub2', '--limit', '4')
    assert len(document['matches']) == 4 and _cut(document, 'matches') == [(4, CALLERS, 'limit')]
    text = _run(wide, '--callees', 'hub2').stdout
    assert text.count('  hub2\n') == TEXT_CAP
    assert f'across {CALLERS} definition(s)' in text and f'showing {TEXT_CAP} of {CALLERS}' in text


def test_a_callee_walk_is_capped_by_edges(wide):
    whole = _json(wide, '--callees', 'fan', '--depth', '2')
    assert len(_rows(whole, 'callees')) == whole['total_edges'] == 2 * CALLERS  # control: fan's calls, then hub each
    document = _json(wide, '--callees', 'fan', '--depth', '2', '--limit', '5')
    assert _rows(document, 'callees') == _rows(whole, 'callees')[:5]
    assert document['total_edges'] == 2 * CALLERS
    assert _cut(document, 'callees') == [(5, 2 * CALLERS, 'limit')]
    reached = {row['callee'] for row in _rows(document, 'callees')}
    assert {d['name'] for d in document['definitions']} == {'fan'} | reached
    text = _run(wide, '--callees', 'fan', '--depth', '2').stdout
    assert text.count('→') == TEXT_CAP and f'showing {TEXT_CAP} of {2 * CALLERS}' in text
    assert 'no calls detected' not in text  # a definition whose calls were cut is not one without calls


def test_all_changes_nothing_on_a_short_answer(wide):
    """--all is the request a short answer already satisfies: no cap value leaks into its JSON."""
    assert _json(wide, '--callers', 'caller_0', '--all') == _json(wide, '--callers', 'caller_0')
