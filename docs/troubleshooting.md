# Troubleshooting

| Symptom | Action |
|---|---|
| SSMS `unresolved configuration placeholder` | Acquire/review the full offline layout; replace `layoutSha256`; increment gallery version if the prior definition is already on the base branch. Never use placeholder inspection in publication. |
| Chrome SHA256 mismatch | Google's rolling endpoint changed. Stop; inspect the new signed MSI and approve a new release. Do not substitute "latest" under the approved old version. Use a prepublished gallery release for the demo fallback. |
| SSMS bootstrapper/version changed | The selected fixed bootstrapper/layout has serviced or retired. Review vendor release history, signature, support policy and a fresh complete inventory; approve a new package version. |
| SSMS layout inventory differs | Compare both inventory JSONs. Check catalog version, generated Response.json paths and vendor servicing. Do not ignore unknown files or autoaccept the new digest. |
| SSMS layout exceeds disk/time | Use a trusted Windows runner with at least 60 GB free disk or more based on measured release size; set `WINDOWS_PACKAGING_RUNNER`. Prepublish before the demo. |
| SSMS layout path is too long on the builder | Use a fresh short `$env:TEMP` or `$env:RUNNER_TEMP` path, under 80 characters. Do not put the layout under a long checkout/worktree path. |
| SSMS guest extraction fails with `DirectoryNotFoundException` after ZIP verification | Use gallery revision `22.13.7` or later once published. Versions `22.13.5` and `22.13.6` can hit the legacy Windows path limit before setup starts. No guest long-path policy change is needed. |
| Older SSMS remains or the maintenance log is empty | Check the assigned gallery revision and guest VM Application extension output. Starting with `22.13.9`, `ssms-maintenance.log` records when maintenance starts, inventory, and each removal result. The [manifest takeover setting](vendor-verification.md#guest-installation) authorizes older external SSMS installs; previous opt-in-free revisions require exact guest approvals. If an uninstaller needs a reboot (`3010`), reboot manually and rerun. If it returned `0` but the old registration remains, investigate the vendor uninstall logs before retrying. |
| SSMS setup logged a blank exit code, or unassignment left SSMS installed | `22.13.10` records the numeric setup result and logs uninstall ownership decisions. For earlier setup failures inspect `dd_*` in the revision's ProgramData log folder; cleanup is not attempted until the replacement verifies. Unassignment uses the remove command from the assigned version, not from a newly published version. Check the `VMAppExtension` guest output if the old assignment is already gone. |
| Packaging says release inputs differ from HEAD | Commit the approved application/shared source changes. The builder cannot attest uncommitted content to a commit. CRLF/LF differences alone are normalized. |
| `Validate catalog` remains required/pending | Ensure the workflow/job name is exact and Actions is enabled. Required integration is GitHub Actions. A branch ruleset file alone does not create checks. |
| Ruleset API 403/422 | Inspect admin/token permission, plan/visibility and error details. Do not bypass the PR gate or imply controls exist. Import into a supported repo if needed. |
| Author cannot approve | Expected. Use a second authorized reviewer or a separately preapproved PR. CODEOWNERS are not exempt from self-review restrictions. |
| Publication workflow skipped | `PUBLICATION_ENABLED` is unset/false, ref is not main, `PUBLICATION_ON_PUSH=false` blocked a push, or no application/shared release inputs changed. Manual dispatch on main is available with `PUBLICATION_ENABLED=true` even while push publication is paused. |
| OIDC `AADSTS70021` / no matching federation | Compare exact issuer, audience and subject. This repository uses immutable owner/repository IDs in its prefix; environment subject and environment branch controls must both match. |
| ARM/Storage 403 | Confirm publisher role scopes and ingestion identity attachment/role, then allow RBAC propagation. Do not enable keys or anonymous blobs. Provisioning/cleanup roles differ from publication roles. |
| Storage endpoint unreachable | Check authenticated public versus private networking. GitHub-hosted runner cannot reach a private endpoint without a network path. |
| API says ingestion denied | Confirm gallery identity and Microsoft-documented Storage Blob Data Contributor assignment on the dedicated staging account. Check network policy and region support. |
| Existing version conflicts | Inspect immutable record, receipt, source commit, expected commands and actual hash. Never overwrite/adopt an unknown version. Publish a new gallery version. |
| Application definition exists but no version was created | Check the definition's Windows OS type and catalog ownership tags. The Compute API can omit `provisioningState` for definitions; the publisher still requires successful provisioning and completed replication for the version. An owned, matching definition is reused. |
| Version replicated but `replicationMode` is absent | Azure can omit this optional field. The verifier checks completed replication in every configured region and rejects an explicitly different mode. |
| Azure VM Application package exceeds 2 GiB | Measure the final ZIP, not the bootstrapper. For SSMS, see [packaging options](vendor-verification.md#ssms-22-gallery-size-limit). Do not retry the same oversized release. |
| Rerun after docs-only commit conflicts | Rerun the **original workflow run at the original commit**. Manual dispatch at a later commit is different provenance even if payload bytes are unchanged. |
| Publication/replication Failed | Inspect Azure version's provisioning/replication details. No receipt is issued. Preserve evidence; correct the underlying issue and use a new version if content changes. |
| Replication remains pending | The workflow fails on timeout, not succeeds prematurely. Azure replication can exceed demo timing. Show a previously completed release while the real operation continues. |
| Timeout after PUT | State is uncertain. Inspect existing version and immutable intent; do not issue a blind overwrite or delete the record. The same-commit rerun safely resumes once the lease is released. |
| Terraform would destroy gallery | `prevent_destroy` deliberately blocks it. Confirm the plan is not changing names/scopes accidentally. Never remove the guard just to make a normal apply pass. |
| Terraform state container 403 | Bootstrap state RBAC separately. Use Entra backend auth. Never put state keys/secrets into workflow YAML. |
| SSMS prerequisite missing | Preinstall independently approved VC++ x86/x64, .NET and certificates. The VM package is not allowed to fetch prerequisites. |
| SSMS cached layout modified/incomplete | Inspect protected ProgramData logs and current installer processes. Remove only that explicitly identified release's `l` directory after investigation, then retry. Do not delete shared VS caches. |
| Installer failed/timed out | Read MSI log or SSMS `dd_*` logs under `%ProgramData%\VmAppCatalog\<id>\<version>`. Inspect child processes before retry. Failure is not translated into success. |
| Reboot required | Inspect `reboot-required.txt`; schedule a controlled reboot, then run detection. The action does not reboot the VM or silently prove post-reboot success. |
| Uninstall refuses another version | Safety feature. A newer/auto-updated/unrelated installation needs its own retirement procedure; do not broaden matching or use global cleanup tools. |

## Recover an interrupted publication lease

Do this only after confirming that no workflow/operator is still publishing the
same application. Canceling a workflow can leave an indefinite lease, deliberately
preventing a second publisher from racing an uncertain release.

```powershell
az storage blob show --account-name YOUR_ACCOUNT --container-name vm-app-packages --name 'locks/GoogleChrome.lock' --auth-mode login
# Inspect workflow state, Azure version and immutable record FIRST.
# Explicit operator recovery:
az storage blob lease break --account-name YOUR_ACCOUNT --container-name vm-app-packages --blob-name 'locks/GoogleChrome.lock' --auth-mode login
```

Rerun the original same-commit workflow. Do not delete immutable intent/receipt
records. A failed Azure version is not silently overwritten by retries; inspect and
retire it explicitly, or publish a new approved version.

## Guest extension evidence

Azure VM Application manager stdout/stderr can be inspected through VM Run Command
or its extension logs under
`C:\Packages\Plugins\Microsoft.CPlat.Core.VMApplicationManagerWindows\`.
This is a future deployment diagnostic step, not an automatically provisioned VM.
See [Microsoft's publication/execution guidance](https://learn.microsoft.com/azure/virtual-machines/vm-applications-how-to).

### SSMS guest layout paths

The verified cache is `%ProgramData%\VmAppCatalog\s\<gallery-version>\l`.
Downloads extract under `w-<random>` alongside `l`; the scripts verify the ZIP
and every approved file before moving the layout into `l`. Extraction and
setup use the complete layout, including the ARM64 entries. The working and
cached paths inherit the SYSTEM/Administrators-only ACL; setup logs still go
under `%ProgramData%\VmAppCatalog\sql-server-management-studio\<gallery-version>`.

Install, upgrade, and uninstall use the same short cache. The new revision
doesn't copy or delete older `layout` directories beside the logs: on a cache
miss, it re-downloads the release's approved layout using the VM's managed
identity. Keep the existing private Blob access for that VM, including for
uninstall if the new cache hasn't been populated yet. Don't enable
`LongPathsEnabled` or remove vendor files as a workaround.
