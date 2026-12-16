"""A pre-release (1.0.0rc1) goes through the same release checks as X.Y.Z (BACK-3012).

release.sh refused any version but X.Y.Z, V007 could not read a pre-release out of
pyproject.toml (and read 1.0.0rc1 in AGENT_HELP.md as 1.0.0), V011 skipped its checklist
silently, and the CHANGELOG coverage check and the release-heading test never saw an rc tag.
One version grammar, ``RELEASE_VERSION``, now serves all of them.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from reveal.rules.validation.utils import RELEASE_VERSION, release_sort_key
from reveal.rules.validation.V007 import V007
from reveal.rules.validation.V011 import V011

ROOT = Path(__file__).resolve().parent.parent

ACCEPTED = ['0.136.0', '1.0.0', '1.0.0rc1', '1.0.0rc12', '2.1.0a1', '2.1.0b3', '10.20.30']
REFUSED = ['1.0', '1.0.0.0', 'v1.0.0', '1.0.0-rc1', '1.0.0.rc1', '1.0.0rc', '1.0.0dev1',
           '1.0.0.post1', '1.0.0RC1', ' 1.0.0', '']


@pytest.mark.parametrize('version', ACCEPTED)
def test_grammar_accepts_final_and_pep440_prereleases(version):
    assert re.fullmatch(RELEASE_VERSION, version)


@pytest.mark.parametrize('version', REFUSED)
def test_grammar_refuses_other_spellings(version):
    assert not re.fullmatch(RELEASE_VERSION, version)


def test_sort_key_puts_prereleases_before_their_final():
    ordered = ['0.136.0', '1.0.0a1', '1.0.0b1', '1.0.0rc1', '1.0.0rc2', '1.0.0rc10', '1.0.0', '1.0.1']
    assert sorted(reversed(ordered), key=release_sort_key) == ordered


def _release_sh_regex():
    text = (ROOT / 'scripts' / 'release.sh').read_text(encoding='utf-8')
    match = re.search(r'\[\[ "\$NEW_VERSION" =~ (\S+) \]\]', text)
    assert match, 'release.sh no longer validates NEW_VERSION with =~'
    return match.group(1)


@pytest.mark.skipif(shutil.which('bash') is None or sys.platform == 'win32', reason='needs bash')
@pytest.mark.parametrize('version', ACCEPTED + REFUSED)
def test_release_sh_accepts_exactly_the_shared_grammar(version):
    regex = _release_sh_regex()
    # The regex goes through a variable, as bash requires for a pattern held in a string.
    probe = subprocess.run(['bash', '-c', 're=$1; [[ "$2" =~ $re ]]', '_', regex, version],
                           capture_output=True, timeout=30)
    assert (probe.returncode == 0) == bool(re.fullmatch(RELEASE_VERSION, version))


def test_release_sh_marks_a_prerelease_and_polls_pypi_for_it():
    text = (ROOT / 'scripts' / 'release.sh').read_text(encoding='utf-8')
    assert '--prerelease' in text, 'gh release create must mark an rc as a pre-release'
    assert 'pip index versions --pre' in text or 'PIP_PRE' in text, \
        'pip index versions hides pre-releases unless --pre is given'


_CHANGELOG = """# Changelog

## [Unreleased]

- next

## [1.0.0] - 2026-12-28

- final entry

## [1.0.0rc1] - 2026-12-21

- rc entry

## [0.136.0] - 2026-12-07

- old
"""


def _release_sh_lines(*prefixes):
    lines = (ROOT / 'scripts' / 'release.sh').read_text(encoding='utf-8').splitlines()
    found = [line for line in lines if line.startswith(prefixes)]
    assert len(found) == len(prefixes), f'release.sh lost one of {prefixes}'
    return '\n'.join(found)


def _bash(script, version, cwd):
    return subprocess.run(['bash', '-c', 'set -euo pipefail; NEW_VERSION=$1\n' + script, '_', version],
                          cwd=cwd, capture_output=True, text=True, encoding='utf-8', timeout=30)


@pytest.mark.skipif(shutil.which('bash') is None or shutil.which('awk') is None
                    or sys.platform == 'win32', reason='needs bash and awk')
@pytest.mark.parametrize('version, notes', [('1.0.0', '- final entry'), ('1.0.0rc1', '- rc entry'),
                                            ('0.136.0', '- old'), ('1.0.1', '')])
def test_release_sh_finds_exactly_its_own_changelog_section(tmp_path, version, notes):
    (tmp_path / 'CHANGELOG.md').write_text(_CHANGELOG, encoding='utf-8')
    script = _release_sh_lines('VERSION_HEADING_RE=', 'CHANGELOG_SECTION=') + '\n' + \
        'grep -qE "$VERSION_HEADING_RE" CHANGELOG.md && echo HEADED\nprintf "%s" "$CHANGELOG_SECTION"'
    out = _bash(script, version, tmp_path)
    assert out.returncode == 0 and 'warning' not in out.stderr, out.stderr
    assert out.stdout.startswith('HEADED') == bool(notes)
    assert out.stdout.removeprefix('HEADED\n').strip() == notes


@pytest.mark.skipif(shutil.which('bash') is None or sys.platform == 'win32', reason='needs bash')
@pytest.mark.parametrize('version, listing, live', [
    ('1.0.0rc1', 'Available versions: 1.0.0rc1, 0.136.0', True),
    ('1.0.0', 'Available versions: 1.0.0rc1, 0.136.0', False),   # rc1 is not 1.0.0
    ('1.0.0', 'Available versions: 1.0.0, 1.0.0rc1, 0.136.0', True),
    ('0.136.0', 'Available versions: 1.0.0rc1, 0.136.0', True),
    ('1.0.0rc1', 'Available versions: 0.136.0', False),
])
def test_release_sh_pypi_poll_matches_the_exact_version(tmp_path, version, listing, live):
    script = _release_sh_lines('PYPI_HAS_VERSION_RE=') + '\n' + \
        f'echo {listing!r} | grep -qE "$PYPI_HAS_VERSION_RE"'
    assert (_bash(script, version, tmp_path).returncode == 0) == live


def _project(tmp_path, pyproject_version, changelog_heading, agent_help_version=None):
    reveal_root = tmp_path / 'reveal'
    (reveal_root / 'docs').mkdir(parents=True)
    (tmp_path / 'pyproject.toml').write_text(
        f'[project]\nname = "reveal-cli"\nversion = "{pyproject_version}"\n', encoding='utf-8')
    (tmp_path / 'CHANGELOG.md').write_text(
        f'# Changelog\n\n## [Unreleased]\n\n{changelog_heading}\n\n- An entry.\n', encoding='utf-8')
    if agent_help_version:
        (reveal_root / 'docs' / 'AGENT_HELP.md').write_text(
            f'# Agent help\n\n**Version:** {agent_help_version}\n', encoding='utf-8')
    return reveal_root


def _run(rule_cls, reveal_root):
    module = rule_cls.__module__
    with mock.patch(f'{module}.find_reveal_root', return_value=reveal_root), \
            mock.patch(f'{module}.is_dev_checkout', return_value=True):
        return rule_cls().check(file_path='reveal://', structure=None, content='')


def test_v007_reads_a_prerelease_version(tmp_path):
    root = _project(tmp_path, '1.0.0rc1', '## [1.0.0rc1] - 2026-12-21', '1.0.0rc1')
    assert [d.message for d in _run(V007, root)] == []


def test_v007_tells_an_rc_marker_from_the_final_version(tmp_path):
    # AGENT_HELP still says rc1 after the final bump: read as 1.0.0, it used to pass.
    root = _project(tmp_path, '1.0.0', '## [1.0.0] - 2026-12-28', '1.0.0rc1')
    messages = [d.message for d in _run(V007, root)]
    assert messages == ['AGENT_HELP.md version mismatch: 1.0.0rc1 != 1.0.0']


def test_v007_changelog_heading_must_name_the_prerelease_itself(tmp_path):
    root = _project(tmp_path, '1.0.0rc1', '## [1.0.0] - 2026-12-21', '1.0.0rc1')
    messages = [d.message for d in _run(V007, root)]
    assert messages == ['CHANGELOG.md missing section for v1.0.0rc1']


def test_v011_checks_a_prerelease_changelog_date(tmp_path):
    # Undated: the checklist must say so instead of skipping a version it could not read.
    root = _project(tmp_path, '1.0.0rc1', '## [1.0.0rc1]')
    messages = [d.message for d in _run(V011, root)]
    assert messages == ['CHANGELOG.md [1.0.0rc1] section missing date or marked Unreleased']


def test_v011_accepts_a_dated_prerelease(tmp_path):
    root = _project(tmp_path, '1.0.0rc1', '## [1.0.0rc1] - 2026-12-21')
    assert [d.message for d in _run(V011, root)] == []


def test_v011_roadmap_rc_heading_is_not_the_final_release(tmp_path):
    root = _project(tmp_path, '1.0.0', '## [1.0.0] - 2026-12-28')
    roadmap = "# Roadmap\n\n## What We've Shipped\n\n### v1.0.0rc1 - Release candidate\n\n## Next\n"
    (tmp_path / 'ROADMAP.md').write_text(roadmap, encoding='utf-8')
    assert [d.message for d in _run(V011, root)] == ["ROADMAP.md doesn't mention v1.0.0 in 'What We've Shipped'"]
    (tmp_path / 'ROADMAP.md').write_text(roadmap.replace('### v1.0.0rc1', '### v1.0.0 - Stable\n\n### v1.0.0rc1'),
                                         encoding='utf-8')
    assert [d.message for d in _run(V011, root)] == []


def test_changelog_coverage_counts_an_rc_tag_as_the_last_release():
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        import check_changelog_coverage as coverage
    finally:
        sys.path.remove(str(ROOT / 'scripts'))
    tags = 'v0.135.0\nv0.136.0\nv1.0.0rc1\nv0.99.0\nnot-a-release\n'
    with mock.patch.object(coverage, '_git', return_value=tags):
        assert coverage.last_release_tag() == 'v1.0.0rc1'
    with mock.patch.object(coverage, '_git', return_value=tags + 'v1.0.0\n'):
        assert coverage.last_release_tag() == 'v1.0.0'


def test_changelog_coverage_section_stops_at_an_rc_heading():
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        import check_changelog_coverage as coverage
    finally:
        sys.path.remove(str(ROOT / 'scripts'))
    text = ('# Changelog\n\n## [Unreleased]\n\n- After rc1 (BACK-1).\n\n'
            '## [1.0.0rc1] - 2026-12-21\n\n- In rc1 (BACK-2).\n\n## [0.136.0] - 2026-12-07\n\n- Old.\n')
    with mock.patch.object(Path, 'read_text', return_value=text):
        section = coverage.unreleased_section('v1.0.0rc1')
    assert 'BACK-1' in section and 'BACK-2' not in section
