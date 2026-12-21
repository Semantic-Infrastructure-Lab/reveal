"""surface sees MQTT, Room and SQLDelight clients (BACK-1419): each answered "No external surfaces detected"."""
import pytest

from reveal.adapters.surface import SurfaceAdapter

pytestmark = pytest.mark.component


def _names(tmp_path, filename, source, category):
    (tmp_path / filename).write_text(source, encoding='utf-8')
    return [entry['name'] for entry in SurfaceAdapter(str(tmp_path)).get_structure()['surfaces'].get(category, [])]


@pytest.mark.parametrize('filename,source,category', [
    ('a.py', 'import paho.mqtt.client as mqtt\n', 'network'),
    ('a.py', 'from paho.mqtt.client import MQTTMessage\n', 'network'),
    ('A.kt', 'package a\nimport app.cash.sqldelight.db.SqlDriver\nclass A(val d: SqlDriver)\n', 'db'),
    ('A.kt', 'package a\nimport com.squareup.sqldelight.db.SqlDriver\nclass A(val d: SqlDriver)\n', 'db'),
    ('A.kt', 'package a\nimport androidx.room.Dao\n@Dao interface A\n', 'db'),
    ('A.java', 'package a;\nimport androidx.room.Dao;\n@Dao interface A {}\n', 'db'),
])
def test_client_import_is_a_surface(tmp_path, filename, source, category):
    assert len(_names(tmp_path, filename, source, category)) == 1


@pytest.mark.parametrize('filename,source,category', [
    ('a.py', 'import pahoehoe\n', 'network'),
    ('A.kt', 'package a\nimport androidx.roomy.Thing\nclass A\n', 'db'),
])
def test_control_a_longer_name_is_not_the_library(tmp_path, filename, source, category):
    assert _names(tmp_path, filename, source, category) == []
