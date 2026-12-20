"""BACK-1844: TS/JS decorator-argument calls have one owner: a class decorator's belong to <module>,
a method decorator's to the method (the Python precedent, BACK-2782)."""
from reveal import api

SOURCE = '''function helper() {}
function dec(x: any) { return (c: any) => c }

@dec(helper())
class D {
  @dec(helper())
  m() {}
}
'''


def _callers(tmp_path):
    (tmp_path / 't.ts').write_text(SOURCE, encoding='utf-8')
    result = api.query('calls', str(tmp_path), callers='helper')
    return {row['caller']: row['call_lines'] for level in result['levels'] for row in level['callers']}


def test_class_decorator_call_is_module_owned(tmp_path):
    assert _callers(tmp_path)['<module>'] == [4]


def test_method_decorator_call_is_method_owned(tmp_path):
    assert _callers(tmp_path)['m'] == [6]
