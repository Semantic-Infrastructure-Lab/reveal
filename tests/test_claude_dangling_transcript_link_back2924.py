"""BACK-2924: a JSONL-named symlink whose target is gone is not a transcript, so it is not a failed one.

A TIA session directory holds ``conversation.jsonl``, a link into ``~/.claude/projects``; while a session starts,
or after its transcript is removed, the link dangles. Each dangling link counted as a failed catalog entry, so
every ``claude://sessions`` answer over such a base exited 3 whatever was asked. The catalog now counts them in
``dangling_links`` (named in ``count_rule``), outside the candidates; a regular file that cannot be read stays a
failure.
"""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_in
from reveal.api import query
from test_claude_source_evidence_back2617 import transcript  # noqa: F401  (fixture)


def _link(link: Path, target: Path) -> Path:
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:  # Windows without the symlink privilege
        pytest.skip(f'cannot create a symlink here: {type(exc).__name__}')
    return link


def _catalog(answer):
    return answer['meta']['session_catalog']


def test_dangling_link_is_counted_apart_not_failed(transcript):  # noqa: F811
    baseline = _catalog(query('claude://sessions'))
    _link(transcript.parent / 'conversation.jsonl', transcript.parent / 'gone.jsonl')
    answer = query('claude://sessions')
    assert not answer.get('error')
    proof = _catalog(answer)
    assert (proof['candidate_entries'], proof['analyzed_entries'], proof['failed_entries'], proof['dangling_links']) == (
        baseline['candidate_entries'], baseline['analyzed_entries'], 0, 1)
    assert proof['failures'] == []
    assert 'dangling_links' in proof['count_rule']
    assert not any(w['code'] == 'analysis_incomplete' for w in answer['meta'].get('warnings', []))


def test_search_over_a_dangling_link_exits_0(transcript):  # noqa: F811
    _link(transcript.parent / 'conversation.jsonl', transcript.parent / 'gone.jsonl')
    result = _run_reveal_in(transcript.parent, 'claude://sessions', '--match', 'zzqx-absent-term', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert _catalog(json.loads(result.stdout))['dangling_links'] == 1


def test_live_link_is_a_session(transcript):  # noqa: F811
    baseline = _catalog(query('claude://sessions'))
    _link(transcript.parent / 'conversation.jsonl', transcript)
    proof = _catalog(query('claude://sessions'))
    assert (proof['analyzed_entries'], proof['failed_entries'], proof['dangling_links']) == (
        baseline['analyzed_entries'] + 1, 0, 0)


def test_vanished_regular_file_is_still_a_failure(transcript, monkeypatch):  # noqa: F811
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path == transcript and kwargs.get('follow_symlinks', True):  # lstat() still sees a regular file
            raise FileNotFoundError(2, 'No such file or directory', str(path))
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', stat)
    answer = query('claude://sessions')
    proof = _catalog(answer)
    assert (proof['failed_entries'], proof['dangling_links']) == (1, 0)
    assert any(w['code'] == 'analysis_incomplete' for w in answer['meta']['warnings'])
