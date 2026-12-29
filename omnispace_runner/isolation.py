"""Canonical stopped-server galaxy manifests and per-episode clones."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pathlib
import shutil
import stat
from dataclasses import dataclass
from typing import Any, Iterable

from .types import canonical_json

MANIFEST_NAME = ".omnispace-snapshot.json"
FICLONE = 0x40049409


@dataclass(frozen=True)
class ManifestEntry:
    path: str
    size: int
    sha256: str
    mode: int


@dataclass(frozen=True)
class SnapshotManifest:
    format_version: int
    scenario_id: str
    world_seed: int
    entries: tuple[ManifestEntry, ...]
    content_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "scenario_id": self.scenario_id,
            "world_seed": self.world_seed,
            "entries": [
                {
                    "path": entry.path,
                    "size": entry.size,
                    "sha256": entry.sha256,
                    "mode": entry.mode,
                }
                for entry in self.entries
            ],
            "content_sha256": self.content_sha256,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "SnapshotManifest":
        return cls(
            format_version=int(value["format_version"]),
            scenario_id=str(value["scenario_id"]),
            world_seed=int(value["world_seed"]),
            entries=tuple(ManifestEntry(**entry) for entry in value["entries"]),
            content_sha256=str(value["content_sha256"]),
        )


@dataclass(frozen=True)
class SnapshotVerification:
    valid: bool
    content_sha256: str
    errors: tuple[str, ...]


def _files(root: pathlib.Path) -> Iterable[pathlib.Path]:
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        if path.is_symlink():
            raise ValueError(f"snapshot may not contain symlinks: {path}")
        if path.is_file() and path.name != MANIFEST_NAME:
            yield path


def _hash_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _content_hash(entries: Iterable[ManifestEntry]) -> str:
    rows = [
        {"path": entry.path, "size": entry.size, "sha256": entry.sha256,
         "mode": entry.mode}
        for entry in entries
    ]
    return hashlib.sha256(canonical_json(rows).encode("utf-8")).hexdigest()


def build_manifest(root: pathlib.Path | str, *, scenario_id: str,
                   world_seed: int) -> SnapshotManifest:
    root = pathlib.Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"snapshot root is not a directory: {root}")
    entries = tuple(
        ManifestEntry(
            path=path.relative_to(root).as_posix(),
            size=path.stat().st_size,
            sha256=_hash_file(path),
            mode=stat.S_IMODE(path.stat().st_mode),
        )
        for path in _files(root)
    )
    return SnapshotManifest(
        format_version=1,
        scenario_id=scenario_id,
        world_seed=world_seed,
        entries=entries,
        content_sha256=_content_hash(entries),
    )


def seal_snapshot(root: pathlib.Path | str, *, scenario_id: str,
                  world_seed: int) -> SnapshotManifest:
    """Write the canonical manifest after the Avorion server is stopped."""
    root = pathlib.Path(root).resolve()
    manifest = build_manifest(
        root, scenario_id=scenario_id, world_seed=world_seed)
    path = root / MANIFEST_NAME
    encoded = json.dumps(
        manifest.to_dict(), indent=2, sort_keys=True) + "\n"
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o440)
    try:
        os.write(descriptor, encoded.encode("utf-8"))
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return manifest


def read_manifest(root: pathlib.Path | str) -> SnapshotManifest:
    path = pathlib.Path(root).resolve() / MANIFEST_NAME
    return SnapshotManifest.from_dict(
        json.loads(path.read_text(encoding="utf-8")))


def verify_snapshot(root: pathlib.Path | str,
                    manifest: SnapshotManifest | None = None
                    ) -> SnapshotVerification:
    root = pathlib.Path(root).resolve()
    errors: list[str] = []
    try:
        expected = manifest or read_manifest(root)
        actual = build_manifest(
            root, scenario_id=expected.scenario_id,
            world_seed=expected.world_seed)
        expected_by_path = {entry.path: entry for entry in expected.entries}
        actual_by_path = {entry.path: entry for entry in actual.entries}
        for missing in sorted(set(expected_by_path) - set(actual_by_path)):
            errors.append(f"missing file: {missing}")
        for extra in sorted(set(actual_by_path) - set(expected_by_path)):
            errors.append(f"unexpected file: {extra}")
        for common in sorted(set(expected_by_path) & set(actual_by_path)):
            if expected_by_path[common] != actual_by_path[common]:
                errors.append(f"file mismatch: {common}")
        if actual.content_sha256 != expected.content_sha256:
            errors.append("snapshot content hash mismatch")
        return SnapshotVerification(
            valid=not errors,
            content_sha256=actual.content_sha256,
            errors=tuple(errors),
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        return SnapshotVerification(False, "", (str(exc),))


def _reflink_or_copy(source: pathlib.Path, destination: pathlib.Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as source_stream, destination.open("xb") as dest_stream:
        try:
            fcntl.ioctl(dest_stream.fileno(), FICLONE, source_stream.fileno())
        except OSError:
            source_stream.seek(0)
            shutil.copyfileobj(source_stream, dest_stream, length=1024 * 1024)
    shutil.copystat(source, destination, follow_symlinks=False)


def clone_snapshot(source: pathlib.Path | str,
                   destination: pathlib.Path | str) -> SnapshotManifest:
    """Create a fresh clone and verify it before returning.

    The destination must not exist. Each regular file is reflinked when the
    filesystem supports copy-on-write and byte-copied otherwise.
    """
    source = pathlib.Path(source).resolve()
    destination = pathlib.Path(destination).resolve()
    if source == destination or source in destination.parents:
        raise ValueError("snapshot destination must be outside the source")
    if destination.exists():
        raise FileExistsError(f"episode clone already exists: {destination}")
    verification = verify_snapshot(source)
    if not verification.valid:
        raise ValueError(
            "canonical snapshot verification failed: "
            + "; ".join(verification.errors))
    manifest = read_manifest(source)
    destination.mkdir(parents=True, mode=0o700)
    try:
        for entry in manifest.entries:
            src = source / entry.path
            dst = destination / entry.path
            _reflink_or_copy(src, dst)
        shutil.copy2(source / MANIFEST_NAME, destination / MANIFEST_NAME)
        cloned = verify_snapshot(destination, manifest)
        if not cloned.valid:
            raise ValueError(
                "episode clone verification failed: "
                + "; ".join(cloned.errors))
        return manifest
    except Exception:
        # Only the newly-created, fully-resolved episode directory is removed.
        shutil.rmtree(destination)
        raise
