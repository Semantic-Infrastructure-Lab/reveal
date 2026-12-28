"""What a check over an nginx config answers when some or all of what it had to check was not there (BACK-3307)."""
import glob
from pathlib import Path
from typing import Any, Dict, Optional


def nothing_to_check(path: str, domain_info: Dict[str, Any], result_type: str) -> Optional[Dict[str, Any]]:
    """The failed answer of a config that named no certificate to check: none is not a pass (BACK-3307). 2 when no
    file is there, 3 when one is and was not read or holds no TLS server that could be."""
    skipped = domain_info.get('files_skipped') or []
    missing = not glob.glob(path) if '*' in path else not Path(path).exists()
    if missing:
        error = f'No nginx config found: {path}'
    elif not domain_info['files_processed']:
        error = 'No nginx config could be read (' + '; '.join(f"{s['file']}: {s['error']}" for s in skipped) + ')'
    elif not domain_info['domains']:
        error = f'No TLS server with a server_name was found in {path}, so no certificate was checked'
    else:
        return None
    return {'type': result_type, 'source': path, 'status': 'failure', 'error': error, 'domains_checked': 0,
            'exit_code': 2 if missing else 3, **({'files_skipped': skipped} if skipped else {})}


def with_skipped(answer: Dict[str, Any], domain_info: Dict[str, Any]) -> Dict[str, Any]:
    """*answer* with the configs that could not be read: their domains were not checked, so it is no pass (exit 3)."""
    skipped = domain_info.get('files_skipped')
    if not skipped:
        return answer
    if answer['status'] == 'pass':
        answer = {**answer, 'status': 'warning'}
    return {**answer, 'files_skipped': skipped, 'exit_code': answer['exit_code'] if answer['exit_code'] >= 2 else 3}
