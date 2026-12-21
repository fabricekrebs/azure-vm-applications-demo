# Safe cleanup and retirement

Nothing is deleted automatically after a demo. Keep GitHub history, workflow logs,
provenance and audit evidence. Check VM/VMSS application-profile references,
automation references and consumer expectations **before** deleting any version.
An installed binary may remain on a VM, but future install/update/repair/scale-out
can fail if its referenced gallery version no longer exists.

The publication identity has no Compute delete permission. Use a separately
authorized operator with the required version-delete and staging data permission.
Default cleanup is inventory/dry-run only.

## 1. List dedicated demo resources

```powershell
$resourceGroup = terraform -chdir=infrastructure output -raw resource_group
az resource list --tag managed-by=github --resource-group $resourceGroup -o table
$galleryId = terraform -chdir=infrastructure output -raw gallery_id
$account = terraform -chdir=infrastructure output -raw storage_account
$repo = 'fabricekrebs/azure-vm-applications-demo'
.\.venv\Scripts\python.exe scripts\cleanup.py --gallery-id $galleryId --storage-account $account --container vm-app-packages --repository $repo
```

Cleanup refuses a gallery without matching `managed-by`, `source-repository` and
dedicated `demo-catalog` tags. It enumerates owned definitions/versions only and
never deletes a gallery, application definition or resource group automatically.
Very large paginated listings fail closed rather than produce a partial deletion
plan; narrow the inventory manually in that case.

## 2. Preview one selected release

Use the **actual** manifest/published version, not an illustrative number:

```powershell
$version = '159.8154.113' # Replace if the approved release changed.
$versionId = "$galleryId/applications/GoogleChrome/versions/$version"
.\.venv\Scripts\python.exe scripts\cleanup.py --gallery-id $galleryId --storage-account $account --container vm-app-packages --repository $repo --application-name GoogleChrome --version $version --staging --dry-run
```

The printed plan names the exact Azure version and staging blob. The immutable
intent record must match the resource ID/repository/digest, not just tags.
`--staging` includes only that record's exact package blob. Records and receipts
are preserved. The script rechecks ownership under the publication lease.

After checking all consumers and authorizing the displayed resources:

```powershell
.\.venv\Scripts\python.exe scripts\cleanup.py --gallery-id $galleryId --storage-account $account --container vm-app-packages --repository $repo --application-name GoogleChrome --version $version --staging --execute --confirm-resource-id $versionId
```

The script waits for version deletion before removing staging. Repeat explicitly
for SSMS as needed. Azure soft-delete/versioning can retain recoverable storage
copies and charges; inspect retention before expecting immediate zero storage.
Do not delete `records/` or `receipts/` as part of normal staging cleanup.

To clear staging **without** deleting an active gallery version, first independently
verify the completed receipt and regional replication, then use an authorized
operator to delete only the exact `stagingBlob` from its record with
`az storage blob delete --auth-mode login`. This intentional manual operation is
separate from release retirement; preserve the intent/receipt. Never set a blanket
container expiry that removes records or packages still being ingested.

## 3. Deliberate infrastructure destruction

1. Disable new publication (`PUBLICATION_ENABLED=false`) and stop active publishers.
2. Export provenance, receipts and audit logs outside the demo group.
3. Inventory all versions and VM/VMSS references. Retire only approved versions
   using the script above. Delete the now-empty owned application definitions
   explicitly with an authorized Azure operator.
4. Review the dedicated gallery, storage, and Log Analytics workspace ownership. If any is shared, stop:
   this demo must not destroy shared resources.
5. Deliberately remove `prevent_destroy` from the gallery's Terraform lifecycle
   in a reviewed teardown change; this is never part of a routine deployment.
6. Produce and review a destroy plan:

```powershell
terraform -chdir=infrastructure plan -destroy -out=destroy.tfplan
# Review EVERY resource, especially the resource group, gallery, storage and Log Analytics workspace.
terraform -chdir=infrastructure apply destroy.tfplan
```

For an existing group (`create_resource_group=false`), Terraform does not own/delete
the group itself. The separate backend and provisioning identity are outside the
demo lifecycle and remain until explicitly retired by their owners. Destroying
the staging account also destroys its records; export them first. Export any
required logs before destroying the Log Analytics workspace. GitHub history
and workflow evidence are not deleted by any cleanup code.
