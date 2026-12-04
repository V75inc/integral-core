#!/usr/bin/env python3
"""Generate keys and sign Integral operational-model bundles with Ed25519."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.operational_model_signature import (  # noqa: E402
    PUBKEY_ENV,
    compute_bundle_payload,
    verify_bundle_signature,
)

PRIVATE_KEY_ENV = "INTEGRAL_OPERATIONAL_MODEL_PRIVATE_KEY"
SIGNATURE_FILENAME = "signature.bin"


def _read_key(path: str | None, env_name: str) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    raise SystemExit(f"Provide a key path or set {env_name}")


def _signing_key(private_key: str):
    try:
        from nacl.encoding import Base64Encoder
        from nacl.signing import SigningKey
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("PyNaCl is required (pip install pynacl)") from exc
    return SigningKey(private_key.encode(), encoder=Base64Encoder)


def generate(private_key: Path, public_key: Path, *, force: bool = False) -> None:
    from nacl.encoding import Base64Encoder
    from nacl.signing import SigningKey

    if not force and (private_key.exists() or public_key.exists()):
        raise SystemExit("Key file already exists; pass --force to overwrite")
    signing_key = SigningKey.generate()
    private = signing_key.encode(Base64Encoder).decode()
    public = signing_key.verify_key.encode(Base64Encoder).decode()
    private_key.parent.mkdir(parents=True, exist_ok=True)
    public_key.parent.mkdir(parents=True, exist_ok=True)
    private_key.write_text(private + "\n", encoding="utf-8")
    public_key.write_text(public + "\n", encoding="utf-8")
    os.chmod(private_key, 0o600)
    print(f"private key: {private_key}")
    print(f"public key:  {public_key}")


def sign_bundle(bundle_dir: Path, private_key: str) -> Path:
    if not (bundle_dir / "operational-model.yaml").is_file():
        raise SystemExit(f"Not a package bundle: {bundle_dir}")
    key = _signing_key(private_key)
    payload = compute_bundle_payload(bundle_dir)
    signature_path = bundle_dir / SIGNATURE_FILENAME
    signature_path.write_bytes(key.sign(payload).signature)
    print(f"signed {bundle_dir.name} ({payload.hex()[:16]}…)")
    return signature_path


def sign_all(root: Path, private_key: str) -> int:
    bundles = sorted(
        path.parent for path in root.glob("*/operational-model.yaml") if path.is_file()
    )
    if not bundles:
        raise SystemExit(f"No package bundles under {root}")
    for bundle in bundles:
        sign_bundle(bundle, private_key)
    return len(bundles)


def verify_bundle(bundle_dir: Path, public_key: str) -> bool:
    result = verify_bundle_signature(bundle_dir, public_key)
    print(f"{bundle_dir.name}: {result.reason}")
    return result.verified


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate an Ed25519 keypair")
    gen.add_argument("--private-key", required=True)
    gen.add_argument("--public-key", required=True)
    gen.add_argument("--force", action="store_true")

    sign = sub.add_parser("sign", help="Sign one bundle directory")
    sign.add_argument("--bundle", required=True)
    sign.add_argument("--private-key")

    sign_all_parser = sub.add_parser("sign-all", help="Sign every bundle under a root")
    sign_all_parser.add_argument("--root", required=True)
    sign_all_parser.add_argument("--private-key")

    verify = sub.add_parser("verify", help="Verify one bundle directory")
    verify.add_argument("--bundle", required=True)
    verify.add_argument("--public-key")

    args = parser.parse_args(argv)
    if args.command == "generate":
        generate(Path(args.private_key), Path(args.public_key), force=args.force)
        return 0
    if args.command == "sign":
        private_key = _read_key(args.private_key, PRIVATE_KEY_ENV)
        sign_bundle(Path(args.bundle), private_key)
        return 0
    if args.command == "sign-all":
        private_key = _read_key(args.private_key, PRIVATE_KEY_ENV)
        sign_all(Path(args.root), private_key)
        return 0
    if args.command == "verify":
        public_key = _read_key(args.public_key, PUBKEY_ENV)
        return 0 if verify_bundle(Path(args.bundle), public_key) else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
