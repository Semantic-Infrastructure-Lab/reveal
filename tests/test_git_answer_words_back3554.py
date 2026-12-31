"""One word for one fact in the git answers (BACK-3554 points 30 to 32).

``--element NAME`` came back in three forms: the name (a history), an object with its lines (blame), ``element_filter`` (a
diff), and not at all in a timeline.
"""
import json
from datetime import datetime

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

FILE = 'proj/app.py'
START = 1700000000
BLAME = ('--view', 'blame')
DIFF = ('--view', 'diff')
HISTORY = ('--view', 'history')
TIMELINE = ('--view', 'history', '--bucket', 'month')
ELEMENT_VIEWS = {'history': (HISTORY, 'git_file_history'), 'timeline': (TIMELINE, 'git_timeline'),
                 'blame': (BLAME, 'git_file_blame'), 'diff': (DIFF, 'git_file_diff')}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """Three commits, a day apart, of a file whose ``add`` is on lines 3 and 4; each changes ``add``."""
    root = tmp_path / 'proj'
    root.mkdir()
    repo = pygit2.init_repository(str(root))
    parents = []
    for index in range(3):
        (root / 'app.py').write_text(f'import os\n\ndef add(a, b):\n    return a + b + {index}\n\n\ndef other():\n    return os\n',
                                     encoding='utf-8')
        repo.index.add('app.py')
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', START + index * 86400, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(), parents)]
    monkeypatch.chdir(tmp_path)
    return root


def _answer(*argv):
    run = _run_reveal_direct('git', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('view', list(ELEMENT_VIEWS))
def test_element_is_the_name_typed_on_every_view(proj, view):
    argv, kind = ELEMENT_VIEWS[view]
    doc = _answer(FILE, *argv, '--element', 'add')
    assert doc['type'] == kind
    assert doc.get('element') == 'add' and 'element_filter' not in doc


def test_every_view_that_takes_an_element_is_asked():
    """The table above names each answer the option is declared for, so a new one is asked too."""
    from reveal.adapters.git.params import PARAM_SPECS
    element = next(spec for spec in PARAM_SPECS if spec.name == 'element')
    assert set(element.answers) == {kind for _, kind in ELEMENT_VIEWS.values()}


@pytest.mark.parametrize('element,lines', [('add', (3, 4)), ('L2-L5', (2, 5)), ('l5-2', (2, 5))])
def test_the_lines_blame_read_are_element_range(proj, element, lines):
    doc = _answer(FILE, *BLAME, '--element', element)
    assert doc['element'] == element
    assert doc.get('element_range') == {'line_start': lines[0], 'line_end': lines[1]}


@pytest.mark.parametrize('view', list(ELEMENT_VIEWS))
def test_an_answer_not_asked_for_an_element_names_none(proj, view):
    doc = _answer(FILE, *ELEMENT_VIEWS[view][0])
    assert {'element', 'element_filter', 'element_range'} & set(doc) == set()


def _infos(value):
    """Every ``commit_info`` of an answer, at any depth."""
    if isinstance(value, dict):
        yield from ([value['commit_info']] if 'commit_info' in value else [])
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _infos(item)


@pytest.mark.parametrize('argv,kind', [(('proj/app.py@HEAD~1',), 'git_file_structure'),
                                       (('proj/app.py@HEAD~1', '--detail', 'raw'), 'git_file'),
                                       (('proj/app.py@HEAD~1', *DIFF), 'git_file_diff'), (('proj@HEAD~1',), 'git_ref'),
                                       (('proj/app.py@HEAD~1', *BLAME, '--element', 'L4-L4'), 'git_file_blame')])
def test_the_date_of_a_commit_info_is_the_whole_time(proj, argv, kind):
    """A file at a ref gave the day alone, in no zone; the others the time with its offset."""
    doc = _answer(*argv)
    infos = list(_infos(doc))
    assert doc['type'] == kind and infos
    assert [datetime.strptime(info['date'], '%Y-%m-%d %H:%M:%S %z').timestamp() for info in infos] == [START + 86400]


@pytest.mark.parametrize('option,word', [((), 'normal'), (('--detail', 'normal'), 'normal'), (('--detail', 'full'), 'full')])
def test_the_detail_of_a_blame_is_the_word_the_option_takes(proj, option, word):
    from reveal.adapters.git.params import DETAIL
    assert word in DETAIL.choices
    assert _answer(FILE, *BLAME, *option)['detail'] == word


@pytest.mark.parametrize('option,heading', [((), 'File Blame Summary: app.py'), (('--detail', 'normal'), 'File Blame Summary: app.py'),
                                            (('--detail', 'full'), 'File Blame (Detailed): app.py @ HEAD')])
def test_the_text_of_a_blame_still_follows_the_detail(proj, option, heading):
    """Control: a word is true whichever it is, so the renderer must read it, not test it."""
    run = _run_reveal_direct('git', FILE, *BLAME, *option)
    assert run.returncode == 0 and run.stdout.startswith(heading), run.stdout


@pytest.mark.parametrize('argv,line', [(HISTORY, 'Element History: app.py → add @ HEAD'), (BLAME, 'Element Blame: app.py → add'),
                                       (BLAME, 'Lines 3-4 (2 hunks)'), (DIFF, 'Element filter: add')])
def test_the_text_still_names_the_element(proj, argv, line):
    """Control: the headings do not move."""
    run = _run_reveal_direct('git', FILE, *argv, '--element', 'add')
    assert run.returncode == 0 and line in run.stdout.splitlines(), run.stdout
