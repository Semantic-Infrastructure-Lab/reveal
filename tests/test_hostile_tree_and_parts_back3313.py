"""A git tree cannot write outside its export folder (BACK-3313), nor a workbook part unpack without limit (BACK-3314)."""
import os
import re
import subprocess
import sys
import tempfile
import zipfile
import zlib
from types import SimpleNamespace

import pytest

from reveal import errors
from reveal.adapters.xlsx import XlsxAdapter
from reveal.analyzers.office import base as office


@pytest.fixture
def forge(tmp_path, monkeypatch):
    """A repository, its temp folder, and ``commit(name, kind)``: HEAD's tree plus one entry of any name, which git itself never writes."""
    pytest.importorskip('pygit2')
    root, temp = tmp_path / 'repo', tmp_path / 'temp'
    root.mkdir()
    temp.mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(temp))

    def git(*args, given=''):
        """Bytes both ways: text mode writes CRLF on Windows, and ``git mktree`` then names an entry ``..\\r``."""
        return subprocess.run(['git', '-c', 'user.name=a', '-c', 'user.email=a@example.com', *args], cwd=root, input=given.encode(),
                              check=True, capture_output=True, timeout=60).stdout.decode().strip()
    git('init', '-q')
    (root / 'pkg').mkdir()
    (root / 'pkg' / 'a.py').write_text('def a():\n    return 1\n', encoding='utf-8')
    git('add', '.')
    git('commit', '-qm', 'good')
    blob = git('hash-object', '-w', '--stdin', given='x = 1\n')
    inner = git('mktree', given=f'100644 blob {blob}\tOUTSIDE.py\n')

    def commit(name, kind='file'):
        entry = f'040000 tree {inner}' if kind == 'folder' else f'100644 blob {blob}'
        return git('commit-tree', git('mktree', given=f"{git('ls-tree', 'HEAD')}\n{entry}\t{name}\n"), '-m', 'odd')
    return SimpleNamespace(root=root, temp=temp, commit=commit, good=git('rev-parse', 'HEAD'))


@pytest.fixture
def odd_repo(forge):
    return forge.root, forge.temp, forge.commit('..', 'folder'), forge.commit('..'), forge.good


@pytest.mark.parametrize('subpath', ['.', 'pkg'])
@pytest.mark.parametrize('which', [0, 1], ids=['folder', 'file'])
def test_an_entry_named_dot_dot_is_refused_and_writes_nothing_outside(odd_repo, which, subpath):
    from reveal.diff.architecture_diff import materialize_ref
    import pygit2
    root, temp, *odd, good = odd_repo
    repo = pygit2.Repository(str(root))
    with materialize_ref(repo, good, subpath) as exported:  # control
        assert list(exported.rglob('a.py'))
    if which == 0 and subpath == 'pkg':
        with materialize_ref(repo, odd[0], subpath) as exported:  # the odd folder is outside what is exported
            assert list(exported.rglob('a.py')) and not (temp / 'OUTSIDE.py').exists()
        return
    with pytest.raises(errors.AnalysisFailedError, match=r"'\.\.'"):
        with materialize_ref(repo, odd[which], subpath):
            pass
    assert list(temp.iterdir()) == []


REFUSED_BY_THE_FILESYSTEM = 'n' * 300  # past the 255 of every filesystem reveal runs on


@pytest.mark.parametrize('kind', ['file', 'folder'])
def test_a_name_the_filesystem_refuses_is_a_failed_analysis(forge, kind):
    import pygit2
    from reveal.diff.architecture_diff import materialize_ref
    repo = pygit2.Repository(str(forge.root))
    with materialize_ref(repo, forge.commit('plain.py', kind), '.') as exported:  # control
        assert (exported / 'plain.py').exists()
    with pytest.raises(errors.AnalysisFailedError, match=REFUSED_BY_THE_FILESYSTEM) as failed:
        with materialize_ref(repo, forge.commit(REFUSED_BY_THE_FILESYSTEM, kind), '.'):
            pass
    assert 'reveal-archdiff' not in str(failed.value) and list(forge.temp.iterdir()) == []


def test_the_command_names_the_entry_and_not_the_export_folder(forge):
    (forge.root / 'pkg' / 'a.py').write_text('def b():\n    return 2\n', encoding='utf-8')

    def overview(ref):
        return subprocess.run([sys.executable, '-m', 'reveal', 'overview', '.', '--against', ref], cwd=forge.root, capture_output=True,
                              encoding='utf-8', timeout=120, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    assert overview(forge.good).returncode == 0  # control
    failed = overview(forge.commit(REFUSED_BY_THE_FILESYSTEM))
    assert (failed.returncode, failed.stdout) == (3, '')
    assert REFUSED_BY_THE_FILESYSTEM in failed.stderr and 'reveal-archdiff' not in failed.stderr


def exportable(monkeypatch, platform, name):
    """Whether an entry of that name is written on that platform (``os.name``)."""
    from reveal.diff import architecture_diff as diff
    monkeypatch.setattr(diff, 'os', SimpleNamespace(name=platform))
    try:
        return diff._exportable(SimpleNamespace(name=name)) == name
    except errors.AnalysisFailedError as error:
        assert repr(name) in str(error)
        return False


@pytest.mark.parametrize('platform', ['posix', 'nt'])
@pytest.mark.parametrize('name', ['', '.', '..', 'a/b', '../a'])
def test_a_name_that_leaves_its_folder_is_refused_everywhere(monkeypatch, platform, name):
    assert not exportable(monkeypatch, platform, name)


@pytest.mark.parametrize('platform', ['posix', 'nt'])
@pytest.mark.parametrize('name', [
    'a.py', '.a', '..a', '...a', ' a', 'a b.py', 'a..b', 'caf\u00e9.py', 'console.py', 'auxiliary', 'nul_.py', 'com.py', 'com10', 'lpt', 'a.con'])
def test_an_ordinary_name_is_written_everywhere(monkeypatch, platform, name):
    assert exportable(monkeypatch, platform, name)


@pytest.mark.parametrize('name', [
    '..\\a', 'C:a', 'a:stream',
    '.. ', '.. .', '. ', '...', '....', ' ', 'a.', 'a ', 'a. .',
    '..\r', 'a\n', 'a\x01', 'a\x1f', 'a?', 'a*', 'a<', 'a>', 'a"', 'a|',
    'nul', 'NUL.txt', 'aux.py', 'Con', 'prn .c', 'CONIN$', 'conout$', 'com1', 'COM\u00b9.c', 'lpt0', 'LPT9.tar.gz'])
def test_a_name_windows_reads_as_another_is_refused_there_only(monkeypatch, name):
    assert exportable(monkeypatch, 'posix', name)
    assert not exportable(monkeypatch, 'nt', name)


@pytest.mark.parametrize('kind', ['file', 'folder'])
@pytest.mark.parametrize('name', ['.. ', '...', 'nul'])
def test_a_tree_that_windows_would_misread_exports_nothing_there(forge, monkeypatch, name, kind):
    import pygit2
    from reveal.diff import architecture_diff as diff
    repo, ref = pygit2.Repository(str(forge.root)), forge.commit(name, kind)
    if os.name != 'nt':  # control: an ordinary name here
        with diff.materialize_ref(repo, ref, '.') as exported:
            assert (exported / name).exists()
    monkeypatch.setattr(diff, 'os', SimpleNamespace(name='nt'))
    with pytest.raises(errors.AnalysisFailedError, match=re.escape(repr(name))):
        with diff.materialize_ref(repo, ref, '.'):
            pass
    assert list(forge.temp.iterdir()) == []


MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
PARTS = {
    'xl/workbook.xml': f'<workbook {MAIN}><sheets/><definedNames><definedName name="N">A1</definedName></definedNames></workbook>',
    'xl/connections.xml': f'<connections {MAIN}><connection id="1" name="c1" type="5"/></connections>',
    'xl/pivotCache/pivotCacheDefinition1.xml': '<d><cacheHierarchies><cacheHierarchy uniqueName="[T].[C]"/></cacheHierarchies></d>',
}


def workbook(path, padded=None):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, text in PARTS.items():
            archive.writestr(name, text + (' ' * 40_000 if name == padded else ''))
    return str(path)


@pytest.mark.parametrize('part, view', [
    ('xl/workbook.xml', {'names': 'list'}), ('xl/connections.xml', {'connections': 'list'}),
    ('xl/pivotCache/pivotCacheDefinition1.xml', {'powerpivot': 'tables'}),
])
def test_every_view_reads_its_part_under_the_limit(tmp_path, monkeypatch, part, view):
    monkeypatch.setattr(office, 'MAX_XML_PART_SIZE', 20_000)

    def answer(path):
        query = '&'.join(f'{key}={value}' for key, value in view.items())
        return str(XlsxAdapter(path, query).get_structure())
    assert 'too large' not in answer(workbook(tmp_path / 'small.xlsx'))
    assert 'too large' in answer(workbook(tmp_path / 'big.xlsx', part))


def test_a_stream_inside_a_part_is_unpacked_under_the_limit(monkeypatch):
    def packed(data):
        stream = zlib.compressobj(9, zlib.DEFLATED, -15)
        return stream.compress(data) + stream.flush()
    monkeypatch.setattr(office, 'MAX_XML_PART_SIZE', 1000)
    assert office.inflate_part(packed(b'a' * 1000), 'x') == b'a' * 1000
    with pytest.raises(office.OversizedPart):
        office.inflate_part(packed(b'a' * 1001), 'x')
    with pytest.raises(zlib.error):
        office.inflate_part(packed(b'abc' * 50)[:-4], 'x')


def test_no_reader_opens_a_part_past_the_guard():
    from pathlib import Path
    import reveal
    package = Path(reveal.__file__).parent
    for name in ('adapters/xlsx.py', *(f'analyzers/office/{path.name}' for path in (package / 'analyzers/office').glob('*.py'))):
        text = (package / name).read_text(encoding='utf-8')
        assert text.count('zf.read(') + text.count('archive.read(') == (name == 'analyzers/office/base.py'), name
