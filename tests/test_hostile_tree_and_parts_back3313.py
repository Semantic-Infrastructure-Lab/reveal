"""A git tree cannot write outside its export folder (BACK-3313), nor a workbook part unpack without limit (BACK-3314)."""
import subprocess
import tempfile
import zipfile
import zlib

import pytest

from reveal import errors
from reveal.adapters.xlsx import XlsxAdapter
from reveal.analyzers.office import base as office


@pytest.fixture
def odd_repo(tmp_path, monkeypatch):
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

    def commit(*entries):
        tree = git('mktree', given=git('ls-tree', 'HEAD') + '\n' + ''.join(entries))
        return git('commit-tree', tree, '-m', 'odd')
    return root, temp, commit(f'040000 tree {inner}\t..\n'), commit(f'100644 blob {blob}\t..\n'), git('rev-parse', 'HEAD')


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
