"""Tests for BACK-2568: Java/Kotlin/Scala extractors record the simple name an import binds."""
from pathlib import Path

from reveal.adapters.calls.index import find_callers
from reveal.analyzers.imports.bindings import _origins
from reveal.analyzers.imports.generic import JavaImportExtractor, KotlinImportExtractor, ScalaImportExtractor
from reveal.analyzers.imports.unused import binds_reliably, bound_names, should_skip_import


def _write(root: Path, files: dict) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    return root


def test_java_imports_record_simple_name_and_skip_wildcards(tmp_path):
    src = tmp_path / 'App.java'
    src.write_text(
        'package com.example;\n'
        'import java.util.Optional;\n'
        'import static com.example.Util.helper;\n'
        'import java.util.*;\n'
        'class App {}\n',
        encoding='utf-8',
    )
    stmts = JavaImportExtractor().extract_imports(src)
    by_mod = {s.module_name: s for s in stmts}

    opt = by_mod['java.util.Optional']
    assert opt.imported_names == ['Optional']
    assert bound_names(opt) == ['Optional']
    assert binds_reliably(opt) is True
    assert _origins(opt) == {'Optional': 'java.util.Optional'}
    assert should_skip_import(opt) is True  # extract_symbols not implemented yet

    helper = by_mod['com.example.Util.helper']
    assert helper.imported_names == ['helper']
    assert bound_names(helper) == ['helper']
    assert binds_reliably(helper) is True

    star = by_mod['java.util.*']
    assert star.imported_names == []
    assert binds_reliably(star) is False


def test_kotlin_imports_record_simple_name_and_alias(tmp_path):
    src = tmp_path / 'App.kt'
    src.write_text(
        'package com.example\n'
        'import java.util.Optional\n'
        'import com.example.Foo as MyFoo\n'
        'import kotlin.collections.*\n'
        'fun main() {}\n',
        encoding='utf-8',
    )
    stmts = KotlinImportExtractor().extract_imports(src)
    by_mod = {s.module_name: s for s in stmts}

    opt = by_mod['java.util.Optional']
    assert opt.imported_names == ['Optional']
    assert bound_names(opt) == ['Optional']
    assert binds_reliably(opt) is True

    aliased = by_mod['com.example.Foo']
    assert aliased.imported_names == ['Foo as MyFoo']
    assert bound_names(aliased) == ['MyFoo']
    assert _origins(aliased) == {'MyFoo': 'com.example.Foo'}
    assert binds_reliably(aliased) is True

    star = by_mod['kotlin.collections.*']
    assert star.imported_names == []
    assert binds_reliably(star) is False


def test_scala_selector_imports_record_simple_name_alias_and_skip_wildcard(tmp_path):
    src = tmp_path / 'App.scala'
    src.write_text(
        'package com.example\n'
        'import scala.util.{Try, Success => Ok, _}\n'
        'object App {}\n',
        encoding='utf-8',
    )
    stmts = ScalaImportExtractor().extract_imports(src)
    by_mod = {s.module_name: s for s in stmts}

    t = by_mod['scala.util.Try']
    assert t.imported_names == ['Try']
    assert bound_names(t) == ['Try']
    assert binds_reliably(t) is True

    s = by_mod['scala.util.Success']
    assert s.imported_names == ['Success as Ok']
    assert bound_names(s) == ['Ok']
    assert _origins(s) == {'Ok': 'scala.util.Success'}
    assert binds_reliably(s) is True

    w = by_mod['scala.util._']
    assert w.imported_names == []
    assert binds_reliably(w) is False


def test_java_external_optional_empty_is_not_attributed_to_project_empty(tmp_path):
    """BACK-2568 end-to-end: Optional.empty() from 'import java.util.Optional' is classified
    external rather than matching a project-defined empty() method."""
    _write(tmp_path, {
        'src/com/example/Box.java': (
            'package com.example;\n'
            'public class Box {\n'
            '    public static Box empty() { return new Box(); }\n'
            '}\n'
        ),
        'src/com/example/UseExternal.java': (
            'package com.example;\n'
            'import java.util.Optional;\n'
            'public class UseExternal {\n'
            '    Object run() { return Optional.empty(); }\n'
            '}\n'
        ),
        'src/com/example/UseLocal.java': (
            'package com.example;\n'
            'public class UseLocal {\n'
            '    Box run() { return Box.empty(); }\n'
            '}\n'
        ),
    })
    res = find_callers(str(tmp_path), 'empty')
    callers = {Path(r['file']).name for lvl in res['levels'] for r in lvl['callers']}
    assert 'UseLocal.java' in callers
    assert 'UseExternal.java' not in callers
