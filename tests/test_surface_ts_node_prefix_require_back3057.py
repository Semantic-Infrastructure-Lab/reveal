"""TypeScript/JS surface sees `node:`-prefixed imports and require()-loaded modules (BACK-3057)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli

SRC = ("import http from 'node:http';\nimport https from 'https';\nconst axios = require('axios');\n"
       "const pg = require('pg');\nconst local = require('./local');\n")


@pytest.mark.parametrize('name', ['a.ts', 'a.js'])
def test_prefixed_and_required_modules_are_found(tmp_path, name):
    (tmp_path / name).write_text(SRC, encoding='utf-8')
    out = subprocess.run([sys.executable, '-m', 'reveal', 'surface', '.', '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=tmp_path, timeout=120)
    surfaces = json.loads(out.stdout)['surfaces']
    assert sorted((r['name'], r['line']) for r in surfaces['network']) == [('axios', 3), ('http', 1), ('https', 2)]
    assert [(r['name'], r['line']) for r in surfaces['db']] == [('pg', 4)]
