# Architecture and ownership

GitHub is a control plane for approved application **definitions**, not the physical
distribution store for published binaries. Pull requests record proposals and
reviews; a protected merge authorizes an Actions release. Compute Gallery is the
artifact hosting/replication plane, not an approval engine.

## Resource lifecycle

| Owner | Resources |
|---|---|
| Terraform | Optional dedicated resource group; dedicated gallery; staging account/container; ingestion and publisher identities; federation; scoped role definitions/assignments |
| Publisher | Gallery application definitions and immutable versions |
| GitHub settings/API | Main-branch ruleset, environment approvals, Actions variables |
| Operator | Separate Terraform state store and provisioning identity; retirement/deletion authorization |

No Terraform application/version resources exist. Applying Terraform later cannot
reconcile application versions away. The gallery has `prevent_destroy`; changing
names or destroying infrastructure is blocked until an operator deliberately
reviews that guard. The existing-resource-group option does not import ownership
of a shared group, gallery or storage account. All gallery/storage resources
created by this stack must be dedicated.

## Release pipeline

1. Validate YAML/schema, exact official-source policy, script references, versions
   and duplicate identities. Compare all relevant bytes against the PR base.
2. Download approved bytes on a Windows builder; check SHA256, Authenticode signer,
   MSI ProductVersion/ProductCode or SSMS bootstrapper ProductVersion.
3. For SSMS, materialize the complete en-US layout, verify the vendor catalog
   product identity, verify the approved inventory digest, and fail if it changed.
4. Build a deterministic, sorted ZIP with fixed timestamps and normalized script
   line endings. Check paths, entries and every digest. A separate provenance
   manifest records final ZIP SHA256, commit, run ID and timestamp.
5. Authenticate with OIDC using the protected `publication` environment subject.
6. Acquire an application-scoped indefinite blob lease. Read existing version and
   immutable record; conflicting identities/digests cannot be overwritten.
7. Stage bytes at `packages/<galleryApplication>/<version>/<sha256>.zip`. Read the
   stored bytes back and hash them independently. No SAS or public access.
8. The gallery's attached UAMI ingests `source.mediaLink`. Create the version with
   `publishingProfile.manageActions`, `settings.packageFileName`, and explicit
   target regions. API `2025-12-03` supports these documented properties.
9. Poll with `$expand=ReplicationStatus`; require `Succeeded`, aggregate
   `Completed` and `Completed` for **each** requested region. Verify source,
   commands, package filename, tags and replica configuration against the request.
10. Preserve `records/<app>/<version>.json` and `receipts/<app>/<version>.json`.
    Finally release the lease. A crash requires audited lease recovery.

## Windows execution model

The VM Application manager runs commands through `cmd.exe`, in its package working
directory. `settings.packageFileName = application.zip` preserves the extension.
Each action explicitly calls PowerShell, expands the package to `.\payload`, runs
the corresponding script synchronously, and propagates failures. Update deliberately
calls the new version's install script rather than automatically uninstalling the
old version.

Do not assume Azure extracts ZIPs or that its download directory is permanent.
SSMS copies its verified offline layout into an administrator/SYSTEM-only
ProgramData cache because future maintenance needs it. Scripts store logs and a
reboot marker there. The Azure manager's own stdout/stderr remain available in its
extension logs. No script modifies image definitions or VM application profiles.

## Integrity and provenance boundaries

An application version, installer and packaging revision are separate identities.
The release fingerprint includes the full application directory plus shared
runtime/packaging policy inputs. A changed fingerprint requires an increasing
gallery version, including shared changes affecting both apps.

The final ZIP digest cannot be embedded in that same ZIP without self-reference.
The sidecar and independent Azure records carry that digest; the embedded manifest
carries deterministic file digests and approved application metadata. Run metadata
does not perturb package bytes. Records are write-once through this implementation,
but an Azure administrator or broader storage writer can tamper with them; use
activity logs, appropriate separation of duties and optionally independently
retained audit exports for production.
