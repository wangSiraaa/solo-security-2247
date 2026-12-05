"""The class desk's own sealing identity.

The publisher's private key is not part of the delivered materials (only
``review-desk/publisher-ed25519.pub.pem`` ships), so the desk must never try
to sign as the publisher — and must not call ``reviewdesk.seals.ensure_keypair``
which would regenerate and overwrite the committed publisher public key.
Instead the desk keeps its own fictional Ed25519 keypair under
``<desk_dir>/keys/`` and seals its own attestations (验机据) with it.

Publisher-domain objects (release manifest, endorsements, word-list update
records, delivery receipts) are only ever *verified* against the committed
publisher public key, preserving 发布包验签原意.
"""
from __future__ import annotations

import base64
import shutil
import subprocess
from pathlib import Path
from typing import Any

from reviewdesk.hashing import canonical_json
from reviewdesk.seals import verify_bytes

KEY_ID = "fictional-class-desk-ed25519-2026Q4"


def key_paths(desk_dir: str | Path) -> tuple[Path, Path]:
    key_dir = Path(desk_dir) / "keys"
    return key_dir / "class-desk-ed25519.key.pem", key_dir / "class-desk-ed25519.pub.pem"


def ensure_keypair(desk_dir: str | Path) -> None:
    private_key, public_key = key_paths(desk_dir)
    if private_key.exists() and public_key.exists():
        return
    if shutil.which("openssl") is None:
        raise RuntimeError("openssl is required to create the fictional class-desk seal")
    key_dir = private_key.parent
    key_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private_key)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    private_key.chmod(0o600)
    subprocess.run(
        ["openssl", "pkey", "-in", str(private_key), "-pubout", "-out", str(public_key)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _sign(data: bytes, private_key: Path) -> str:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        payload_path = Path(tmp) / "payload"
        payload_path.write_bytes(data)
        proc = subprocess.run(
            ["openssl", "pkeyutl", "-sign", "-inkey", str(private_key), "-rawin", "-in", str(payload_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    return base64.b64encode(proc.stdout).decode("ascii")


def seal(desk_dir: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Seal a desk attestation with the desk's own key."""
    ensure_keypair(desk_dir)
    private_key, _ = key_paths(desk_dir)
    sealed = dict(payload)
    sealed["key_id"] = KEY_ID
    sealed["signature_algorithm"] = "Ed25519"
    sealed["signature"] = _sign(canonical_json(sealed), private_key)
    return sealed


def verify(desk_dir: str | Path, sealed: dict[str, Any]) -> dict[str, Any]:
    signature = sealed.get("signature")
    if not signature:
        return {"ok": False, "reason": "missing signature"}
    _, public_key = key_paths(desk_dir)
    if not public_key.exists():
        return {"ok": False, "reason": "desk public key missing"}
    unsigned = {k: v for k, v in sealed.items() if k != "signature"}
    try:
        ok = verify_bytes(canonical_json(unsigned), signature, public_key)
    except Exception as exc:  # pragma: no cover - environment dependent
        return {"ok": False, "reason": str(exc)}
    return {"ok": ok, "key_id": sealed.get("key_id")}
