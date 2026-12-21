"""BACK-3068: the scan's package model answers an importer's build scope once per directory.

Resolution asked for it once per import statement, re-resolving the directory and re-climbing to the
manifest each time: a third of `imports` on Guava. The answers themselves are BACK-2552's tests.
"""
import os
import pickle

import pytest

from reveal.analyzers.imports.packages import BuildScope, PackageModel, PackageUnit

pytestmark = pytest.mark.component


@pytest.fixture
def modules(tmp_path):
    """Two build modules, ``app`` depending on ``lib``, each declaring p/T.java."""
    root = tmp_path.resolve()
    for name in ('app', 'lib'):
        (root / name / 'p').mkdir(parents=True)
        (root / name / 'p' / 'T.java').write_text('package p; class T {}\n', encoding='utf-8')
    lib = PackageUnit(root / 'lib' / 'pom.xml', 'lib')
    app = PackageUnit(root / 'app' / 'pom.xml', 'app', local_dependencies=(('lib', lib.manifest),))
    return root, PackageModel((app, lib), (root / 'app', root / 'lib'))


def test_a_directory_is_climbed_once(modules, monkeypatch):
    root, model = modules
    climbed = []
    real = PackageModel.unit_for
    monkeypatch.setattr(PackageModel, 'unit_for', lambda self, d: climbed.append(d) or real(self, d))
    expected = (frozenset({root / 'app' / 'pom.xml'}), frozenset({root / 'lib' / 'pom.xml'}))
    matches = [root / 'app' / 'p' / 'T.java', root / 'lib' / 'p' / 'T.java']
    for _ in range(5):
        scope = BuildScope(model, model.layers_for(root / 'app' / 'p'))
        assert scope.layers == expected
        assert scope.pick(matches) == matches[0]
    assert len(climbed) == 3  # the importer's directory, and one per candidate file


def test_a_directory_outside_every_unit_is_remembered_as_that(modules, tmp_path, monkeypatch):
    _root, model = modules
    outside = tmp_path / 'none'
    outside.mkdir()
    climbed = []
    real = PackageModel.unit_for
    monkeypatch.setattr(PackageModel, 'unit_for', lambda self, d: climbed.append(d) or real(self, d))
    assert [model.layers_for(outside) for _ in range(3)] == [()] * 3
    assert [model.manifest_of(outside / 'X.java') for _ in range(3)] == [None] * 3
    assert len(climbed) == 2


@pytest.mark.skipif(os.name == 'nt', reason='symlinks need a privilege on Windows')
def test_a_linked_file_belongs_where_it_points(modules):
    root, model = modules
    link = root / 'app' / 'p' / 'Linked.java'
    link.symlink_to(root / 'lib' / 'p' / 'T.java')
    assert model.manifest_of(link) == root / 'lib' / 'pom.xml'


def test_what_the_model_remembers_is_not_part_of_its_identity(modules):
    root, model = modules
    fresh = pickle.loads(pickle.dumps(model))
    model.layers_for(root / 'app' / 'p')
    assert model == fresh and hash(model) == hash(fresh)
