# Workspace-approved package admission

Portable App archives can carry packaged runtimes under `package/<slug>/`. Core does
not publish executable package code from caller-supplied bytes automatically.

A workspace **owner or admin** may explicitly admit the packages bundled in an
archive. Admission copies each verified bundle into the workspace's package
directory, creates a workspace-scoped library entry, and then the normal import
can install fresh private App copies.

## Flow

1. Preview the archive. If packages are missing, the summary includes
   `package_restore.missing`, `can_admit`, and `requires_unsigned_flag`.
2. An owner/admin confirms the executable-code warning in the Import dialog.
3. `POST /api/portable/admit-packages?confirm_executable_code=true&package_slug=...`
   validates the archive and admits the selected packages.
4. Preview again. `package_restore.ready` becomes `true`.
5. Import the archive normally.

Admission installs **zero** Apps. It only makes the exact package artifacts
available to that workspace. The import step creates the Apps.

## Storage and visibility

- Bundles are extracted atomically to
  `<home>/workspaces/<workspace_id>/admitted-packages/<slug>/<version>-<fingerprint>/<slug>/`.
- The library entry is a private, workspace-scoped `OperationalModel` with
  `library_package=true`, `status=published`, and metadata for bundle path,
  fingerprint, signature result, admitting user/time, and archive hash.
- Other workspaces cannot see or use the admitted package.
- The exact `slug + version + fingerprint` is resolved; a different build of the
  same version is refused.

## Signature policy

- If `INTEGRAL_OPERATIONAL_MODEL_PUBKEY` (or `INTEGRAL_PLUGIN_PUBKEY`) is set and a
  `signature.bin` exists, the bundle must verify. Invalid signatures are refused.
- Unsigned executable bundles are admitted only when
  `INTEGRAL_ALLOW_UNSIGNED_PACKAGES=1`.
- Unsigned declarative bundles (no Python runtime) are allowed.
- Admission never executes package code; hooks/tools register only during the
  normal install/import flow.

## Configuration

- `PORTABLE_ALLOW_WORKSPACE_PACKAGE_ADMISSION` — default `1` (enabled). Set to `0`
  to disable workspace-owner admission on shared hosts.
- `INTEGRAL_ALLOW_UNSIGNED_PACKAGES` — default unset/off. Required for unsigned
  executable packages.
- Existing gates still apply: fresh App destination, `protected_state` refusal,
  settings schema, entitlements, `requires_apps`, and relation closure.

## Security boundary

Workspace-scoped visibility is a library visibility policy, not a sandbox. Admitted
package code runs in the Core process. On multi-tenant hosts, disable workspace
admission or require signed packages.

## Revocation

Manage Apps → Library → **Admitted packages** lists the workspace-scoped admitted
bundles with signature status, admitting user/time, and installed-App usage. Removal is
blocked while an App was installed from the package or another required library model
depends on it. Otherwise it deletes the library entry and the versioned bundle directory
under `<home>/workspaces/<workspace_id>/admitted-packages/` and writes an audit event.

Optional `requires_apps` entries do not block removal; required dependencies do.

## Signed-only operation

Set `INTEGRAL_OPERATIONAL_MODEL_PUBKEY` to the host public key and leave
`INTEGRAL_ALLOW_UNSIGNED_PACKAGES` unset. Signed bundles that fail verification are
rejected. See `docs/ops/OPERATIONAL_MODEL_SIGNING.md` for generating keys and signing the
final cleaned bundle.

## Purge and host settings

A full instance purge deletes the home and its `settings.env`. `--admin-env` copies only
`ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `ADMIN_NAME`; it does not copy
`INTEGRAL_OPERATIONAL_MODEL_PUBKEY` or `INTEGRAL_ALLOW_UNSIGNED_PACKAGES`. After a purge,
re-add the signing public key before admitting signed packages, or Core will treat every
archive package as unsigned.
