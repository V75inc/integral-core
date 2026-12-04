# Sign and verify App bundles

Python-shipping packages introduce executable behavior. Their trust tier and production signature policy must be reviewed before catalog admission.

The loader computes a deterministic fingerprint over sorted bundle files, excluding `signature.bin` and Python cache artifacts. Verification uses `INTEGRAL_OPERATIONAL_MODEL_PUBKEY` when configured. A failed verification excludes the package rather than quietly treating it as trusted.

Keep the private signing key outside the runtime distribution. Sign the final package contents after building, inspect the resulting fingerprint and signature, and verify with the public key in a clean environment. Changing a file after signing changes the artifact being authorized.

The implementation authority is `backend/app/services/operational_model_signature.py`; the loader reports `signature_verified`, `signature_reason`, and bundle identity. Use the available signing utility's `--help` rather than inventing arguments or copying an old host-specific command.

Test valid, modified, missing-signature, and wrong-key cases. Confirm catalog diagnostics identify rejection without printing secrets. Signatures establish artifact provenance under the chosen key; they do not replace permission checks, code review, or App qualification.

## CLI

```bash
# generate once; keep the private key outside the repo
python backend/scripts/sign_app_bundle.py generate \
  --private-key ~/.config/integral/signing/operational-model.ed25519 \
  --public-key ~/.config/integral/signing/operational-model.pub

# sign one bundle or every package under a root
python backend/scripts/sign_app_bundle.py sign --bundle path/to/<slug> --private-key <key>
python backend/scripts/sign_app_bundle.py sign-all --root path/to/integral-apps --private-key <key>

# verify with the host public key
python backend/scripts/sign_app_bundle.py verify --bundle path/to/<slug> --public-key <pub>
```

Sign the final cleaned bundle. Remove `.pytest_cache`, `__pycache__`, `dist` and local envs
first; those artifacts are excluded from exported archives and would make the signature
cover bytes the destination never receives. `signature.bin` is excluded from the bundle
fingerprint, so signing does not change the package fingerprint.
