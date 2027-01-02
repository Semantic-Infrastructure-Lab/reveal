"""A file outline's JSON names its file with forward slashes on every OS (BACK-3585).

``reveal --stdin --format json`` puts ``file`` on every row so a list's rows can be told apart, and the printed jq line
``"\\(.file):\\(.line) ..."`` reads it. It was ``str(path)``: ``src\\app.py`` on Windows for a list that said
``src/app.py``, so the same command printed another path there. Found by the first Windows run of the batch.
"""

from pathlib import PureWindowsPath

from reveal.display.structure import structure_document, typed_structure_document
from reveal.registry import get_analyzer


def _document(tmp_path, typed=False):
    source = tmp_path / 'app.py'
    source.write_text('def big():\n    return 1\n', encoding='utf-8')
    analyzer = get_analyzer(str(source))(str(source))
    structure = analyzer.get_structure()
    analyzer.path = PureWindowsPath('src\\app.py')  # what Path('src/app.py') is on Windows
    return (typed_structure_document if typed else structure_document)(analyzer, structure)


def test_the_document_names_the_file_with_forward_slashes(tmp_path):
    assert _document(tmp_path)['file'] == 'src/app.py'


def test_every_row_names_the_file_with_forward_slashes(tmp_path):
    rows = _document(tmp_path)['structure']['functions']
    assert [row['name'] for row in rows] == ['big']  # the control: the outline was read
    assert [row['file'] for row in rows] == ['src/app.py']


def test_the_typed_document_names_the_file_with_forward_slashes(tmp_path):
    assert _document(tmp_path, typed=True)['file'] == 'src/app.py'
