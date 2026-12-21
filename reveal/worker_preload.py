"""What a fork server imports before it forks a pool worker (BACK-1876).

Python 3.14 starts pool workers from a fork server on Linux, and each of them imported reveal, its rules and its
grammar package again: about 0.7 s of a 3.8 s ``check``. The server imports this module once instead. Imports only:
nothing here may read the environment, the config or a user's files, which a worker reads for the request it serves
(``logging_setup.worker_bootstrap``).
"""

import importlib
import pkgutil

import tree_sitter_language_pack  # noqa: F401  # boundary-ok: tree-sitter-import -- loaded for the workers to inherit, never called here

import reveal.adapters.imports  # noqa: F401
import reveal.analyzers.imports  # noqa: F401
import reveal.cli.file_checker  # noqa: F401
import reveal.rules

for _module in pkgutil.walk_packages(reveal.rules.__path__, 'reveal.rules.'):
    importlib.import_module(_module.name)
