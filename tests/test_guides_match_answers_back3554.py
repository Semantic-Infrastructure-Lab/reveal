"""Five pages that the last answers of batch B04 left behind (BACK-3554): each test asks for the answer, then reads the page."""
import json
import re
from pathlib import Path

import pytest

from conftest import _run_reveal_in
from outline_samples import _ARCHIVES, write_archive

pytestmark = pytest.mark.cli

DOCS = Path(__file__).resolve().parent.parent / 'reveal' / 'docs'


def section(page, heading):
    """The text under *heading*, to the next one of its level or above."""
    level = len(heading) - len(heading.lstrip('#'))
    text = (DOCS / page).read_text(encoding='utf-8').partition(f'\n{heading}\n')[2]
    assert text, f'{page} has no {heading}'
    return re.split(rf'\n#{{1,{level}}} ', text)[0]


@pytest.fixture
def validated(tmp_path):
    (tmp_path / 'ok.md').write_text('---\ntitle: a\n---\n# A\n', encoding='utf-8')
    (tmp_path / 'bad.md').write_text('# B\n', encoding='utf-8')
    (tmp_path / 'a.py').write_text('x = 1\n', encoding='utf-8')
    run = _run_reveal_in(tmp_path, '--stdin', '--validate-schema', 'hugo', '--format', 'json', stdin='ok.md\nbad.md\ngone.md\na.py\n.\n')
    return run.returncode, json.loads(run.stdout)


@pytest.mark.parametrize('page, heading', [('guides/SCHEMA_VALIDATION_HELP.md', '### Validating paths from stdin'),
                                           ('development/OUTPUT_CONTRACT.md', '### A line a list passed over (`input_skipped`)')])
def test_a_validation_list_passes_over_a_line_that_is_no_markdown_file(validated, page, heading):
    code, answer = validated
    assert code == 1 and answer['summary']['total'] == 2 and answer['summary']['exit_code'] == 1
    assert [entry['type'] for entry in answer['meta']['warnings']] == ['input_skipped'] * 3
    text = section(page, heading)
    assert '--validate-schema' in text and '`input_skipped`' in text
    assert [key for key in answer['summary'] if f'`{key}`' not in text] == []


def test_the_exit_codes_of_a_validation(tmp_path):
    (tmp_path / 'ok.md').write_text('---\ntitle: a\n---\n# A\n', encoding='utf-8')
    ask = lambda lines: _run_reveal_in(tmp_path, '--stdin', '--validate-schema', 'hugo', stdin=lines).returncode  # noqa: E731
    assert (ask('ok.md\ngone.md\n'), ask('ok.md\ngit://x@HEAD\n')) == (0, 2)
    codes = dict(re.findall(r'^- \*\*(\d)\*\* - (.*)$', section('guides/SCHEMA_VALIDATION_HELP.md', '### Exit Codes'), re.M))
    assert 'URI' in codes['2'] and 'not a Markdown file' not in codes['3'] and 'rule module' in codes['3']


def test_a_deck_whose_order_is_a_guess(tmp_path):
    write_archive(tmp_path / 'a.pptx', _ARCHIVES['.pptx'])
    answer = json.loads(_run_reveal_in(tmp_path, 'a.pptx', '--format', 'json').stdout)
    assert [entry['type'] for entry in answer['meta']['warnings']] == ['slide_order_unresolved']
    assert '`slide_order_unresolved`' in (DOCS / 'development/OUTPUT_CONTRACT.md').read_text(encoding='utf-8')


def test_the_markdown_guides_grep_sample(tmp_path):
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'README.md').write_text('# A\n' + '\n' * 28 + '[r](https://github.com/user/repo) [d](https://docs.example.com/x)\n\n'
                                        '[a](./docs/api.md) [t](./docs/tutorial.md)\n', encoding='utf-8')
    text = section('adapters/MARKDOWN_GUIDE.md', '### Grep Format')
    command, _, sample = re.search(r'```bash\n\$ reveal (.*?)\n(.*?)```', text, re.S).group(0)[len('```bash\n$ reveal '):-3].partition('\n')
    assert sample == _run_reveal_in(tmp_path, *command.split()).stdout
    assert 'grep -E' not in text and 'interleaved' not in text


def test_the_nginx_guide_says_when_the_audit_cannot_tell(tmp_path):
    (tmp_path / 'nginx.conf').write_text('http {\n  server {\n    listen 80;\n    server_name a.com;\n  }\n', encoding='utf-8')
    assert _run_reveal_in(tmp_path, 'nginx.conf', '--global-audit').returncode == 3
    assert '3 when the braces do not balance' in section('adapters/NGINX_GUIDE.md', '#### `--global-audit`')


def test_the_git_guides_dates_are_full_times():
    """``git REPO`` prints them so (``test_git_ref_dates_back3554.py``)."""
    text = (DOCS / 'adapters/GIT_ADAPTER_GUIDE.md').read_text(encoding='utf-8')
    dates = re.findall(r'"date": "([^"]*)"', text)
    assert len(dates) >= 9 and [date for date in dates if not re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [-+]\d{4}', date)] == []
