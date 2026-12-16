"""``package_table`` and ``local_package_names``: what ``reveal imports PATH --external`` counts as external (BACK-2939).

Moved from the removed ``reveal deps`` command's tests: the classification lives in ``analyzers/imports/classify.py``
(BACK-1054) and the imports adapter's ``--external`` view reads it.
"""
import unittest
from pathlib import Path

import pytest

from reveal.analyzers.imports.classify import local_package_names as _local_package_names, package_table

pytestmark = pytest.mark.component


def _make_import(module, is_relative=False, names=None, line=1, resolved=None):
    return {
        'file': '/project/src/mod.py',
        'line': line,
        'module': module,
        'names': names or [],
        'type': 'from_import' if names else 'import',
        'is_relative': is_relative,
        'alias': None,
        'resolved': resolved,
    }


class TestLocalPackageNames(unittest.TestCase):

    def test_includes_directory_name(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            result = _local_package_names(Path(tmp))
            self.assertIn(Path(tmp).name, result)

    def test_includes_subdirectory_with_init(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / 'mypackage'
            pkg.mkdir()
            (pkg / '__init__.py').touch()
            result = _local_package_names(Path(tmp))
            self.assertIn('mypackage', result)

    def test_excludes_subdirectory_without_init(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'notapackage').mkdir()
            result = _local_package_names(Path(tmp))
            self.assertNotIn('notapackage', result)


class TestPackageTable(unittest.TestCase):

    def _files(self, imports_by_file):
        return imports_by_file

    def test_counts_total_imports(self):
        files = {
            '/proj/a.py': [_make_import('os'), _make_import('yaml')],
            '/proj/b.py': [_make_import('sys')],
        }
        result = package_table(files, Path('/proj'))
        self.assertEqual(result['total_imports'], 3)

    def test_counts_total_files(self):
        files = {
            '/proj/a.py': [_make_import('os')],
            '/proj/b.py': [],
        }
        result = package_table(files, Path('/proj'))
        self.assertEqual(result['total_files'], 2)

    def test_stdlib_not_in_external(self):
        files = {'/proj/a.py': [_make_import('os'), _make_import('sys')]}
        result = package_table(files, Path('/proj'))
        ext_names = [p for p, _ in result['external_packages']]
        self.assertNotIn('os', ext_names)
        self.assertNotIn('sys', ext_names)

    def test_third_party_in_external(self):
        files = {'/proj/a.py': [_make_import('requests'), _make_import('yaml')]}
        result = package_table(files, Path('/proj'))
        ext_names = [p for p, _ in result['external_packages']]
        self.assertIn('requests', ext_names)
        self.assertIn('yaml', ext_names)

    def test_relative_imports_counted(self):
        files = {'/proj/a.py': [_make_import('.utils', is_relative=True)]}
        result = package_table(files, Path('/proj'))
        self.assertEqual(result['relative_count'], 1)

    def test_self_imports_treated_as_internal(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / 'myapp'
            pkg.mkdir()
            (pkg / '__init__.py').touch()
            # Import of 'myapp' from outside should be treated as local
            files = {'/other/x.py': [_make_import('myapp')]}
            result = package_table(files, Path(tmp))
            ext_names = [p for p, _ in result['external_packages']]
            self.assertNotIn('myapp', ext_names)

    def test_top_importers_sorted_by_count(self):
        files = {
            '/proj/heavy.py': [_make_import('os'), _make_import('sys'), _make_import('yaml')],
            '/proj/light.py': [_make_import('os')],
        }
        result = package_table(files, Path('/proj'))
        self.assertEqual(result['top_importers'][0]['count'], 3)

    def test_top_importers_relative_when_base_path_is_unresolved(self):
        """BACK-1194: deps:// shared overview.py's expanduser()-without-
        resolve() bug -- a relative base_path (e.g. deps://. from inside
        the project dir) left the comparison lexical-only, so an already-
        absolute file path (typical of a separate file-walk subsystem)
        raised ValueError on relative_to() and leaked straight through."""
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "sub").mkdir()
            abs_file = str((tmp / "sub" / "heavy.py").resolve())
            files = {abs_file: [_make_import('os')]}
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                result = package_table(files, Path("."))
            finally:
                os.chdir(old_cwd)
        self.assertEqual(result['top_importers'][0]['file'], 'sub/heavy.py')

    def test_external_packages_sorted_by_usage(self):
        files = {
            '/proj/a.py': [_make_import('requests'), _make_import('requests'), _make_import('yaml')],
        }
        result = package_table(files, Path('/proj'))
        packages = result['external_packages']
        self.assertEqual(packages[0][0], 'requests')
        self.assertEqual(packages[0][1], 2)

    # BACK-1193: deps:// applied a Python-only classifier to every language.
    def test_resolved_import_treated_as_internal(self):
        # imports:// resolved this to a real in-tree file (e.g. Ruby
        # `require "s3_helper"` -> lib/s3_helper.rb) -- must not land in
        # external_packages just because it isn't syntactically relative.
        files = {'/proj/a.rb': [_make_import('s3_helper', resolved='/proj/lib/s3_helper.rb')]}
        result = package_table(files, Path('/proj'))
        ext_names = [p for p, _ in result['external_packages']]
        self.assertNotIn('s3_helper', ext_names)
        self.assertEqual(result['relative_count'], 1)

    # BACK-1236: deps://'s summary counters used to re-derive their own bucket
    # from the raw module name, ignoring imports://'s own (BACK-1234-fixed)
    # 'classification' field -- so a namespace-declared-but-unresolved Java
    # import still landed in external_packages even after BACK-1234 shipped.
    def test_namespace_upgraded_import_not_counted_as_external(self):
        imp = _make_import('com.example.util.OtherThing')
        imp['classification'] = 'intra_project'  # BACK-1234 upgrade, not resolved
        files = {'/proj/Main.java': [imp]}
        result = package_table(files, Path('/proj'))
        ext_names = [p for p, _ in result['external_packages']]
        self.assertNotIn('com', ext_names)  # classify_module's top-level-segment key
        self.assertEqual(result['relative_count'], 1)

    def test_non_python_stdlib_name_collision_not_counted_as_stdlib(self):
        # Ruby's stdlib 'socket'/'digest' collide with Python's stdlib list by
        # name only -- must not be reported as stdlib for a non-Python file
        # (no Ruby stdlib list exists, so "unresolved" is the honest answer).
        files = {'/proj/a.rb': [_make_import('socket'), _make_import('digest')]}
        result = package_table(files, Path('/proj'))
        stdlib_names = [p for p, _ in result['stdlib_packages']]
        ext_names = [p for p, _ in result['external_packages']]
        self.assertEqual(stdlib_names, [])
        self.assertIn('socket', ext_names)
        self.assertIn('digest', ext_names)

    def test_python_stdlib_still_classified_for_python_files(self):
        # The gate gained in BACK-1193 is per-file-language, not a regression
        # for Python itself.
        files = {'/proj/a.py': [_make_import('socket')]}
        result = package_table(files, Path('/proj'))
        stdlib_names = [p for p, _ in result['stdlib_packages']]
        self.assertIn('socket', stdlib_names)

    def test_dart_stdlib_prefix_classified_without_a_list(self):
        # BACK-1193 addendum: 'dart:' is a syntactic marker, not a name that
        # could collide -- Dart is the one other language deps:// classifies
        # as stdlib, with no per-language stdlib list needed.
        files = {'/proj/a.dart': [_make_import('dart:async'), _make_import('package:flutter/material')]}
        result = package_table(files, Path('/proj'))
        stdlib_names = [p for p, _ in result['stdlib_packages']]
        ext_names = [p for p, _ in result['external_packages']]
        self.assertIn('dart:async', stdlib_names)
        self.assertIn('package:flutter/material', ext_names)
