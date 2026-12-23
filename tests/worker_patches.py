"""Patches that reach a pool's workers under every start method (BACK-1719).

``monkeypatch.setattr`` in the test process reaches a worker only when it is forked from it. conftest's
``patch_workers`` fixture patches this process and has every worker of every reveal pool apply the same patch
before its first job. A patch is an owner (``'package.module'`` or ``'package.module:Class'``), an attribute and a
picklable factory called with the real attribute: a module-level function, or a ``functools.partial`` of one.
"""

import importlib
import json
import os
from pathlib import Path

APPLIED = ()  # what this process already has: a forked worker inherits the patches with it


def owner_of(spec):
    module, _, attribute = spec.partition(':')
    owner = importlib.import_module(module)
    return getattr(owner, attribute) if attribute else owner


def bootstrap(patches, initializer, initargs):
    """A worker's initializer: the patches it did not inherit, then reveal's own."""
    for spec, name, factory in patches:
        if (spec, name) not in APPLIED:
            owner = owner_of(spec)
            setattr(owner, name, factory(getattr(owner, name)))
    initializer(*initargs)


def dies_on(real, victim):
    """Ends the process on the file named *victim*, as an OOM kill does; the file is the first argument."""
    def patched(file_path, *args, **kwargs):
        if Path(file_path).name == victim:
            os._exit(1)
        return real(file_path, *args, **kwargs)
    return patched


def logs_calls(real, log):
    """Appends ``{"pid", "args"}`` to this process's own file beside *log* on every call.

    One file per process: Windows appends by seeking to the end and then writing, so two workers sharing a file
    overwrite each other's rows (BACK-1719)."""
    def patched(*args, **kwargs):
        with open(f'{log}.{os.getpid()}.calls', 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'pid': os.getpid(), 'args': [str(arg) for arg in args]}) + '\n')
        return real(*args, **kwargs)
    return patched


def logged(log):
    """The rows ``logs_calls`` wrote, each process's in call order."""
    path = Path(log)
    return [json.loads(line) for part in sorted(path.parent.glob(f'{path.name}.*.calls'))
            for line in part.read_text(encoding='utf-8').splitlines()]
