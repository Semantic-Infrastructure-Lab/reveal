"""B006 in C#, Kotlin, PHP, Swift and C++: a handler that hands the exception on is not silent (BACK-1698).

Java, JavaScript and Python knew this (BACK-1430, BACK-1835); these five flagged ``return wrap(e)``,
``Result.failure(e)`` and ``ExceptionUtils.LogException(e)`` like an empty catch. The policy is shared, so each
language is tested on both sides of it: what discloses the failure, and what only looks as if it did.
"""
import pytest

from reveal.rules.bugs.B006 import B006

pytestmark = pytest.mark.component

WRAP = {
    'cs': 'class A {{ async Task<object> F() {{ try {{ G(); }} catch (Exception e) {{ {} }} return null; }} }}\n',
    'kt': 'fun f(): Any? {{ try {{ g() }} catch (e: Exception) {{ {} }}\n return null }}\n',
    'php': '<?php\nfunction f() {{ try {{ g(); }} catch (Exception $e) {{ {} }} }}\n',
    'swift': 'func f() -> Any? {{\n do {{ try g() }} catch {{ {} }}\n return nil }}\n',
    'cpp': 'int f() {{ try {{ g(); }} catch (const std::exception& e) {{ {} }} return 0; }}\n',
}

FORWARDS = [
    # C#
    ('cs', 'return Wrap(e);'), ('cs', 'ExceptionUtils.LogException(e);'), ('cs', 'await Report(e);'),
    ('cs', 'return new Failure(e);'), ('cs', 'return e;'), ('cs', 'tcs.TrySetException(e);'),
    ('cs', 'Show($"failed: {e.Message}");'), ('cs', 'Show("failed: " + e.Message);'), ('cs', 'Assert.Equal("x", e.Message);'),
    ('cs', 'if (x) { OnError(e); }'), ('cs', 'Handler?.Invoke(e);'), ('cs', 'return (null, e);'),
    # Kotlin
    ('kt', 'return wrap(e)'), ('kt', 'Result.failure<Int>(e)'), ('kt', 'MediatorResult.Error(e)'),
    ('kt', 'listener.onError(cause = e)'), ('kt', 'show("failed: ${e.message}")'), ('kt', 'show("failed: $e")'),
    ('kt', 'if (x) { report(e) }'), ('kt', 'show(e.message ?: "unknown")'), ('kt', 'return e'),
    # PHP
    ('php', 'return wrap($e);'), ('php', '$this->report($e);'), ('php', 'Log::report($e->getMessage());'),
    ('php', 'return new WP_Error("x", $e->getMessage());'), ('php', 'return $e;'), ('php', 'return ["error" => $e];'),
    ('php', 'show("failed: {$e->getMessage()}");'), ('php', 'show("failed: " . $e->getMessage());'),
    ('php', '\\App\\report($e);'), ('php', '$this?->report($e);'),
    # Swift
    ('swift', 'return wrap(error)'), ('swift', 'self.logUnknownError(error)'), ('swift', 'XCTFail("\\(error)")'),
    ('swift', 'completion(.failure(error))'), ('swift', 'observer.send(error: error)'), ('swift', 'return error'),
    ('swift', 'XCTAssertEqual(String(describing: error), "x")'), ('swift', 'await report(error)'),
    # C++
    ('cpp', 'return wrap(e);'), ('cpp', 'report(e.what());'), ('cpp', 'ui->showMessage(e.what());'),
    ('cpp', 'app::report(std::string("x") + e.what());'), ('cpp', 'return new Failure(e);'),
]

SILENT = [
    ('cs', ''), ('cs', '_logger.LogDebug(e, "x");'), ('cs', '_logger.LogInformation(e, "x");'), ('cs', 'errors.Add(e);'),
    ('cs', 'return IsRetryable(e);'), ('cs', 'return e.Message == "x";'), ('cs', 'Report();'), ('cs', 'Log.Debug(e, "x");'),
    ('cs', 'return e.ToString();'), ('cs', 'Later(() => Report(e));'), ('cs', 'Show(e.Code == 4);'),
    ('kt', ''), ('kt', 'logger.d(e) { "x" }'), ('kt', 'logger.i(e) { "x" }'), ('kt', 'errors.add(e)'), ('kt', 'report()'),
    ('kt', 'isRetryable(e)'), ('kt', 'later { report(e) }'), ('kt', 'show(e is IOException)'), ('kt', 'return 0'),
    ('php', ''), ('php', '$this->logger->debug($e);'), ('php', '$errors[] = $e;'), ('php', 'report();'),
    ('php', 'return is_a($e, "X");'), ('php', '$x = function () use ($e) { report($e); };'), ('php', 'return false;'),
    ('php', 'report($other);'),
    ('swift', ''), ('swift', 'logger.debug("\\(error)")'), ('swift', 'errors.append(error)'), ('swift', 'report()'),
    ('swift', 'return nil'), ('swift', 'later { report(error) }'),
    ('cpp', ''), ('cpp', 'spdlog::debug(e.what());'), ('cpp', 'errors.push_back(e.what());'), ('cpp', 'cleanup();'),
    ('cpp', 'return strlen(e.what());'), ('cpp', 'later([&] { report(e); });'),
]


def _found(lang, body):
    return B006().check(f'a.{lang}', None, WRAP[lang].format(body))


@pytest.mark.parametrize('lang,body', FORWARDS)
def test_handing_the_exception_on_is_not_silent(lang, body):
    assert _found(lang, body) == []


@pytest.mark.parametrize('lang,body', SILENT)
def test_a_handler_that_tells_nobody_is_still_flagged(lang, body):
    assert len(_found(lang, body)) == 1


@pytest.mark.parametrize('lang,source,expected', [
    ('swift', 'func f() {\n do { try g() } catch let failure { report(failure) }\n}\n', 0),
    ('swift', 'func f() {\n do { try g() } catch let failure { report(error) }\n}\n', 1),
    ('cs', 'class A { void F() { try { G(); } catch (System.Exception ex) { Report(ex); } } }\n', 0),
    ('cs', 'class A { void F() { try { G(); } catch (Exception) { Report(Exception); } } }\n', 1),
    ('cs', 'class A { void F() { try { G(); } catch { Report(e); } } }\n', 1),
    ('cpp', 'void f() { try { g(); } catch (...) { report(e); } }\n', 1),
    ('cpp', 'void f() { try { g(); } catch (std::exception const *p) { report(p->what()); } }\n', 0),
    ('kt', 'fun f() = try { g() } catch (t: Throwable) { Result.failure(t) }\n', 0),
])
def test_the_caught_name_is_the_one_the_clause_binds(lang, source, expected):
    assert len(B006().check(f'a.{lang}', None, source)) == expected
