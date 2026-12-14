"""BACK-2918: claude:// cross-session search and file tracking byte-scan transcripts before decoding them.

The scan may skip a session only when the decoded matcher could not have found the term there. Each
case below writes a transcript whose raw JSON spells the matched text differently (escapes, joined
values, json.dumps renderings, case folds) and requires the answer with the scan to equal the answer
that reads every session. The broken-variant controls show the battery fails a scan that drops a rule.
"""
import json
import re
from pathlib import Path

import pytest

from reveal.adapters.claude import content as claude_content
from reveal.adapters.claude.analysis import search as claude_search
from reveal.adapters.claude.handlers import sessions as handlers
from reveal.utils import jsonl_records, parallel
from reveal.utils.jsonl_records import SOURCE_ABSENT, byte_scan_pieces, json_spelling_differs
from reveal.utils.results import AnalysisCompleteness

from test_pool_lost_files_back1726 import _BreaksOnSubmit


def _code_points():
    return (chr(c) for c in range(0x80, 0x110000) if not 0xD800 <= c < 0xE000)


def test_lowers_to_ascii_table_is_every_such_code_point():
    assert set(parallel._LOWERS_TO_ASCII) == {c for c in _code_points() if any(ord(x) < 128 for x in c.lower())}


def test_ignorecase_extras_table_is_every_such_code_point():
    letter = re.compile('[a-z]', re.IGNORECASE)
    assert set(jsonl_records._IGNORECASE_EXTRAS) == {c for c in _code_points() if letter.fullmatch(c)}


@pytest.mark.parametrize('text', ['plain ascii', 'İSTANBUL kelvin', '\u212aELVIN', 'ΟΣ ΣΟΦΟΣ', 'Straße',
                                  'ﬁle ǅ', 'caf\u00e9 \u212a İ', '日本語 test'])
@pytest.mark.parametrize('needle', [b'kelvin', b'istanbul', b'i', b'k', b'test', b'stra', b'file'])
def test_ascii_fast_path_decides_like_unicode_lowercase(text, needle):
    data = text.encode('utf-8')
    assert (needle in parallel._lowered(data, True)) == (needle in data.decode('utf-8').lower().encode('utf-8'))


@pytest.mark.parametrize('block', [1, 7, 64, 1 << 18])
def test_line_blocks_decide_like_the_whole_file(tmp_path, monkeypatch, block):
    """Blocks smaller than a line, a CRLF pair or a UTF-8 character still give the whole file's answer."""
    monkeypatch.setattr(parallel, '_LINE_BLOCK', block)
    path = tmp_path / 'f.jsonl'
    lines = ['plain line', 'café Kelvin', 'x' * 300 + ' needle', 'crlf\r', 'ΟΣ end', 'İ last']
    path.write_bytes('\r\n'.join(lines).encode('utf-8') + b'\r')
    with open(path, 'rb') as handle:
        assert b''.join(parallel._line_blocks(handle)) == path.read_bytes()
    for needles in [(b'needle',), (b'kelvin',), ('café'.encode(),), (b'crlf\n',), (b'absent',),
                    (b'plain', b'end'), ('οσ'.encode(),), (b'last\n',)]:
        assert parallel._scan_one((path, needles, None, True)) == parallel._scan_one((path, needles)), needles


def test_stopping_early_leaves_later_undecodable_bytes_to_the_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(parallel, '_LINE_BLOCK', 4)
    path = tmp_path / 'f.jsonl'
    path.write_bytes(b'needle here\n\xff\xfe\n')
    assert parallel._scan_one((path, (b'needle',), None, True)) == path
    assert isinstance(parallel._scan_one((path, (b'needle',))), parallel.PathFailure)


@pytest.mark.parametrize('term,whole,expected', [
    ('rob collie', False, ('rob', 'collie')),
    ('Rob  COLLIE', False, ('rob', 'collie')),
    ('say "hi" now', False, ('say', 'now')),
    ('C:\\work', False, ()),
    ('tab\there', False, ('tab', 'here')),
    ('esc\x1bape', False, ()),
    ('true false null nan infinity -infinity', False, ()),
    ('1e-07 [1, 2] 0.5', False, ()),
    ('2026-12-01 12:30 0.135.0', False, ('2026-12-01', '12:30', '0.135.0')),
    ('test list files use', False, ('test', 'list', 'files', 'use')),
    ('οσ σοφος', False, ()),
    ('café', False, ('café',)),
    ('café naive', True, ('naive',)),
])
def test_byte_scan_pieces(term, whole, expected):
    assert byte_scan_pieces([term], whole_word=whole) == expected


@pytest.mark.parametrize('raw,differs', [
    (b'"caf\\u00e9"', True), (b'"\\u001b[0m"', False), (b'"a\\\\u00e9"', False), (b'"a\\\\\\u00e9"', True),
    (b'"src\\/x"', True), (b'"src\\\\/x"', False), (b'"x\\u000afoo"', True), (b'"x\\nfoo"', False),
    (b'"\\u212aelvin"', True), (b'"\\u0041"', True), (b'"\\u001F"', False),
])
def test_json_spelling_differs(raw, differs):
    assert json_spelling_differs(raw) is differs


def _record(content, *, role='assistant', sidecar=None):
    record = {'type': role, 'timestamp': '2026-12-10T12:00:00Z', 'message': {'role': role, 'content': content}}
    if sidecar is not None:
        record['toolUseResult'] = sidecar
    return json.dumps(record, ensure_ascii=False)


# name -> raw JSONL text; each one defeats a byte scan that drops one of the rules
_TRANSCRIPTS = {
    'joined': _record([{'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls', 'description': 'list files'}}]),
    'quoted': _record('say "hi" now'),
    'escaped_e': _record('menu at the café').replace('café', 'caf\\u00e9'),
    'kelvin_escaped': _record('temperature in \u212aelvin').replace('\u212a', '\\u212a'),
    'kelvin_raw': _record('temperature in \u212aelvin'),
    'long_s': _record('the ſun rose'),
    'dotted_i': _record('İstanbul trip'),
    'slash_escaped': _record('edit src/needle.py').replace('src/needle', 'src\\/needle'),
    'newline_u': _record([{'type': 'text', 'text': 'x'}], sidecar={'a': 'x\nfoo'}).replace('x\\nfoo', 'x\\u000afoo'),
    'sidecar_number': _record([{'type': 'text', 'text': 'x'}], sidecar={'ratio': 1e-07}).replace('1e-07', '1e-7'),
    'result_object': _record([{'type': 'tool_result', 'content': {'status': 'Done quickly'}}], role='user'),
    'crlf': _record('windows line endings here') + '\r\n' + _record('second record'),
    'plain': _record('nothing interesting'),
}
_TERMS = [
    (['ls list'], False), (['hi" now'], False), (['café'], False), (['kelvin'], False), (['sun'], True),
    (['istanbul'], True), (['src/needle'], False), (['nfoo'], False), (['1e-07'], False),
    (['done quickly'], False), (['"status": "done'], False), (['line endings'], False), (['qzvxjk'], False),
    (['interesting', 'nothing'], False), (['rob collie'], True),
]


def _corpus(tmp_path, copies=1):
    sessions = []
    for name, text in _TRANSCRIPTS.items():
        for n in range(copies):
            path = tmp_path / f'{name}-{n}.jsonl'
            path.write_bytes((text + '\n').encode('utf-8'))
            sessions.append({'path': str(path), 'session': path.stem, 'modified': '2026-12-10T12:00:00'})
    return sessions


def _search(sessions, terms, whole):
    reads = []
    rows = claude_search.search_sessions_for_term(sessions, terms, whole_word=whole, reads_out=reads)
    return sorted((r['session'], r['message_index'], r['excerpt']) for r in rows), reads


def _answers(tmp_path, monkeypatch, workers):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', str(workers))
    sessions = _corpus(tmp_path, copies=1 if workers == 1 else 2)
    scanned = {tuple(t): _search(sessions, t, w) for t, w in _TERMS}
    with monkeypatch.context() as m:
        m.setattr(claude_search, 'scan_transcripts', lambda *a, **k: None)  # noqa: V036 parent-side: decides which files are read; no worker reads the patch
        read_all = {tuple(t): _search(sessions, t, w)[0] for t, w in _TERMS}
    return scanned, read_all


@pytest.mark.parametrize('workers', [1, 2])
def test_scan_answers_equal_reading_every_session(tmp_path, monkeypatch, workers):
    scanned, read_all = _answers(tmp_path, monkeypatch, workers)
    for (terms, whole) in _TERMS:
        rows, reads = scanned[tuple(terms)]
        assert rows == read_all[tuple(terms)], (terms, whole)
    hits = {tuple(t): len(read_all[tuple(t)]) for t, _ in _TERMS}
    assert all(hits[t] for t in hits if t not in (('qzvxjk',), ('rob collie',))), hits
    # positive control: the scan really ruled sessions out, and only with the source-absent decision
    decisions = [r.decision for r in scanned[('qzvxjk',)][1]]
    assert decisions and set(decisions) <= {SOURCE_ABSENT, 'exhausted'} and SOURCE_ABSENT in decisions


@pytest.mark.parametrize('broken,lost_case', [
    (lambda terms, whole_word=False: tuple(t.lower() for t in terms), ('ls list',)),
    (None, ('café',)),
])
def test_broken_variant_controls_fail_the_battery(tmp_path, monkeypatch, broken, lost_case):
    """Whole-phrase needles miss a phrase made of two joined values; ignoring escapes misses café."""
    if broken is not None:
        monkeypatch.setattr(jsonl_records, 'byte_scan_pieces', broken)
    else:
        monkeypatch.setattr(jsonl_records, 'json_spelling_differs', lambda data: False)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    sessions = _corpus(tmp_path)
    rows, _ = _search(sessions, list(lost_case), False)
    assert rows == []


def test_search_receipts_keep_a_complete_valid_proof(tmp_path):
    project = tmp_path / 'proj'
    project.mkdir()
    for n in range(10):
        (project / f's{n}.jsonl').write_text(_record('the needle' if n == 3 else 'hay') + '\n', encoding='utf-8')
    result = handlers.search_sessions(tmp_path, {'search': 'needle'})
    proof = result['meta']['session_content']
    assert result['match_count'] == 1 and claude_content._content_proof_error(proof) is None
    assert proof['decisions'][SOURCE_ABSENT] == 9  # counted, not listed: none is degraded (BACK-2927)
    assert proof['degraded_sessions'] == 0 and not result['meta']['warnings']
    facts = claude_content.content_execution_facts(result)
    assert facts.completeness == AnalysisCompleteness.COMPLETE


def test_a_source_absent_receipt_that_consumed_records_is_invalid():
    source = {'candidate_records': 1, 'analyzed_records': 1, 'failed_records': 0, 'first_failed_line': None,
              'source': 's.jsonl', 'decision': SOURCE_ABSENT, 'recovered_records': 0, 'failures': []}
    assert not claude_content._valid_source(source)
    assert claude_content._valid_source({**source, 'candidate_records': 0, 'analyzed_records': 0})


def test_serial_setting_never_starts_a_pool(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')

    def refuse(*a, **k):
        raise AssertionError('REVEAL_MAX_WORKERS=1 must scan serially')
    monkeypatch.setattr(parallel, 'ProcessPoolExecutor', refuse)
    rows, _ = _search(_corpus(tmp_path), ['interesting'], False)
    assert len(rows) == 1


def test_file_tracking_scan_answers_equal_reading_every_session(tmp_path, monkeypatch):
    project = tmp_path / 'proj'
    project.mkdir()
    reads = [{'type': 'tool_use', 'name': 'Read', 'input': {'file_path': '/w/src/needle.py'}}]
    (project / 'plain.jsonl').write_text(_record(reads) + '\n', encoding='utf-8')
    (project / 'escaped.jsonl').write_text(_record(reads).replace('src/needle', 'src\\/needle') + '\n', encoding='utf-8')
    for n in range(8):
        (project / f'other{n}.jsonl').write_text(_record('hay') + '\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    scanned = handlers.track_file_sessions(tmp_path, 'files/src/needle.py', {})
    monkeypatch.setattr(handlers, 'scan_transcripts', lambda *a, **k: None)  # noqa: V036 parent-side: decides which files are read; no worker reads the patch
    read_all = handlers.track_file_sessions(tmp_path, 'files/src/needle.py', {})
    assert scanned['sessions'] == read_all['sessions'] and scanned['match_count'] == 2
    assert scanned['meta']['session_content']['decisions'][SOURCE_ABSENT] == 8  # counted, not listed (BACK-2927)


def test_a_dead_scan_worker_is_disclosed_not_a_silent_miss(tmp_path, monkeypatch):
    project = tmp_path / 'proj'
    project.mkdir()
    for n in range(10):
        (project / f's{n}.jsonl').write_text(_record('the needle') + '\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    monkeypatch.setattr(parallel, 'ProcessPoolExecutor', _BreaksOnSubmit)
    result = handlers.search_sessions(tmp_path, {'search': 'needle'})
    proof = result['meta']['session_content']
    lost = [s for s in proof['sources'] if s['failures'] and s['failures'][0]['cause'] == 'BrokenProcessPool']
    assert len(lost) == 9 and result['match_count'] == 1
    assert {w['type'] for w in result['meta']['warnings']} >= {'worker_lost', 'analysis_incomplete'}
    assert claude_content.content_execution_facts(result).completeness == AnalysisCompleteness.INCOMPLETE
