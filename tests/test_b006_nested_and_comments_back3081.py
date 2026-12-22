"""BACK-3081, BACK-3085: one table of handler shapes for every catch-clause language B006 reads.

A comment, line or block, explains the silence; a throw inside a function the handler only defines does not
end it. Each language names its own node kinds for both, so each shape runs in every language."""
import pytest

from reveal.rules.bugs.B006 import B006

# language -> (file, whole program around a handler body, a throw, functions that only define one)
LANGUAGES = {
    'java': ('A.java', 'class A {{ void f() {{ try {{ g(); }} catch (Exception e) {{ {} }} }} }}', 'throw e;',
             ['class L {{ void k() {{ {} }} }}', 'Runnable r = () -> {{ {} }};',
              'Runnable r = new Runnable() {{ public void run() {{ {} }} }};']),
    'csharp': ('a.cs', 'class A {{ void F() {{ try {{ G(); }} catch (Exception e) {{ {} }} }} }}', 'throw e;',
               ['void L() {{ {} }}', 'Action c = () => {{ {} }};', 'Action d = delegate {{ {} }};']),
    'javascript': ('a.js', 'function f() {{ try {{ g(); }} catch (e) {{ {} }} }}', 'throw e;',
                   ['function l() {{ {} }}', 'const c = () => {{ {} }};', 'class K {{ z() {{ {} }} }}']),
    'typescript': ('a.ts', 'function f() {{ try {{ g(); }} catch (e) {{ {} }} }}', 'throw e;',
                   ['function l() {{ {} }}', 'const c = () => {{ {} }};', 'class K {{ z() {{ {} }} }}']),
    'php': ('a.php', '<?php function f() {{ try {{ g(); }} catch (Exception $e) {{ {} }} }}', 'throw $e;',
            ['function l() {{ {} }}', '$c = function () {{ {} }};', '$k = new class {{ function z() {{ {} }} }};']),
    'kotlin': ('a.kt', 'fun f() {{ try {{ g() }} catch (e: Exception) {{ {} }} }}', 'throw e',
               ['fun l() {{ {} }}', 'class K {{ fun z() {{ {} }} }}',
                'val o = object : R {{ override fun r() {{ {} }} }}']),
    'swift': ('a.swift', 'func f() {{ do {{ try g() }} catch {{ {} }} }}', 'throw error',
              ['func l() throws {{ {} }}', 'class K {{ func z() throws {{ {} }} }}']),
    'cpp': ('a.cpp', 'void f() {{ try {{ g(); }} catch (...) {{ {} }} }}', 'throw;',
            ['auto c = [] {{ {} }};', 'struct S {{ void z() {{ {} }} }};']),
}
CASES = [(lang, i) for lang, row in LANGUAGES.items() for i in range(len(row[3]))]


def findings(lang, body):
    path, program, *_ = LANGUAGES[lang]
    return len(B006().check(path, None, program.format(body)))


@pytest.mark.parametrize('lang', LANGUAGES)
def test_silence_is_reported_and_a_throw_or_a_comment_is_not(lang):
    quiet = {'php': '$x = 1;', 'kotlin': 'val x = 1', 'swift': 'let x = 1'}.get(lang, 'x = 1;')
    assert findings(lang, quiet) == 1
    assert findings(lang, LANGUAGES[lang][2]) == 0
    assert findings(lang, '/* best effort: a miss is fine */ ' + quiet) == 0
    assert findings(lang, '\n// best effort: a miss is fine\n' + quiet + '\n') == 0


@pytest.mark.parametrize('lang,index', CASES)
def test_a_throw_in_a_function_the_handler_only_defines_does_not_count(lang, index):
    _, _, throw, nested = LANGUAGES[lang]
    assert findings(lang, nested[index].format(throw)) == 1


def test_a_scope_function_lambda_still_runs_in_the_handler():
    assert findings('kotlin', 'e.let { throw it }') == 0
    assert findings('swift', 'DispatchQueue.main.async { print(error) }') == 0


def test_every_catch_language_has_a_row():
    from reveal.registry import language_for_extension  # the table cannot silently miss a new port
    from pathlib import Path
    covered = {language_for_extension(Path(row[0]).suffix) for row in LANGUAGES.values()}
    assert set(B006._CATCH_LANGUAGES) - covered <= {'tsx'}
