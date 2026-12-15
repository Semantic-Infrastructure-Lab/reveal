"""Every walking noun answers the path as it is typed, and its default text stays readable (BACK-2988).

Two faults shipped past tests that name absolute tmp paths and small trees: calls --tests exclude failed on every
relative path (BACK-2987), and calls --callers printed every row of a common name (BACK-2986). Both are properties of
every noun that walks a directory, so both are checked on each one, for each value its declarations enumerate.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.base import get_adapter_class
from reveal.cli.invocation import RETIREMENTS

# noun -> the options that make a request of it (a noun with no default answer, and the views whose rows can be many)
REQUESTS = {
    'ast': [()],
    'calls': [('--callers', 'get'), ('--callees', 'get'), ('--callees', 'user_0', '--depth', '3'), ('--sort=-callers',)],
    'contracts': [()],
    'imports': [(), ('--importers',), ('--importers', 'pkg/hub.py'), ('--unused',), ('--circular',), ('--external',),
                ('--entrypoints',), ('--components',), ('--sort=-fan-in',)],
    'markdown': [(), ('--backlinks', 'docs/hub.md'), ('--view', 'links'), ('--view', 'lint'),
                 ('--view', 'aggregate', '--field', 'title')],
    'metrics': [(), ('--view', 'hotspots'), ('--view', 'provenance')],
    'overview': [()],
    'patches': [(), ('--view', 'pressure')],
    'surface': [(), ('--view', 'dir')],
}
FILES = 400
# The most default text a request may print on the tree below, in bytes: about 5,000 tokens. A view that lists one row
# per file or definition passes it at a few hundred files, and declares its rows in text_row_caps.
TEXT_BOUND = 20_000


@pytest.fixture(scope='module')
def big(tmp_path_factory):
    root = tmp_path_factory.mktemp('big')
    for name in ('pkg', 'tests', 'docs'):
        (root / name).mkdir()
    (root / 'pyproject.toml').write_text('[project]\nname = "p"\n', encoding='utf-8')
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'pkg' / 'hub.py').write_text('def get(key):\n    return key\n', encoding='utf-8')
    for i in range(FILES):
        (root / 'pkg' / f'module_number_{i}.py').write_text(
            f'import os\nimport json\nfrom typing import TypedDict\n\nfrom pkg.hub import get\n\n\nclass Row{i}(TypedDict):\n'
            f'    x: int\n\n\ndef user_{i}(x):\n    if x:\n        return get(os.getenv("KEY_{i}"))\n    return get(x)\n\n\n'
            f'class Box{i}:\n    def get(self):\n        return user_{i}(1)\n',
            encoding='utf-8')
        (root / 'docs' / f'page_number_{i}.md').write_text(f'# Page {i}\n\n[hub](hub.md)\n', encoding='utf-8')
    (root / 'docs' / 'hub.md').write_text('# Hub\n', encoding='utf-8')
    (root / 'tests' / 'test_pkg.py').write_text(
        'from unittest.mock import patch\n\nfrom pkg.hub import get\n\n\n' + ''.join(
            f'@patch("pkg.module_number_{i}.get")\ndef test_{i}(m):\n    assert get({i})\n\n\n' for i in range(FILES)), encoding='utf-8')
    return root


def _small(root):
    (root / 'src').mkdir()
    (root / 'tests').mkdir()
    (root / 'docs').mkdir()
    (root / 'pkg').mkdir()
    (root / 'pkg' / 'hub.py').write_text('def get(key):\n    return key\n\n\ndef user_0():\n    return get(1)\n', encoding='utf-8')
    (root / 'src' / 'app.py').write_text('import json\nfrom pkg.hub import get\n\n\ndef main():\n    return get(2)\n', encoding='utf-8')
    (root / 'tests' / 'test_app.py').write_text(
        'from unittest.mock import patch\n\nfrom pkg.hub import get\n\n\n@patch("pkg.hub.get")\ndef test_get(m):\n    assert get(3)\n',
        encoding='utf-8')
    (root / 'docs' / 'hub.md').write_text('# Hub\n', encoding='utf-8')
    (root / 'docs' / 'page.md').write_text('# Page\n\n[hub](hub.md)\n', encoding='utf-8')
    return root


def _choices(noun):
    """(flag, value) for every value a current, scalar control of *noun* enumerates."""
    for spec in get_adapter_class(noun).PARAM_SPECS:
        if spec.cli is None or not spec.choices or f'param:{noun}.{spec.name}' in RETIREMENTS or spec.flag_only:
            continue
        for value in spec.choices:
            yield spec.cli.flags[0], value


def _outcome(noun, target, options):
    """Exit code and the answer with what names the target's spelling left out."""
    run = _run_reveal_direct(noun, target, *options, '--format', 'json')
    document = json.loads(run.stdout) if run.stdout.startswith('{') else {}
    sizes = {key: len(value) if isinstance(value, (list, dict)) else value for key, value in document.items()
             if isinstance(value, (list, dict, int)) and key != 'meta'}
    return run.returncode, sizes, run


def _cases():
    for noun, requests in REQUESTS.items():
        for options in requests:
            yield noun, options
            given = {word.partition('=')[0] for word in options}
            for flag, value in _choices(noun):
                if flag not in given:
                    yield noun, (*options, f'{flag}={value}')


@pytest.mark.parametrize('noun, options', sorted(set(_cases())), ids=lambda value: value if isinstance(value, str) else ' '.join(value) or 'default')
def test_a_relative_path_answers_as_the_absolute_one(tmp_path, monkeypatch, noun, options):
    root = _small(tmp_path / 'proj') if (tmp_path / 'proj').mkdir() is None else None
    monkeypatch.chdir(root)
    absolute, whole, _run = _outcome(noun, root.as_posix(), options)
    assert absolute in (0, 1, 2), (_run.returncode, _run.stderr)  # 3: the request was accepted and its analysis failed
    for target, cwd in (('.', root), ('proj', root.parent), ('..', root / 'src')):
        monkeypatch.chdir(cwd)
        code, sizes, run = _outcome(noun, target, options)
        assert (code, sizes) == (absolute, whole), (target, run.stderr)


@pytest.mark.parametrize('noun, options', [(noun, options) for noun, requests in REQUESTS.items() for options in requests],
                         ids=lambda value: value if isinstance(value, str) else ' '.join(value) or 'default')
def test_json_keeps_every_row_and_a_named_cap_is_obeyed(big, monkeypatch, noun, options):
    """Controls on the text cap: it is the text sink's alone, and a request that names its own cap gets that one."""
    monkeypatch.chdir(big)
    whole = json.loads(_run_reveal_direct(noun, '.', *options, '--format', 'json').stdout)
    assert not [w for w in whole.get('meta', {}).get('warnings', []) if w.get('cause') == 'auto_cap' and noun != 'ast']  # ast caps its JSON too
    default = _run_reveal_direct(noun, '.', *options).stdout
    cut = [line for line in default.splitlines() if line.startswith('⚠ Truncated ') and '--limit 0 shows all' in line]
    for lift in ('--all', '--limit=0') if cut else ():  # a view whose text is capped takes the flags its notice names
        everything = _run_reveal_direct(noun, '.', *options, lift)
        assert everything.returncode in (0, 1), everything.stderr
        assert len(everything.stdout.splitlines()) > len(default.splitlines()) and not set(cut) & set(everything.stdout.splitlines())


@pytest.mark.parametrize('noun, options', [(noun, options) for noun, requests in REQUESTS.items() for options in requests],
                         ids=lambda value: value if isinstance(value, str) else ' '.join(value) or 'default')
def test_default_text_is_bounded_on_a_large_tree(big, monkeypatch, noun, options):
    monkeypatch.chdir(big)
    run = _run_reveal_direct(noun, '.', *options)
    assert run.returncode in (0, 1), run.stderr
    assert len(run.stdout.encode('utf-8')) <= TEXT_BOUND, f'{len(run.stdout)} bytes: cap the text view, or say how to narrow it'
