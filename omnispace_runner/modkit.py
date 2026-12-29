"""Safe local installation support for the versioned Avorion mod kit."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import tempfile
from dataclasses import dataclass
from typing import Any


MANAGED_MARKER = "-- managed-by: omnispace-runner"
INSTALL_RECEIPT_VERSION = 1


@dataclass(frozen=True)
class ModConfiguration:
    galaxy_dir: pathlib.Path
    mod_dir: pathlib.Path
    config_path: pathlib.Path
    mod_sha256: str
    changed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "galaxy_dir": str(self.galaxy_dir),
            "mod_dir": str(self.mod_dir),
            "config_path": str(self.config_path),
            "mod_sha256": self.mod_sha256,
            "changed": self.changed,
        }


@dataclass(frozen=True)
class ModInstallation:
    source_dir: pathlib.Path
    destination_dir: pathlib.Path
    mod_sha256: str
    changed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_dir": str(self.source_dir),
            "destination_dir": str(self.destination_dir),
            "mod_sha256": self.mod_sha256,
            "changed": self.changed,
        }


def _file_hash(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def mod_tree_hash(root: pathlib.Path | str) -> str:
    """Hash regular mod files by relative path, content, and mode."""
    root = pathlib.Path(root).resolve()
    if not (root / "modinfo.lua").is_file():
        raise ValueError(f"not an Avorion mod directory: {root}")
    entries: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        if path.is_symlink():
            raise ValueError(f"mod tree may not contain symlinks: {path}")
        if path.is_file():
            entries.append({
                "path": path.relative_to(root).as_posix(),
                "sha256": _file_hash(path),
                "size": path.stat().st_size,
                "mode": path.stat().st_mode & 0o777,
            })
    encoded = json.dumps(
        entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _lua_string(value: str) -> str:
    if "\x00" in value or "\n" in value or "\r" in value:
        raise ValueError("Lua path contains an unsafe control character")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _render_config(mod_dir: pathlib.Path, tree_hash: str) -> str:
    return (
        f"{MANAGED_MARKER}\n"
        f"-- mod-sha256: {tree_hash}\n"
        "modLocation = \"\"\n"
        "forceEnabling = false\n"
        "mods = {\n"
        f"    {{path = {_lua_string(str(mod_dir))}}},\n"
        "}\n"
        "allowed = {}\n"
    )

def _install_receipt(
    user_mods_dir: pathlib.Path,
    directory_name: str,
) -> pathlib.Path:
    return user_mods_dir / f".{directory_name}.omnispace-managed.json"


def _write_install_receipt(
    path: pathlib.Path,
    *,
    directory_name: str,
    tree_hash: str,
) -> None:
    payload = json.dumps(
        {
            "schema_version": INSTALL_RECEIPT_VERSION,
            "managed_by": "omnispace-runner",
            "directory_name": directory_name,
            "installed_sha256": tree_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    ) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = pathlib.Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _managed_install_hash(
    receipt: pathlib.Path,
    *,
    directory_name: str,
) -> str | None:
    try:
        payload = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != INSTALL_RECEIPT_VERSION
        or payload.get("managed_by") != "omnispace-runner"
        or payload.get("directory_name") != directory_name
    ):
        return None
    value = payload.get("installed_sha256")
    return value if isinstance(value, str) and len(value) == 64 else None


def _copy_verified_mod(
    source_dir: pathlib.Path,
    user_mods_dir: pathlib.Path,
    directory_name: str,
    source_hash: str,
) -> pathlib.Path:
    temporary = pathlib.Path(tempfile.mkdtemp(
        prefix=f".{directory_name}.", dir=user_mods_dir))
    try:
        shutil.rmtree(temporary)
        shutil.copytree(source_dir, temporary, copy_function=shutil.copy2)
        if mod_tree_hash(temporary) != source_hash:
            raise RuntimeError("copied local mod failed content verification")
        return temporary
    except BaseException:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise


def configure_local_mod(
    galaxy_dir: pathlib.Path | str,
    mod_dir: pathlib.Path | str,
) -> ModConfiguration:
    """Create or update an Omnispace-owned ``modconfig.lua`` atomically.

    An unrelated existing mod configuration is never overwritten. Evaluation
    galaxies should be dedicated clones with an Omnispace-managed config.
    """
    galaxy_dir = pathlib.Path(galaxy_dir).resolve()
    mod_dir = pathlib.Path(mod_dir).resolve()
    if not galaxy_dir.is_dir():
        raise ValueError(f"galaxy directory does not exist: {galaxy_dir}")
    tree_hash = mod_tree_hash(mod_dir)
    config_path = galaxy_dir / "modconfig.lua"
    desired = _render_config(mod_dir, tree_hash)
    if config_path.exists():
        current = config_path.read_text(encoding="utf-8")
        if MANAGED_MARKER not in current.splitlines()[:2]:
            raise FileExistsError(
                "refusing to overwrite unmanaged Avorion modconfig.lua: "
                f"{config_path}")
        if current == desired:
            return ModConfiguration(
                galaxy_dir, mod_dir, config_path, tree_hash, False)

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".modconfig.", suffix=".tmp", dir=galaxy_dir)
    temporary = pathlib.Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(desired)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, config_path)
    finally:
        temporary.unlink(missing_ok=True)
    return ModConfiguration(
        galaxy_dir, mod_dir, config_path, tree_hash, True)


def install_local_mod(
    source_dir: pathlib.Path | str,
    user_mods_dir: pathlib.Path | str,
    *,
    directory_name: str = "omnispace-native-eval",
) -> ModInstallation:
    """Install or safely update the client-visible managed local mod.

    An exact existing copy is adopted with an external management receipt.
    Later updates are allowed only when the installed tree still matches that
    receipt. User edits or unrelated installations always fail closed.
    """
    source_dir = pathlib.Path(source_dir).resolve()
    user_mods_dir = pathlib.Path(user_mods_dir).resolve()
    if (
        not directory_name
        or directory_name in (".", "..")
        or "/" in directory_name
        or "\\" in directory_name
    ):
        raise ValueError("directory_name must be one safe path component")
    source_hash = mod_tree_hash(source_dir)
    destination = user_mods_dir / directory_name
    receipt = _install_receipt(user_mods_dir, directory_name)
    if destination.exists():
        if not destination.is_dir():
            raise FileExistsError(
                f"local mod destination is not a directory: {destination}")
        installed_hash = mod_tree_hash(destination)
        if installed_hash == source_hash:
            user_mods_dir.mkdir(parents=True, exist_ok=True)
            _write_install_receipt(
                receipt,
                directory_name=directory_name,
                tree_hash=source_hash,
            )
            return ModInstallation(
                source_dir, destination, source_hash, False)
        if _managed_install_hash(
            receipt, directory_name=directory_name
        ) != installed_hash:
            raise FileExistsError(
                "refusing to overwrite a different local mod installation: "
                f"{destination}")
        temporary = _copy_verified_mod(
            source_dir, user_mods_dir, directory_name, source_hash)
        previous = destination.with_name(f".{directory_name}.previous")
        if previous.exists():
            raise FileExistsError(
                f"stale managed update backup requires attention: {previous}")
        try:
            os.rename(destination, previous)
            os.rename(temporary, destination)
            shutil.rmtree(previous)
        except BaseException:
            if not destination.exists() and previous.exists():
                os.rename(previous, destination)
            if temporary.exists():
                shutil.rmtree(temporary)
            raise
        _write_install_receipt(
            receipt,
            directory_name=directory_name,
            tree_hash=source_hash,
        )
        return ModInstallation(
            source_dir, destination, source_hash, True)

    user_mods_dir.mkdir(parents=True, exist_ok=True)
    temporary = _copy_verified_mod(
        source_dir, user_mods_dir, directory_name, source_hash)
    try:
        os.rename(temporary, destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    _write_install_receipt(
        receipt,
        directory_name=directory_name,
        tree_hash=source_hash,
    )
    return ModInstallation(source_dir, destination, source_hash, True)
