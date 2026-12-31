"""One small file for every registered extension, for tests that ask a rule of every file outline (BACK-3499)."""
import json
import tempfile
import zipfile

from reveal.registry import _ANALYZER_REGISTRY, fallback_languages
from test_ast_kind_words_back3521 import OFFICE, SAMPLES

_CELLS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
WORKBOOK = {
    'xl/workbook.xml': f'<workbook {_CELLS}><sheets><sheet name="Data" sheetId="1"/><sheet name="Two (2)" sheetId="2"/></sheets></workbook>',
    'xl/worksheets/sheet1.xml': (f'<worksheet {_CELLS}><dimension ref="A1:B2"/><sheetData><row r="1"><c r="A1"><v>1</v></c>'
                                 '<c r="B1"><f>A1</f><v>1</v></c></row><row r="2"><c r="A2"><v>3</v></c></row></sheetData></worksheet>'),
    'xl/worksheets/sheet2.xml': f'<worksheet {_CELLS}><sheetData/></worksheet>',
}
LOST_SHEET = {**WORKBOOK, 'xl/worksheets/sheet2.xml': '<broken'}
_SLIDES = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')
_ARCHIVES = {
    **{'.' + name.rpartition('.')[2]: parts for name, parts in OFFICE.items()},
    '.xlsx': WORKBOOK,
    '.pptx': {'ppt/presentation.xml': f'<p:presentation {_SLIDES}/>',
              'ppt/slides/slide1.xml': (f'<p:sld {_SLIDES}><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Hi</a:t></a:r></a:p>'
                                        '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')},
}
# The languages ``SAMPLES`` has no file for, by an extension of each.
_TEXTS = {
    '.html': '<html lang="en"><head><title>t</title></head><body><h1 id="a">x</h1><a href="b">l</a></body></html>\n',
    '.elm': 'module A exposing (..)\nf x = x\n', '.erl': '-module(a).\nf(X) -> X.\n', '.hs': 'module A where\nf x = x\n',
    '.ml': 'let f x = x\n', '.r': 'f <- function(x) x\n', '.v': 'module m; endmodule\n', '.tsv': 'a\tb\n1\t2\n',
    '.conf': SAMPLES['redis.conf'], 'dockerfile': SAMPLES['Dockerfile'],
    **{'.' + name.rpartition('.')[2]: text for name, text in SAMPLES.items() if name.startswith('a.')},
}

EXTENSIONS = sorted({*_ANALYZER_REGISTRY, *fallback_languages()})


def _reader(ext):
    """What says that two extensions hold the same language: the analyzer, or the fallback's grammar."""
    return _ANALYZER_REGISTRY.get(ext) or fallback_languages().get(ext)


def sample_text(ext):
    """The text of *ext*'s file: its own, or that of another extension its analyzer reads; None when there is none."""
    if ext in _TEXTS:
        return _TEXTS[ext]
    return next((text for other, text in _TEXTS.items() if _reader(other) == _reader(ext)), None)


def sample_name(ext):
    return 'Dockerfile' if ext == 'dockerfile' else f'sample{ext}'


def names_temp_path(document):
    """Whether *document* holds a path under the temp folder, as Windows spells it or with ``/``."""
    text = json.dumps(document).replace('\\\\', '/')
    return tempfile.gettempdir().replace('\\', '/') in text


def write_archive(path, parts):
    with zipfile.ZipFile(path, 'w') as archive:
        for part, text in parts.items():
            archive.writestr(part, text)


def write_samples(folder):
    """Write every extension's file into *folder*; returns the extensions this module has no file for."""
    missing = []
    for ext in EXTENSIONS:
        path = folder / sample_name(ext)
        if ext in _ARCHIVES:
            write_archive(path, _ARCHIVES[ext])
        elif sample_text(ext) is None:
            missing.append(ext)
        else:
            path.write_text(sample_text(ext), encoding='utf-8', newline='\n')
    return missing
