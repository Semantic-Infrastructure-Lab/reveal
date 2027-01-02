"""
Layer architecture configuration and validation.

This module provides support for defining and enforcing architectural layers
through .reveal.yaml configuration. Layers define which parts of the codebase
can import from which other parts, enabling architectural constraints to be
validated at CI time.

Example .reveal.yaml:
    architecture:
      layers:
        - name: "presentation"
          paths: ["src/routes/**", "src/api/**"]
          allow_imports: ["src/services", "src/models"]
          deny_imports: ["src/database"]

        - name: "services"
          paths: ["src/services/**"]
          allow_imports: ["src/repositories", "src/models"]
          deny_imports: ["src/routes", "src/api"]
"""

import os
import posixpath
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, List, Optional, Dict, Any, Tuple

from ...errors import ConfigValidationError
from ...utils.did_you_mean import did_you_mean
from ...utils.config_root import folder_asked_about
from ...utils.path_utils import resolve_project_root, to_posix

if TYPE_CHECKING:
    from ...config import ConfigSource, RevealConfig


class LayerConfigError(ConfigValidationError):
    """The architecture.layers configuration is unusable; the message names where. An invalid setting of a key the
    answer reads: exit 2 (COMMAND_MODEL "Configuration failures", BACK-2677, BACK-2681). Still a ValueError."""


_ARCHITECTURE_KEYS = ("layers",)
_LAYER_KEYS = ("name", "paths", "allow_imports", "deny_imports")


@lru_cache(maxsize=1024)
def _prefix(pattern: str) -> str:
    """The folder or file a layer pattern names, relative to the path asked about: ``./db``, ``db/`` and ``db/**`` are
    all ``db``, and ``**`` or ``.`` is the whole tree, ``''``. The one reading of paths, allow_imports and deny_imports."""
    text = pattern.replace("\\", "/").rstrip("/") or pattern
    if text == "**" or text.endswith("/**"):
        text = text[:-2]
    prefix = posixpath.normpath(text) if text else ""
    return "" if prefix == "." else prefix


def _covers(pattern: str, path: str, file: Path) -> bool:
    """Whether *pattern* names *path* (the spelling of *file* it is compared with), a folder above it, or the module the
    file holds: ``store`` is ``store.py``. A prefix ends at a path component, so ``api`` is not ``apiary/``."""
    prefix = _prefix(pattern)
    if not prefix:
        return not path.startswith("../")
    if path == prefix or path.startswith(prefix + "/"):
        return True
    return posixpath.splitext(path)[0] == prefix and not file.is_dir()


def _check_prefix(pattern: str, where: str, glob_chars: str) -> None:
    """Refuse a pattern that is no prefix: it would match nothing, and a deny rule that matches nothing reads as an
    architecture that passes (BACK-2989, BACK-3233)."""
    if not pattern:
        raise LayerConfigError(f"{where} is empty; write '.' for the whole tree")
    prefix = _prefix(pattern)
    if any(char in prefix for char in glob_chars):
        raise LayerConfigError(
            f"{where} {pattern!r} is a glob; layer paths are directory prefixes (src/app or src/app/**)"
        )
    if prefix.startswith("/"):
        raise LayerConfigError(f"{where} {pattern!r} is absolute; layer paths are relative to the path checked")


def _check_prefix_list(value: Any, where: str, allow_empty_hint: bool) -> None:
    """A layer's allow_imports/deny_imports must be a list of strings.

    A key written with no value (YAML null) is refused rather than read as absent or empty: for
    allow_imports those two mean opposite things.
    """
    if value is None:
        hint = " (write [] to forbid every import outside the layer, or remove the key)" if allow_empty_hint else ""
        raise LayerConfigError(f"{where} is empty{hint}")
    if not isinstance(value, list):
        raise LayerConfigError(f"{where} must be a list, got {type(value).__name__}")
    if not all(isinstance(item, str) for item in value):
        raise LayerConfigError(f"{where} must be a list of strings")
    for index, item in enumerate(value):
        # [ is literal here: Next.js names folders [id], and these lists always read it as written.
        _check_prefix(item, f"{where}[{index}]", "*?")


def _check_layer_identity(layer: Dict[str, Any], where: str) -> None:
    """A layer states its name and the paths it covers: without paths it matches no file and enforces nothing."""
    name = layer.get("name")
    if not isinstance(name, str) or not name:
        raise LayerConfigError(f"{where}.name must be a non-empty string")
    paths = layer.get("paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(item, str) and item for item in paths):
        raise LayerConfigError(f"{where}.paths must be a non-empty list of path patterns")
    for index, path in enumerate(paths):
        _check_prefix(path, f"{where}.paths[{index}]", "*?[")


def _reject_unknown_keys(mapping: Dict[str, Any], known: Tuple[str, ...], where: str) -> None:
    """Fail on a key the loader does not read: a rule that silently does not apply reads as a pass."""
    unknown = [key for key in mapping if key not in known]
    if not unknown:
        return
    parts = [f"'{key}'{did_you_mean(str(key), known)}" for key in unknown]
    raise LayerConfigError(f"{where} has unknown key(s) {', '.join(parts)}; known: {', '.join(known)}")


@dataclass
class LayerRule:
    """Defines architectural layer constraints."""

    name: str
    paths: List[str]  # Prefixes (see _prefix)
    # Prefixes allowed. None = no allow list; [] = an allow list that is empty, so the
    # layer may import nothing outside its own files. A layer's own files are always allowed.
    allow_imports: Optional[List[str]] = None
    deny_imports: List[str] = field(default_factory=list)  # Prefixes denied

    def matches_file(self, file_path: Path, project_root: Optional[Path] = None) -> bool:
        """Check if a file belongs to this layer.

        Args:
            file_path: Path to check
            project_root: Project root for normalizing paths

        Returns:
            True if file matches any of this layer's path patterns
        """
        # Normalize file path relative to project root if provided
        if project_root:
            try:
                file_relative = file_path.relative_to(project_root)
                file_str = to_posix(file_relative)
            except ValueError:
                # file_path is not under project_root
                return False
        else:
            file_str = str(file_path).replace("\\", "/")

        return any(_covers(pattern, file_str, file_path) for pattern in self.paths)

    def is_violation(self, from_file: Path, to_file: Path, project_root: Optional[Path] = None,
                     boundary: Optional[Path] = None) -> Tuple[bool, Optional[str]]:
        """Check if import violates layer boundary.

        Args:
            from_file: Source file doing the import
            to_file: Target file or directory being imported
            project_root: Project root for normalizing paths
            boundary: The project's folder, when it is wider than *project_root*: a target in it is judged too,
                spelled ``../lib/helper.py`` (BACK-3297)

        Returns:
            Tuple of (is_violation, reason). If no violation, reason is None.
        """
        if not self.matches_file(from_file, project_root):
            return False, None

        to_module = self._normalize_to_module(to_file, project_root, boundary)
        if to_module is None:
            return False, None

        # Check deny list first (explicit denials take precedence)
        for deny_pattern in self.deny_imports:
            if _covers(deny_pattern, to_module, to_file):
                return True, f"{self.name} layer cannot import from {deny_pattern}"

        # An allow list (even an empty one) restricts imports to the layer's own files plus
        # the listed prefixes
        if (self.allow_imports is not None and not self.matches_file(to_file, project_root)
                and not self._is_target_allowed(to_module, to_file)):
            if not self.allow_imports:
                return True, f"{self.name} layer cannot import from outside itself"
            allowed_str = ", ".join(self.allow_imports)
            return True, f"{self.name} layer can only import from itself and: {allowed_str}"

        return False, None

    def _normalize_to_module(self, to_file: Path, project_root: Optional[Path], boundary: Optional[Path] = None) -> Optional[str]:
        """Return *to_file* as the path prefixes are compared with, or None if outside the project."""
        if project_root:
            try:
                return to_posix(to_file.relative_to(project_root))
            except ValueError:
                if boundary is not None and to_file.is_relative_to(boundary):
                    return to_posix(os.path.relpath(to_file, project_root))
                return None
        return to_posix(to_file)

    def _is_target_allowed(self, to_module: str, to_file: Path) -> bool:
        """Return True if *to_module* matches at least one pattern in allow_imports."""
        return any(_covers(pattern, to_module, to_file) for pattern in self.allow_imports or [])


@dataclass
class LayerConfig:
    """Container for all layer rules."""

    layers: List[LayerRule]

    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any], source: str = ".reveal.yaml") -> "LayerConfig":
        """Load layer configuration from dictionary.

        Args:
            config_dict: Dictionary from .reveal.yaml
            source: Where the dictionary came from (the config file path), named in errors

        Raises:
            LayerConfigError: architecture or layers is not the expected shape, or a layer
                definition is not a mapping. A bad layer is never skipped: a rule that
                silently does not apply reads as an architecture that passes.

        Returns:
            LayerConfig instance

        Example:
            config = LayerConfig.from_dict({
                'architecture': {
                    'layers': [
                        {
                            'name': 'services',
                            'paths': ['src/services/**'],
                            'allow_imports': ['src/models'],
                            'deny_imports': ['src/api']
                        }
                    ]
                }
            })
        """
        layers = []

        if not isinstance(config_dict, dict):
            raise LayerConfigError(f"{source}: expected a mapping at the top level, got {type(config_dict).__name__}")

        # Navigate to architecture.layers
        arch = config_dict.get("architecture", {})
        if not isinstance(arch, dict):
            raise LayerConfigError(f"{source}: 'architecture' must be a mapping, got {type(arch).__name__}")
        _reject_unknown_keys(arch, _ARCHITECTURE_KEYS, f"{source}: architecture")
        layer_defs = arch.get("layers", [])
        if not isinstance(layer_defs, list):
            raise LayerConfigError(f"{source}: 'architecture.layers' must be a list, got {type(layer_defs).__name__}")

        for index, layer_def in enumerate(layer_defs):
            if not isinstance(layer_def, dict):
                raise LayerConfigError(
                    f"{source}: architecture.layers[{index}] must be a mapping, got {type(layer_def).__name__}"
                )
            where = f"{source}: architecture.layers[{index}]"
            _reject_unknown_keys(layer_def, _LAYER_KEYS, where)
            _check_layer_identity(layer_def, where)
            for key in ("allow_imports", "deny_imports"):
                if key in layer_def:
                    _check_prefix_list(layer_def[key], f"{where}.{key}", allow_empty_hint=key == "allow_imports")
            if "allow_imports" not in layer_def and not layer_def.get("deny_imports"):
                raise LayerConfigError(
                    f"{where} sets neither allow_imports nor a non-empty deny_imports, so it enforces "
                    "nothing (allow_imports: [] forbids every import outside the layer)"
                )
            layers.append(LayerRule(
                name=layer_def["name"],
                paths=layer_def["paths"],
                allow_imports=layer_def.get("allow_imports"),
                deny_imports=layer_def.get("deny_imports") or [],
            ))

        return cls(layers=layers)

    def covers(self, files: Iterable[Path], root: Path) -> bool:
        """Whether any of *files* belongs to a layer, its prefixes read from *root*."""
        return any(layer.matches_file(file, root) for file in files for layer in self.layers)

    def prefix_root(self, files: List[Path], target: Path, boundary: Path) -> Path:
        """The folder the layer prefixes are relative to: the directory asked about. For one file it is the outermost
        folder of the project, from *boundary* down, from which the file is in a layer, so ``src/models/user.py`` is
        judged as ``imports src`` judges it (BACK-3297); its own folder when there is none."""
        if target.is_dir():
            return target
        folders = [folder for folder in target.parents if folder.is_relative_to(boundary)]
        return next((folder for folder in reversed(folders) if self.covers(files, folder)), target.parent)

    def check_import(
        self, from_file: Path, to_file: Path, project_root: Optional[Path] = None, boundary: Optional[Path] = None
    ) -> Optional[Tuple[str, Optional[str]]]:
        """Check if import violates any layer rules.

        Args:
            from_file: Source file
            to_file: Target file
            project_root: Project root for normalizing paths
            boundary: The project's folder, as in ``LayerRule.is_violation``

        Returns:
            Tuple of (layer_name, violation_reason) if violation found, None otherwise
        """
        for layer in self.layers:
            is_violation, reason = layer.is_violation(from_file, to_file, project_root, boundary)
            if is_violation:
                return (layer.name, reason)

        return None


def _declaring_source(config: 'RevealConfig') -> Optional['ConfigSource']:
    """The nearest config file that declares layers (``sources`` run from the lowest precedence to the nearest)."""
    return next((source for source in reversed(config.sources) if source.sets_layers), None)


def layers_declared_in(start_path: Path) -> str:
    """The nearest config file that declares the layers in force at *start_path*, as a layer problem names it."""
    from ...config import RevealConfig
    source = _declaring_source(RevealConfig.get(start_path))
    return to_posix(source.path) if source else '.reveal.yaml'


def layer_root(start_path: Path) -> Path:
    """The folder the layers in force at *start_path* are declared for, spelled as an ancestor of *start_path*.

    A project's own file declares them for its folder. The file ``REVEAL_CONFIG`` names does when it lies inside the
    project, on the way up from *start_path*; anywhere else, like a user or system config, it declares them for the
    project it is used on (BACK-3262). Without git that is the directory asked about, or for a file ``folder_asked_about``'s.
    """
    from ...config import RevealConfig

    folder = start_path if start_path.is_dir() else start_path.parent
    resolved = folder.resolve()
    source = _declaring_source(RevealConfig.get(folder))
    project = resolve_project_root(resolved, use_package_markers=False)
    root = project or (resolved if start_path.is_dir() else folder_asked_about(resolved))
    if source is not None and source.layer in ('project', 'custom'):
        declared = source.path.parent.resolve()
        inside = project is None or declared.is_relative_to(project)
        if resolved.is_relative_to(declared) and (source.layer == 'project' or inside):
            root = declared
    return next((parent for parent in (folder, *folder.parents) if parent.resolve() == root), root)


def load_layer_config(start_path: Path) -> Optional[LayerConfig]:
    """Load the layers in force at *start_path*, from every config source the unified loader merges.

    The one reader of ``architecture.layers``: ``imports --violations`` and the I003 rule both call it.

    Args:
        start_path: Starting path (file or directory)

    Returns:
        LayerConfig if found, None otherwise

    Raises:
        LayerConfigError: layer configuration exists but is unusable (exit 2); the message names
            the config file.
        ConfigLoadError: a config file could not be read or parsed (exit 3). The shared load is the only
            read: a direct read of the nearest .reveal.yaml after it failed was the defaults-style fallback
            COMMAND_MODEL "Configuration failures" rules out (BACK-2681).
    """
    from ...config import RevealConfig

    merged = RevealConfig.get(start_path)
    architecture = merged.get_architecture()
    if not architecture:
        return None

    # The merged config does not remember which file a layer came from, so a malformed layer
    # names the nearest file that declares layers as the place to look.
    config = LayerConfig.from_dict(
        {'architecture': architecture},
        source=f"layer configuration for {to_posix(start_path)} (nearest {layers_declared_in(start_path)})",
    )
    return config if config.layers else None
