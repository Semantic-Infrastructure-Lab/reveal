"""Applied backstop: every answer-declaring control must declare ParamSpec.examples
and actually change the answer on a fixture rich enough to show it (BACK-2695).

Complements tests/test_ledger_backstop_back2656.py:
- The ledger backstop proves no declared read is reported unread.
- This applied backstop proves each control's declared example actually changes the
  rendered answer (JSON payload or text output) when dropped, catching read-but-not-applied
  silent drops while keeping ParamSpec.examples executable (plan criterion #6).
"""
import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import declared_adapter_class, flag_retirement_key

DECLARED = sorted(name for name, spec in COMMANDS.items() if spec.declared_adapter)


def _is_retired_control(noun: str, spec) -> bool:
    if spec.flag_only:
        return True
    if spec.cli is None:
        return True
    flags = [f for f in spec.flags if f.startswith('--')]
    if not flags:
        return True
    return all(
        (row := RETIREMENTS.get(flag_retirement_key(noun, spec, f))) is not None and row.stage != 'phase7'
        for f in flags
    )


def test_every_answer_declaring_control_has_examples():
    """Scott 2026-11-18 (BACK-2695 note #3): ParamSpec.examples is the single home for
    applied-test values; every non-retired answer-declaring control on every declared noun must have one."""
    missing = []
    for noun in DECLARED:
        cls = declared_adapter_class(noun)
        for spec in cls.PARAM_SPECS:
            if spec.answers and not _is_retired_control(noun, spec) and not spec.examples:
                missing.append(f'{noun}.{spec.name}')
    assert missing == [], f'Answer-declaring controls missing ParamSpec.examples: {missing}'


def _git(cwd: Path, *args: str, date: str | None = None) -> str:
    env = dict(os.environ)
    if date:
        env['GIT_AUTHOR_DATE'] = date
        env['GIT_COMMITTER_DATE'] = date
    proc = subprocess.run(['git', *args], cwd=str(cwd), check=True, capture_output=True, text=True,
                          encoding='utf-8', env=env)
    return proc.stdout.strip()


@pytest.fixture(scope='module')
def rich_workspace(tmp_path_factory):
    """A self-contained workspace with >=2 rows per list answer, >=4 git commits
    (across 2025/2026, 2 authors, a merge commit, a blame-ignored commit, and a
    working-tree diff), real hotspots, test patch pressure, config.yaml, markdown docs,
    and JSON arrays."""
    root = tmp_path_factory.mktemp('applied_backstop')
    proj = root / 'proj'
    proj.mkdir()

    # 1. Code files with varying complexity (including a >10 hotspot), calls, builtins, and imports
    (proj / 'util.py').write_text(
        'def helper(items):\n'
        '    return len(items) + 1\n\n'
        'def other_helper(x):\n'
        '    return str(x)\n\n'
        'def expect(x):\n'
        '    return x\n\n'
        'def check_it(x):\n'
        '    return expect(x)\n',  # a test-framework name: rank hides it unless --test-framework
        encoding='utf-8',
    )
    (proj / 'app.py').write_text(
        'import os\n'
        'import subprocess\n'
        'from util import helper, other_helper\n\n'
        'def simple():\n'
        '    return helper([1, 2])\n\n'
        'def main(items, a=False, b=False, c=False, d=False):\n'
        '    val = os.environ.get("APP_MODE", "dev")\n'
        '    total = 0\n'
        '    for item in items:\n'
        '        if a and item == 1:\n'
        '            total += helper([item])\n'
        '        elif a and item == 2:\n'
        '            total += len(str(item))\n'
        '        elif a and item == 3:\n'
        '            total += 2\n'
        '        elif a and item == 4:\n'
        '            total += 3\n'
        '        elif a and item == 5:\n'
        '            total += 4\n'
        '        elif b and c:\n'
        '            total += 5\n'
        '        elif b and d:\n'
        '            total += 6\n'
        '        elif c and d:\n'
        '            total += 7\n'
        '        elif item == 6:\n'
        '            total += 8\n'
        '        elif item == 7:\n'
        '            total += 9\n'
        '        elif item == 8:\n'
        '            total += 10\n'
        '        elif item == 9:\n'
        '            total += 11\n'
        '        elif item == 10:\n'
        '            total += 12\n'
        '        elif item == 11:\n'
        '            total += 13\n'
        '        else:\n'
        '            total += 14\n'
        '    if val == "prod":\n'
        '        if a:\n'
        '            if b:\n'
        '                if c:\n'
        '                    if d:\n'
        '                        total += 100\n'
        '        subprocess.run(["echo", other_helper(total)], check=False)\n'
        '    return total\n\n'
        'class Service:\n'
        '    def run(self, data):\n'
        '        return main(data)\n',
        encoding='utf-8',
    )
    (proj / 'extra.py').write_text(
        'from util import helper\n'
        'from app import main\n\n'
        'def entry():\n'
        '    return main([1, 2, 3]) + helper([4])\n',
        encoding='utf-8',
    )
    # Non-code config file so metrics --code-only excludes it
    (proj / 'config.yaml').write_text('mode: dev\nretries: 3\n', encoding='utf-8')

    tests_dir = proj / 'tests'
    tests_dir.mkdir()
    (tests_dir / 'test_app.py').write_text(
        'from unittest.mock import patch\n'
        'from app import main\n\n'
        'def setUp():\n'
        '    return main([0])\n\n'
        'def test_main_1():\n'
        '    with patch("util.helper"), patch("util.other_helper"), patch("subprocess.run"), patch("os.environ"):\n'
        '        assert main([1]) >= 0\n\n'
        'def test_main_2():\n'
        '    with patch("util.helper"), patch("util.other_helper"), patch("subprocess.run"):\n'
        '        assert main([2]) >= 0\n\n'
        'def test_main_3():\n'
        '    with patch("util.helper"), patch("util.other_helper"), patch("subprocess.run"):\n'
        '        assert main([3]) >= 0\n\n'
        'def test_main_4():\n'
        '    with patch("util.helper"):\n'
        '        assert main([4]) >= 0\n',
        encoding='utf-8',
    )

    # 2. Markdown docs (beta.md intentionally lacks status so lint-fields detects it)
    docs = proj / 'docs'
    docs.mkdir()
    (docs / 'alpha.md').write_text(
        '---\ntitle: Alpha Guide\nstatus: active\ntags: [core, guide]\n---\n'
        '# Alpha\n\nSee [beta](beta.md) for the guide details.\n',
        encoding='utf-8',
    )
    (docs / 'beta.md').write_text(
        '---\ntitle: Beta Notes\ntags: [notes]\n---\n'
        '# Beta\n\nBackground notes without the target word.\n',
        encoding='utf-8',
    )
    (docs / 'gamma.md').write_text(
        '---\ntitle: Gamma Reference\nstatus: active\n---\n'
        '# Gamma\n\nAnother guide entry linking to [alpha](alpha.md).\n',
        encoding='utf-8',
    )

    # 3. JSON data with array of objects
    (proj / 'items.json').write_text(
        json.dumps([
            {'name': 'low', 'score': 1},
            {'name': 'mid', 'score': 5},
            {'name': 'high', 'score': 10},
        ], indent=2),
        encoding='utf-8',
    )

    # 4. Initialize git repo with commits across 2025/2026, 2 authors, merge, and blame-ignore commit
    _git(proj, 'init', '-b', 'main')
    _git(proj, 'config', 'user.email', 'alice@example.com')
    _git(proj, 'config', 'user.name', 'Alice')
    _git(proj, 'add', '.')
    _git(proj, 'commit', '-m', 'initial commit', date='2025-06-01T12:00:00Z')

    # Add enough commits touching app.py across 2025 and 2026 to exceed metrics CHURN_THRESHOLD (20)
    # so --churn off, --since 2026-01-01, and --merges off each change the hotspot score.
    for i in range(1, 11):
        (proj / 'app.py').write_text(
            (proj / 'app.py').read_text(encoding='utf-8') + f'# 2025 edit {i}\n',
            encoding='utf-8',
        )
        _git(proj, 'add', 'app.py')
        _git(proj, 'commit', '-m', f'chore: 2025 edit {i}', date=f'2025-07-{i:02d}T12:00:00Z')

    for i in range(1, 12):
        (proj / 'app.py').write_text(
            (proj / 'app.py').read_text(encoding='utf-8') + f'# 2026 edit {i}\n',
            encoding='utf-8',
        )
        _git(proj, 'add', 'app.py')
        _git(proj, 'commit', '-m', f'chore: 2026 edit {i}', date=f'2026-02-{i:02d}T12:00:00Z')

    _git(proj, 'checkout', '-b', 'feature')
    (proj / 'util.py').write_text(
        (proj / 'util.py').read_text(encoding='utf-8') + '\ndef extra_util():\n    return 42\n',
        encoding='utf-8',
    )
    (proj / 'app.py').write_text(
        (proj / 'app.py').read_text(encoding='utf-8') + '# feature branch edit\n',
        encoding='utf-8',
    )
    _git(proj, 'config', 'user.email', 'bob@example.com')
    _git(proj, 'config', 'user.name', 'Bob')
    _git(proj, 'add', 'util.py', 'app.py')
    _git(proj, 'commit', '-m', 'fix: add extra_util', date='2026-03-10T12:00:00Z')

    _git(proj, 'checkout', 'main')
    (proj / 'app.py').write_text(
        (proj / 'app.py').read_text(encoding='utf-8') + '\n# main branch touch\n',
        encoding='utf-8',
    )
    _git(proj, 'config', 'user.email', 'alice@example.com')
    _git(proj, 'config', 'user.name', 'Alice')
    _git(proj, 'add', 'app.py')
    _git(proj, 'commit', '-m', 'chore: touch app.py', date='2026-04-01T12:00:00Z')
    touch_sha = _git(proj, 'rev-parse', 'HEAD')

    # Add a formatting commit + .git-blame-ignore-revs so --auto-ignore off and --ignore-commits both apply
    (proj / 'app.py').write_text(
        (proj / 'app.py').read_text(encoding='utf-8') + '# formatting pass\n',
        encoding='utf-8',
    )
    _git(proj, 'config', 'user.email', 'bob@example.com')
    _git(proj, 'config', 'user.name', 'Bob')
    _git(proj, 'add', 'app.py')
    _git(proj, 'commit', '-m', 'style: format app.py', date='2026-04-02T12:00:00Z')
    format_sha = _git(proj, 'rev-parse', 'HEAD')
    (proj / '.git-blame-ignore-revs').write_text(format_sha + '\n', encoding='utf-8')
    _git(proj, 'add', '.git-blame-ignore-revs')
    _git(proj, 'commit', '-m', 'chore: add blame ignore revs', date='2026-04-03T12:00:00Z')

    # Merge feature cleanly (resolve app.py by keeping both lines so the merge commit touches app.py)
    subprocess.run(['git', 'merge', '--no-ff', '--no-commit', 'feature'], cwd=str(proj),
                   capture_output=True, text=True, encoding='utf-8')
    (proj / 'app.py').write_text(
        (proj / 'app.py').read_text(encoding='utf-8').replace('<<<<<<< HEAD\n', '').replace('=======\n', '').replace('>>>>>>> feature\n', ''),
        encoding='utf-8',
    )
    _git(proj, 'add', 'app.py')
    _git(proj, 'commit', '-m', 'Merge branch feature', date='2026-05-01T12:00:00Z')

    # Working-tree modification on app.py so git --view diff has a real diff for --context
    (proj / 'app.py').write_text(
        (proj / 'app.py').read_text(encoding='utf-8') + '# uncommitted change\n',
        encoding='utf-8',
    )

    return {'proj': proj, 'touch_sha': touch_sha[:7]}


def _example_tokens(noun: str, example: str) -> list[str]:
    """Extract flag tokens from a ParamSpec example (handles both '--flag val' and 'reveal NOUN TARGET --flag val')."""
    tokens = shlex.split(example)
    if len(tokens) >= 2 and tokens[0] == 'reveal' and tokens[1] == noun:
        idx = 2
        if idx < len(tokens) and not tokens[idx].startswith('-'):
            idx += 1
        return tokens[idx:]
    return tokens


def _drop_control(tokens: list[str], flag: str) -> list[str]:
    """Remove *flag* (and its value if any) from *tokens*."""
    out = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == flag:
            i += 1
            if i < len(tokens) and not tokens[i].startswith('-'):
                i += 1
            continue
        if tok.startswith(flag + '='):
            i += 1
            continue
        out.append(tok)
        i += 1
    return out


def _replace_flag_value(tokens: list[str], flag: str, new_value: str) -> list[str]:
    out = list(tokens)
    for i, tok in enumerate(out):
        if tok == flag and i + 1 < len(out):
            out[i + 1] = new_value
            return out
        if tok.startswith(flag + '='):
            out[i] = f'{flag}={new_value}'
            return out
    return out


def _normalize_json(stdout: str) -> dict | list:
    data = json.loads(stdout)
    if isinstance(data, dict):
        data = {k: v for k, v in data.items() if k != 'meta'}
        data.pop('query', None)
    return data


_APPLIED_PROBES = [
    ('ast', lambda w: str(w['proj'])),
    ('calls', lambda w: str(w['proj'])),
    ('imports', lambda w: str(w['proj'])),
    ('metrics', lambda w: str(w['proj'])),
    ('markdown', lambda w: str(w['proj'] / 'docs')),
    ('json', lambda w: str(w['proj'] / 'items.json')),
    ('git', lambda w: str(w['proj'] / 'app.py')),
    ('patches', lambda w: str(w['proj'])),
    ('overview', lambda w: str(w['proj'])),
]


def _applied_cases():
    cases = []
    for noun, target_fn in _APPLIED_PROBES:
        cls = declared_adapter_class(noun)
        for spec in cls.PARAM_SPECS:
            if not spec.answers or _is_retired_control(noun, spec):
                continue
            if spec.role == 'operation':
                continue
            example = spec.examples[0]
            if not example.startswith('--') and not example.startswith(f'reveal {noun} '):
                continue
            cases.append((noun, target_fn, spec))
    return cases


def _prepare_pair(rich_workspace, noun: str, target_fn, spec):
    """Build (target, with_tokens, without_tokens) from *spec.examples[0]* on *rich_workspace*."""
    target = target_fn(rich_workspace)
    flag = spec.cli.flags[0]
    tokens = _example_tokens(noun, spec.examples[0])

    # Cap controls whose human-friendly example (10 or 20) exceeds the compact fixture size:
    # test with 1 so the cap actually truncates the fixture's rows.
    if spec.name == 'limit':
        tokens = _replace_flag_value(tokens, '--limit', '1')

    if noun == 'calls' and not any(t in ('--callers', '--callees', '--sort') for t in tokens):
        if spec.name in ('test-framework', 'limit'):
            tokens = ['--sort=-callers', *tokens]
        else:
            tokens = ['--callees', 'main', *tokens]
    elif noun == 'git':
        if spec.name in ('detail', 'ignore-commits', 'auto-ignore'):
            if '--view' not in tokens:
                tokens = ['--view', 'blame', *tokens]
            if spec.name == 'ignore-commits':
                tokens = _replace_flag_value(tokens, '--ignore-commits', rich_workspace['touch_sha'])
        elif spec.name in ('where', 'merges', 'sort', 'limit', 'offset', 'since', 'until', 'element'):
            if '--view' not in tokens:
                tokens = ['--view', 'history', *tokens]
            if spec.name in ('where', 'merges', 'sort', 'since', 'until'):
                target = str(rich_workspace['proj'])
        elif spec.name == 'context':
            tokens = [*tokens, '--ref', rich_workspace['touch_sha']]
        elif spec.name == 'scan-limit':
            target = str(rich_workspace['proj'])

    # Required-parameter control (markdown --view aggregate requires --field): compare two distinct values.
    if (noun, spec.name) == ('markdown', 'field'):
        without = _replace_flag_value(tokens, '--field', 'tags')
    else:
        without = _drop_control(tokens, flag)
    return target, tokens, without


@pytest.mark.parametrize(
    'noun,target_fn,spec',
    _applied_cases(),
    ids=[f'{n}.{s.name}' for n, _, s in _applied_cases()],
)
def test_declared_control_example_changes_answer(rich_workspace, noun, target_fn, spec):
    """Every canonical answer-declaring control's ParamSpec.examples[0] must produce a
    valid answer that differs from running the same request without that control."""
    target, tokens, without = _prepare_pair(rich_workspace, noun, target_fn, spec)
    flag = spec.cli.flags[0]

    if flag == '--format':
        res_with = _run_reveal_direct(noun, target, *tokens)
        res_without = _run_reveal_direct(noun, target, *without)
        assert res_with.returncode == 0, res_with.stderr
        assert res_without.returncode == 0, res_without.stderr
        assert res_with.stdout != res_without.stdout, f'{noun}.{spec.name} did not change output'
        return

    res_with = _run_reveal_direct(noun, target, *tokens, '--format', 'json')
    res_without = _run_reveal_direct(noun, target, *without, '--format', 'json')
    # scan-limit intentionally exits 3 when the budget truncates a required commit walk.
    allowed_rc = (0, 1, 3) if spec.name == 'scan-limit' else (0, 1)
    assert res_with.returncode in allowed_rc, f'{noun}.{spec.name} failed ({res_with.returncode}): {res_with.stderr}'
    assert res_without.returncode in (0, 1), f'baseline without {noun}.{spec.name} failed: {res_without.stderr}'

    if res_with.returncode != res_without.returncode:
        return
    if _normalize_json(res_with.stdout) != _normalize_json(res_without.stdout):
        return

    text_with = _run_reveal_direct(noun, target, *tokens)
    text_without = _run_reveal_direct(noun, target, *without)
    assert text_with.stdout != text_without.stdout, (
        f'{noun}.{spec.name} ({spec.examples[0]}) changed neither JSON nor text output!'
    )


def test_applied_backstop_catches_silent_drop(rich_workspace):
    """Negative control: comparing two identical requests (simulating a dropped control)
    must be detected as unchanged."""
    target = str(rich_workspace['proj'])
    r1 = _run_reveal_direct('ast', target, '--format', 'json')
    r2 = _run_reveal_direct('ast', target, '--format', 'json')
    assert r1.returncode == r2.returncode == 0
    assert _normalize_json(r1.stdout) == _normalize_json(r2.stdout)
