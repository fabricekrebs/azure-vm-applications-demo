# Optional future deployment extension (not implemented or automatic)

The catalog stops after publication and regional replication. No VM, VMSS, image
builder, application profile or deployment assignment is created by Terraform or
Actions. This keeps software approval/publication separate from fleet rollout.

Before a future rollout, approve a dedicated design covering VM identity,
permissions, availability, guest prerequisites, maintenance/reboot windows,
pilot rings, rollback, automatic upgrade policy and application dependencies.
Use a pinned **version resource ID**, not `latest`, for a controlled pilot.

For SSMS, enable the test VM's system-assigned managed identity and grant it
`Storage Blob Data Reader` at the Terraform `layout_container_id` scope. The VM
needs HTTPS access to that Blob endpoint and access to Azure Instance Metadata
Service. The gallery wrapper verifies the downloaded layout before using
`--noWeb`; verify this on a test VM without Microsoft package-server access.
The deployment operator grants this guest role separately; Terraform does not
create a VM or assign permissions to any existing VM.

An authorized operator could later attach the already-published version using
the documented Azure CLI VM Application command:

```powershell
# FUTURE EXTENSION ONLY. This changes a VM and requires separate authorization.
$versionId = '/subscriptions/YOUR_SUBSCRIPTION/resourceGroups/rg-vmapp-dev-swc-001-demo/providers/Microsoft.Compute/galleries/acg_vmapps_demo/applications/GoogleChrome/versions/YOUR_APPROVED_VERSION'
az vm application set --resource-group YOUR_VM_RESOURCE_GROUP --name YOUR_TEST_VM --app-version-ids $versionId
```

**Important:** `az vm application set` sets the application profile and can replace
existing application references. Inspect `az vm show --query applicationProfile`
and preserve all existing entries; do not copy this into automation as an append
operation. Follow the [official CLI reference](https://learn.microsoft.com/cli/azure/vm/application)
and [VM Applications deployment guidance](https://learn.microsoft.com/azure/virtual-machines/vm-applications-how-to).

Start with a disposable supported Windows VM. Preinstall approved .NET, VC++
runtimes and certificates. Test install twice (idempotency), detect, update to a
new approved package version, controlled reboot if indicated, and uninstall.
For versions with a dedicated update command, Azure invokes the new version's
`upgrade.ps1`. Updating between packaging revisions of the same installed vendor
version is expected to be a no-op; it is not evidence that a vendor upgrade ran.
Test failure behavior, disk exhaustion, missing prerequisites and safe refusal
to remove newer/unrelated versions. Record guest logs and evidence independently
of publisher unit tests.

Chrome policies and SSMS maintenance need separate lifecycle decisions. Published
gallery versions are not full-VM rollback snapshots; uninstalling or downgrading
software can affect user data and shared dependencies. Do not enable unattended
production rollout merely because publication completed.

## WinSCP upgrade demo

On an isolated test VM with no newer WinSCP installation, assign the explicit
`WinSCPHistorical/versions/6.5.7` version. Confirm WinSCP reports `6.5.7`, then
edit that **same assignment** to use `WinSCPHistorical/versions/6.7.2`, keeping
other VM applications unchanged. Do not remove and re-add the application or
assign both versions: that would not exercise the catalog's update action.
Confirm that the guest reports `6.7.2` and that the `6.5.7` MSI registration is
gone. The older version is demo-only and excluded from `latest`.
