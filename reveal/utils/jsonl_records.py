"""One measured JSONL reader with explicit value and recovery policies, and the byte scan that may skip it."""
from reveal.utils.path_utils import to_posix
import json
import re
from pathlib import Path
from typing import Callable, Iterable, NamedTuple, TextIO

from .causes import failure_message
from .parallel import grep_files, pool_worker_count


_SKIP = object()

# The receipt decision of a transcript never read because a byte scan proved a required term absent.
SOURCE_ABSENT = 'source-absent'

# --- Byte scan before a decoded read (BACK-2918) ---------------------------------------------------
# Parsing every record is the cost of a cross-transcript search; most files lack a rare term. A raw byte
# scan may skip a file only when it is a superset of the decoded matcher. The matchers this serves read
# (a) decoded JSON string values, (b) several of them joined by single spaces, and (c) a value rendered by
# json.dumps(ensure_ascii=False) with default separators, all lowercased, or under re.IGNORECASE for whole
# words. The rules below keep that superset:
#   - A term is tested as its whitespace-free pieces, because (b) can make a phrase out of two values.
#   - A piece holding a quote, backslash or control character is not tested: JSON escapes those.
#   - A piece that could lie wholly in (c)'s text outside string literals (numbers, true/false/null,
#     NaN/Infinity, brackets, commas, colons) is not tested: Python's number spelling differs from the
#     writer's (1e-07 against 1e-7). A digit followed by '-' or ':', or two dots, cannot occur there.
#   - A piece holding a Greek sigma is not tested: str.lower() picks its final form from context.
#   - Whole words compare under re.IGNORECASE, which also equates U+0130/U+0131 with 'i', U+212A with
#     'k' and U+017F with 's': only ASCII pieces are tested, and a file holding one of those is read.
#   - A file whose bytes hold an escape json.dumps would spell differently, or that hides a testable
#     character (\/, \u other than the control characters dumps also escapes as \u), is read.
_STRUCTURAL_PUNCTUATION = frozenset('{}[],:.+-0123456789')
_JSON_LITERALS = ('true', 'false', 'null', 'nan', 'infinity')  # lowercased; 'e' of an exponent is within them
_STRING_ONLY_SHAPES = re.compile(r'\d-|\d:|\.[^.]*\.')
_IGNORECASE_EXTRAS = ('İ', 'ı', 'K', 'ſ')
_DUMPS_SPELLED_U_ESCAPES = frozenset(b'%04x' % c for c in range(0x20)) - {b'0008', b'0009', b'000a', b'000c', b'000d'}


class ByteScan(NamedTuple):
    """The files a byte scan could not rule out (``candidates``, unreadable ones included) and the files a
    dead pool worker kept from it (``lost``); every other scanned file lacks a required term."""
    candidates: frozenset
    lost: frozenset


def byte_scan_pieces(terms: Iterable[str], *, whole_word: bool = False) -> tuple[str, ...]:
    """The lowercased pieces of *terms* a raw byte scan may require; empty when none qualifies."""
    pieces: dict[str, None] = {}
    for term in terms:
        for piece in term.lower().split():
            if _testable_piece(piece, whole_word):
                pieces[piece] = None
    return tuple(pieces)


def _testable_piece(piece: str, whole_word: bool) -> bool:
    if any(c in '"\\' or c < ' ' or c == '\x7f' for c in piece) or 'σ' in piece or 'ς' in piece:
        return False
    if whole_word and not piece.isascii():
        return False
    return not _possibly_structural(piece)


def _possibly_structural(piece: str) -> bool:
    """Whether *piece* could lie wholly in json.dumps text outside string literals: only punctuation, digits
    and letter runs that are parts of a literal or exponent, in no shape a number forbids (over-approximate)."""
    if _STRING_ONLY_SHAPES.search(piece) or not set(re.sub('[a-z]', '', piece)) <= _STRUCTURAL_PUNCTUATION:
        return False
    return all(any(run in literal for literal in _JSON_LITERALS) for run in re.findall('[a-z]+', piece))


def _starts_escape(data: bytes, at: int) -> bool:
    run = 0
    while at - run > 0 and data[at - run - 1] == 0x5c:
        run += 1
    return run % 2 == 0


def json_spelling_differs(data: bytes) -> bool:
    """True when raw JSONL *data* holds an escape a byte scan cannot see through (rules above)."""
    for escape in (b'\\u', b'\\/'):
        at = data.find(escape)
        while at >= 0:
            if _starts_escape(data, at) and (escape == b'\\/' or data[at + 2:at + 6].lower() not in _DUMPS_SPELLED_U_ESCAPES):
                return True
            at = data.find(escape, at + 2)
    return False


def json_spelling_or_case_fold_differs(data: bytes) -> bool:
    """``json_spelling_differs``, or the file holds a character re.IGNORECASE equates with an ASCII letter."""
    return any(c.encode('utf-8') in data for c in _IGNORECASE_EXTRAS) or json_spelling_differs(data)


def scan_transcripts(paths: list[Path], terms: Iterable[str], *, whole_word: bool = False,
                     workers: int = 8) -> ByteScan | None:
    """Byte-scan *paths* in parallel for every testable piece of *terms*; None when no piece qualifies,
    so the caller reads every file. Valid only for matchers of the shape described above."""
    pieces = byte_scan_pieces(terms, whole_word=whole_word)
    if not pieces:
        return None
    inconclusive: Callable[[bytes], bool] = json_spelling_or_case_fold_differs if whole_word else json_spelling_differs
    found = grep_files(paths, pieces, workers=pool_worker_count(workers), inconclusive=inconclusive,
                       stop_when_found=True)
    unreadable = {Path(failure.path) for failure in found.unreadable if failure.path is not None}  # _scan_one names each
    return ByteScan(frozenset(Path(p) for p in found) | unreadable, frozenset(Path(p) for p in found.lost))


def read_required(path: Path, scan: ByteScan | None, reads_out: list | None, lost_out: list | None = None,
                  *, replace_decode: bool = False) -> bool:
    """True when *path* must be read. Otherwise its receipt joins *reads_out* without reading: a file the
    scan ruled out is ``source-absent``; a file a dead worker kept from the scan is ``interrupted``, with
    the loss as its failure, and joins *lost_out*."""
    if scan is None or path in scan.candidates:
        return True
    reader = TranscriptRecords(path, replace_decode=replace_decode)
    if path in scan.lost:
        reader.failures.append({'phase': 'read', 'cause': 'BrokenProcessPool',
                                'message': 'a byte-scan pool worker died before this file was scanned'})
        if lost_out is not None:
            lost_out.append(path)
    else:
        reader.decision = SOURCE_ABSENT
    if reads_out is not None:
        reads_out.append(reader)
    return False


def valid_record_proof(proof):
    if not isinstance(proof, dict):
        return False
    keys = ('candidate_records', 'analyzed_records', 'failed_records')
    if not all(type(proof.get(key)) is int and proof[key] >= 0 for key in keys):
        return False
    if proof['candidate_records'] != proof['analyzed_records'] + proof['failed_records']:
        return False
    line = proof.get('first_failed_line')
    return (type(line) is int and line > 0) if proof['failed_records'] else line is None


class TranscriptRecords:
    def __init__(self, path: Path, *, replace_decode: bool = False,
                 opener: Callable[..., TextIO] | None = None,
                 objects_only: bool = True, keep_invalid: bool = False):
        self.path, self.replace_decode = path, replace_decode
        self.opener = opener
        self.objects_only, self.keep_invalid = objects_only, keep_invalid
        self.opened = False
        self.candidates = self.analyzed = self.failed = self.recovered = 0
        self.first_failed: int | None = None
        self.failures: list[dict[str, str]] = []
        self.decision = 'interrupted'

    def _record(self, line, number):
        self.candidates += 1
        repaired = line.encode('utf-8', errors='surrogateescape').decode('utf-8', errors='replace')
        if repaired != line:
            self.recovered += 1
        try:
            record = json.loads(repaired)
            valid = not self.objects_only or isinstance(record, dict)
        except json.JSONDecodeError:
            record, valid = None, False
        if valid:
            self.analyzed += 1
            return record
        self.failed += 1
        self.first_failed = self.first_failed or number
        return {'raw': repaired.strip()} if self.keep_invalid else _SKIP

    def records(self):
        errors = 'surrogateescape' if self.replace_decode else 'strict'
        try:
            handle = (self.opener(self.path, encoding='utf-8', errors=errors) if self.opener is not None
                      else open(self.path, encoding='utf-8', errors=errors))
            with handle:
                self.opened = True
                for number, line in enumerate(handle, 1):
                    if line.strip():
                        record = self._record(line, number)
                        if record is not _SKIP:
                            yield record
            self.decision = 'exhausted'
        except (OSError, UnicodeDecodeError) as exc:
            self.failures.append({'phase': 'read', 'cause': type(exc).__name__, 'message': failure_message(exc)})
            raise

    def record_proof(self):
        return {'candidate_records': self.candidates, 'analyzed_records': self.analyzed,
                'failed_records': self.failed, 'first_failed_line': self.first_failed}

    def receipt(self):
        return {**self.record_proof(), 'source': to_posix(self.path), 'decision': self.decision,
                'recovered_records': self.recovered, 'failures': list(self.failures)}
