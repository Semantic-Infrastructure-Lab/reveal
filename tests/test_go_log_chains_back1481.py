"""BACK-1481: a Go fluent log chain is a log write at its last call, not at the call that builds the logger.

``logger.V(2).Info(...)`` was listed as ``logger.V(2)`` because nav names a chained call by its last ``.name``
and lost the receiver; ``klog.FromContext(ctx)``, which writes nothing, gave a function the ``log`` kind.
"""

import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.ast.nav_effects import classify_call

pytestmark = pytest.mark.component

SOURCE = '''package main

func writes(ctx context.Context) {
	logger := klog.FromContext(ctx)
	logger.V(2).Info("hi")
	klog.V(4).Infof("x")
	log.WithFields(f).WithError(err).Warn("w")
	klog.Info("plain")
	resp.Body().Close()
}

func acquires(ctx context.Context) logr.Logger {
	if klog.V(5).Enabled() {
		return klog.LoggerWithName(klog.FromContext(ctx), "n")
	}
	return klog.FromContext(ctx).WithValues("k", 1)
}
'''


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'a.go'
    path.write_text(SOURCE, encoding='utf-8')
    return path


def _effects(path, name):
    out = _run_reveal_direct(str(path), name, '--view', 'effects', '--format', 'json')
    assert out.returncode == 0, out.stderr
    return [e for e in json.loads(out.stdout)['findings'] if e['kind']]


def test_the_write_is_the_chained_call(source):
    rows = [(e['line'], e['kind'], e.get('chain_root'), e['callee']) for e in _effects(source, 'writes')]
    assert rows == [(5, 'log', 'logger.V', '.Info'), (6, 'log', 'klog.V', '.Infof'),
                    (7, 'log', 'log.WithFields', '.Warn'), (8, 'log', None, 'klog.Info')]


def test_text_names_the_whole_chain(source):
    text = _run_reveal_direct(str(source), 'writes', '--view', 'effects').stdout
    assert 'logger.V(...).Info("hi")' in text and 'FromContext' not in text


def test_acquiring_a_logger_or_testing_a_level_writes_nothing(source):
    assert _effects(source, 'acquires') == []


def test_only_go_reads_these_names_as_builders():
    assert classify_call('logger.V', 'go') is None
    assert classify_call('logger.with', 'python') == 'log'
    assert classify_call('logger.Info', 'go') == 'log'
