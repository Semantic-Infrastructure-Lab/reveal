"""Trace's canonical binding preserves evidence across both public spellings.

Both spellings are refused (subcommand:trace, scheme:trace; ``reveal calls PATH --callees FUNC --depth N --detail full``
replaces them). The direct TraceAdapter binding test runs neither.
"""

import pytest


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'app.py').write_text(
        'def main():\n    helper()\n    external_api()\n\ndef helper():\n    return 1\n\ndef true():\n    return 2\n', encoding='utf-8')
    return root


# depth takes the shared integer grammar (whole_number, depth_param): a whole float such as 2.0 binds as 2 on a direct
# typed call, as limit does; 1.5, a bool and an out-of-range value are refused (BACK-2793).
@pytest.mark.parametrize('values,field', [
    ({'root': 'main', 'depth': True}, 'depth'), ({'root': 'main', 'depth': 1.5}, 'depth'),
    ({'root': 'main', 'depth': 0}, 'depth'),
    ({'root': True}, 'from'), ({'root': []}, 'from'), ({'root': '   '}, 'from'),
])
def test_direct_typed_binding_rejects_nonscalar_or_nonwhole_values(project, values, field):
    from reveal.adapters.trace import TraceAdapter
    assert TraceAdapter(str(project), params={'root': 'main', 'depth': 2}).get_structure()['root'] == 'main'
    with pytest.raises(ValueError, match=field):
        TraceAdapter(str(project), params=values)
