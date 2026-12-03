"""BACK-2782: a call in a function's decorator is the decorated function's alone, not also <module>'s."""
from reveal import api

SOURCE = '''def target(): pass
def deco(x): return lambda f: f

@deco(target())
def decorated():
    pass

@deco(target())
async def later():
    pass

@deco(target())
class Kept:
    pass

target()
'''


def _callers(tmp_path, name):
    (tmp_path / 'm.py').write_text(SOURCE, encoding='utf-8')
    result = api.query('calls', str(tmp_path), callers=name)
    return {row['caller']: row['call_lines'] for level in result['levels'] for row in level['callers']}


def test_one_owner_per_decorator_call(tmp_path):
    callers = _callers(tmp_path, 'target')
    assert callers['decorated'] == [4]
    assert callers['later'] == [8]
    assert callers['<module>'] == [12, 16]  # a class decorator and a plain module call stay the module's
