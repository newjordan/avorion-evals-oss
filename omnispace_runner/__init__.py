"""Open-source Omnispace evaluation runner.

The package is intentionally dependency-light: protocol validation, evidence
journaling, and the deterministic conformance backend run with the Python
standard library. Live Avorion support is supplied through the driver
interfaces in :mod:`omnispace_runner.backends`.
"""

from .backends import (
    DeterministicFakeBackend,
    NativeControlBackend,
    NativeVisualBackend,
    SemanticBridgeBackend,
    WorldBackend,
)
from .avorion import (
    AvorionCommandClient,
    AvorionControlError,
    AvorionNativeVisualDriver,
    CommandPaths,
)
from .journal import EvidenceJournal, verify_journal
from .modkit import (
    ModConfiguration,
    ModInstallation,
    configure_local_mod,
    install_local_mod,
    mod_tree_hash,
)
from .preflight import LivePreflight, run_live_preflight
from .fiducial import decode_image, decode_rows, encode_nonce
from .isolation import (
    SnapshotManifest,
    build_manifest,
    clone_snapshot,
    seal_snapshot,
    verify_snapshot,
)
from .runner import EpisodeRunner, EpisodeResult
from .types import (
    EpisodeSpec,
    InputEvent,
    InputProgram,
    ModelRequest,
    ObservationEnvelope,
    ProtocolId,
    StepReceipt,
)

__all__ = [
    "AvorionCommandClient",
    "AvorionControlError",
    "AvorionNativeVisualDriver",
    "CommandPaths",
    "DeterministicFakeBackend",
    "EpisodeResult",
    "EpisodeRunner",
    "EpisodeSpec",
    "EvidenceJournal",
    "InputEvent",
    "InputProgram",
    "LivePreflight",
    "ModelRequest",
    "NativeControlBackend",
    "NativeVisualBackend",
    "ModConfiguration",
    "ModInstallation",
    "ObservationEnvelope",
    "ProtocolId",
    "SemanticBridgeBackend",
    "SnapshotManifest",
    "StepReceipt",
    "WorldBackend",
    "build_manifest",
    "clone_snapshot",
    "configure_local_mod",
    "install_local_mod",
    "decode_image",
    "decode_rows",
    "encode_nonce",
    "seal_snapshot",
    "mod_tree_hash",
    "verify_journal",
    "verify_snapshot",
    "run_live_preflight",
]
