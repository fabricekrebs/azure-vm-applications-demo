# Reproducible setup runbook

All commands are explicit operator actions, not automatically executed by this
repository. Use PowerShell from the repository root unless stated otherwise.
Do not enable publication until manifests, governance, identities and environment
protection are ready.

## 1. Prepare and validate the catalog

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\validate-manifest.py --allow-placeholders
.\.venv\Scripts\python.exe scripts\download-installer.py --application ssms
$layout = Join-Path $env:TEMP ('ssms-' + [guid]::NewGuid().ToString('N').Substring(0,8))
.\.venv\Scripts\python.exe scripts\prepare-layout.py --installer .\downloads\ssms\vs_SSMS.exe --layout $layout
```

Follow [vendor verification](vendor-verification.md) to review the resulting SSMS
core editor inventory and approve `layoutSha256` through a PR. Acquire on an
isolated Windows builder with at least 60 GB free disk; repeat on another clean
builder before approval. Confirm the gallery wrapper ZIP fits the 2 GiB gallery
limit and test installation without Microsoft package-server access. The full
verified layout is a separate ZIP stored in the dedicated private layout
container, not sent to the gallery.

Refresh Chrome through a reviewed release if its rolling URL no longer matches.
Then run strict validation with **no** placeholder override:

```powershell
.\.venv\Scripts\python.exe scripts\validate-manifest.py
```

Commit release inputs before running release packaging. Uncommitted bytes cannot
be presented as a verified Git release. Never commit installers, layouts, generated
packages, state, credentials or runtime logs.

## 2. Configure actual GitHub governance

An administrator signs into `gh` using their normal approved account (no token is
put in source). Set the destination explicitly:

```powershell
$repo = 'fabricekrebs/azure-vm-applications-demo' # Replace for a customer import.
.\.venv\Scripts\python.exe scripts\configure-github.py --repository $repo
# After reviewing the dry-run rules:
.\.venv\Scripts\python.exe scripts\configure-github.py --repository $repo --execute
gh api "repos/$repo/rulesets"
```

The script creates or updates only `governed-catalog-main`, reads it back and
verifies configured invariants. It preserves unrelated rulesets. The source
repository's active ruleset ID at implementation was **29814079**; use returned IDs
in other repositories. Its required check is **Validate catalog** from the GitHub
Actions integration. With no bypass actors, the current admin cannot push around
the PR requirement.

In **Settings > Rules > Rulesets > governed-catalog-main**, verify:

- Target branch `main`, active enforcement, no bypass actors.
- Require PR, one independent approving review, dismiss stale approvals, require
  approval after the most recent reviewable push, resolve review threads.
- Require **Validate catalog**, branches up to date; block deletion and force push.
- Once a real team is in CODEOWNERS, enable **Require review from Code Owners**.
  CODEOWNERS does not itself enforce approval and an author cannot self-approve.

Add a second trusted collaborator/reviewer with the appropriate permission.
If the GitHub plan/visibility cannot enforce these controls, stop here or move
the demo to a supported repository. Do not claim documentation enforces a rule.

In **Settings > Environments**, create exactly:

| Environment | Identity | Protection |
|---|---|---|
| `publication` | Terraform-created publisher UAMI | Required independent reviewer; prevent self-review; only `main` |
| `terraform-plan` | Separate provisioning UAMI | Trusted operator reviewer; only `main` |
| `terraform-apply` | Separate provisioning UAMI | Required independent reviewer; prevent self-review; only `main` |

Under each environment's deployment branch rules choose **Selected branches and
tags > Add rule > Branch > main**. Do not allow arbitrary branches or matching
tags. Disable administrator bypass where the plan offers that control. Never
execute privileged PR code with `pull_request_target`.

## 3. Discover the exact OIDC subject

```powershell
$oidc = gh api "repos/$repo/actions/oidc/customization/sub" | ConvertFrom-Json
$oidc
$prefix = $oidc.sub_claim_prefix
```

For this source repository, GitHub returned:

```text
use_default: true
use_immutable_subject: true
sub_claim_prefix: repo:fabricekrebs@49933831/azure-vm-applications-demo@1500771666
```

The publication federated subject is that prefix plus
`:environment:publication`, **not** the older name-only subject.
For older repositories that omit `sub_claim_prefix` and explicitly use the
documented legacy default, derive `repo:OWNER/REPOSITORY` from the exact canonical
repository name. If a custom `include_claim_keys` template is active, inspect it
and configure a matching explicit federation; do not guess. This Terraform stack
expects the standard repository/environment template with a verified prefix.
A rename/transfer or OIDC-template change requires a separately reviewed federation
update.

## 4. Bootstrap a separate remote Terraform state store

Choose unique state account names compliant with Azure naming. The state store
must **not** be inside the stack being provisioned/destroyed:

```powershell
$subscription = 'YOUR_SUBSCRIPTION_ID'
$stateGroup = 'YOUR_SEPARATE_STATE_RESOURCE_GROUP'
$stateAccount = 'YOUR_GLOBALLY_UNIQUE_STATE_ACCOUNT'
az login
az account set --subscription $subscription
az group create --name $stateGroup --location swedencentral
az storage account create --name $stateAccount --resource-group $stateGroup --location swedencentral --sku Standard_LRS --kind StorageV2 --allow-blob-public-access false --allow-shared-key-access false --min-tls-version TLS1_2
$stateId = az storage account show --name $stateAccount --resource-group $stateGroup --query id -o tsv
$operatorId = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee-object-id $operatorId --assignee-principal-type User --role 'Storage Blob Data Contributor' --scope $stateId
# Wait for RBAC propagation; do not enable account keys to work around delays.
az storage container create --account-name $stateAccount --name tfstate --auth-mode login
```

Tenant policies may require an administrator for role assignments and resource
creation. For an operator using a service principal, use its principal object ID,
not `signed-in-user`. Enable state-store versioning/soft-delete and appropriate
network/audit policy for repeatable use.

## 5. Provision the foundation locally with explicit approval

```powershell
az provider register --namespace Microsoft.Compute --wait
az provider register --namespace Microsoft.Storage --wait
az provider register --namespace Microsoft.ManagedIdentity --wait
az provider register --namespace Microsoft.OperationalInsights --wait
if (-not (Test-Path infrastructure\terraform.tfvars)) {
    Copy-Item infrastructure\terraform.tfvars.example infrastructure\terraform.tfvars
}
if (-not (Test-Path infrastructure\backend.tf)) {
    Copy-Item infrastructure\backend.tf.example infrastructure\backend.tf
}
```

Edit `terraform.tfvars`: set `subscription_id`, `github_repository`,
`github_oidc_subject_prefix`, and all customer names/regions. If `backend.tf`
already points at your deployed state account/container, keep it; otherwise set
the separate state account/container. Do not enable `use_oidc` for interactive
local CLI auth; Actions generates its own OIDC backend configuration.

```powershell
terraform -chdir=infrastructure fmt -check -recursive
terraform -chdir=infrastructure init -reconfigure -input=false
terraform -chdir=infrastructure validate
terraform -chdir=infrastructure plan -out=demo.tfplan
# Review names, scopes, account settings and role assignments before proceeding.
terraform -chdir=infrastructure apply demo.tfplan
$outputs = terraform -chdir=infrastructure output -json github_variables | ConvertFrom-Json
```

Using an existing group: set `create_resource_group=false` and its name. The stack
still creates a **dedicated** gallery, storage, identities, and Log Analytics
workspace within it. Never point it at an existing shared gallery or workspace.
For separate monitoring configuration, use the `log_analytics_workspace_id`
Terraform output. Local state without a backend is acceptable only
for isolated initial development; migrate with `terraform init -migrate-state`
after a separate state-store bootstrap.

Terraform's dedicated publisher identity is not the provisioning identity. Its
federation uses the exact publication environment subject and
`api://AzureADTokenExchange`. The gallery has a separate ingestion identity.

## 6. Set Actions configuration variables

```powershell
$outputs.PSObject.Properties | ForEach-Object {
    gh variable set $_.Name --repo $repo --body ([string]$_.Value)
    if ($LASTEXITCODE) { throw "Failed to set $($_.Name)" }
}
gh variable set OIDC_SUBJECT_PREFIX --repo $repo --body $prefix
gh variable set PUBLICATION_ENABLED --repo $repo --body 'false'
```

The output includes `AZURE_LAYOUT_CONTAINER` and `AZURE_LAYOUT_CONTAINER_URL`
for SSMS, along with `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_GALLERY`,
`AZURE_STORAGE_ACCOUNT`, `AZURE_CONTAINER`, `AZURE_LOCATION`, and the ingestion
identity ID. These are configuration identifiers, not credentials.

Optionally set `WINDOWS_PACKAGING_RUNNER` to a trusted Windows runner label with
sufficient disk. Never use that privileged/private runner for untrusted PR checks;
validation stays on GitHub-hosted Windows. Review runner persistence and isolation.

## 7. Optional OIDC provisioning workflows

Initial infrastructure/state bootstrap is intentionally outside the application
publisher. To automate later Terraform updates, create a **separate** UAMI in a
bootstrap group not destroyed by this demo. An authorized administrator runs:

```powershell
$bootstrapGroup = 'YOUR_BOOTSTRAP_RESOURCE_GROUP'
$tfIdentity = 'id-vmapps-terraform'
az identity create --name $tfIdentity --resource-group $bootstrapGroup --location swedencentral
$tfPrincipal = az identity show --name $tfIdentity --resource-group $bootstrapGroup --query principalId -o tsv
$tfClient = az identity show --name $tfIdentity --resource-group $bootstrapGroup --query clientId -o tsv
$demoGroupId = az group show --name $outputs.AZURE_RESOURCE_GROUP --query id -o tsv
az role assignment create --assignee-object-id $tfPrincipal --assignee-principal-type ServicePrincipal --role Contributor --scope $demoGroupId
az role assignment create --assignee-object-id $tfPrincipal --assignee-principal-type ServicePrincipal --role 'User Access Administrator' --scope $demoGroupId
az role assignment create --assignee-object-id $tfPrincipal --assignee-principal-type ServicePrincipal --role 'Storage Blob Data Contributor' --scope $stateId
foreach ($environment in @('terraform-plan','terraform-apply')) {
    az identity federated-credential create --name "github-$environment" --identity-name $tfIdentity --resource-group $bootstrapGroup --issuer 'https://token.actions.githubusercontent.com' --subject "${prefix}:environment:$environment" --audiences 'api://AzureADTokenExchange'
    if ($LASTEXITCODE) { throw "Federation failed: $environment" }
}
gh variable set TERRAFORM_CLIENT_ID --repo $repo --body $tfClient
gh variable set TF_STATE_RESOURCE_GROUP --repo $repo --body $stateGroup
gh variable set TF_STATE_STORAGE_ACCOUNT --repo $repo --body $stateAccount
gh variable set TF_STATE_CONTAINER --repo $repo --body 'tfstate'
gh variable set TF_STATE_KEY --repo $repo --body 'vmapps-demo.tfstate'
```

These are elevated provisioning permissions, never granted to the publisher. A
production design can separate read-only plan from apply roles further. The
bootstrap example assumes the foundation already exists and the initial state
is in this backend. Creating a different resource group requires additional
subscription-scope authorization.

For custom foundation settings, add matching `TF_VAR_*` environment mappings to
both trusted Terraform workflows (or approved, non-secret defaults in variables.tf).
The workflows deliberately do not load untrusted PR variable files into a
privileged job. Dispatch **Terraform plan** on `main`; review logs. Then separately
dispatch **Terraform apply** on `main`, type `APPLY`, and obtain environment approval.
The apply job generates and immediately applies its saved plan only after those
explicit authorizations. It never uses an artifact produced by a PR.

PR Terraform jobs always run formatting/init-without-backend/validation, but not a
credentialed plan. To plan a proposed PR, a trusted operator must inspect its code
and run `terraform plan` locally with approved credentials/backend access. Do not
give forked PRs state access.

## 8. First application publication

1. Complete both strict manifests, test Windows behavior, configure the branch
   rules and reviewers, and merge the initial repository with publication disabled.
2. Verify the gallery UAMI role assignment and allow Azure RBAC propagation.
3. With `PUBLICATION_ENABLED=false`, run **Actions > Verify publication access >
   Run workflow** on `main` and get the required `publication` environment
   approval. This verifies publisher OIDC login, gallery read and private staging
   container listing without uploading a package or publishing a version. It
   does not verify gallery ingestion, publication or replication. After it
   passes, set `PUBLICATION_ENABLED=true` only when authorized to publish.
   No cloud call occurs merely from setting it.
4. In GitHub **Actions > Publish applications > Run workflow**, select branch
   `main` and application `chrome`. The selected commit must have approved release
   inputs. Obtain environment approval. Repeat for SSMS after layout approval.
5. Inspect SHA checks, package evidence, OIDC login, publication resource ID,
   separate intent/receipt records and completed regional replication.

```powershell
gh variable set PUBLICATION_ENABLED --repo $repo --body 'true'
gh workflow run publish-applications.yml --repo $repo --ref main -f application=chrome
```

For subsequent releases, increase the gallery version, approve a PR and merge.
The push workflow detects the complete before/after range, not just `HEAD^`.
To pause automatic publication without blocking manual releases, set
`PUBLICATION_ON_PUSH=false` and leave `PUBLICATION_ENABLED=true`. Manually
dispatch with one application selected. Unset the push flag to resume automation.
Documentation-only and validation-only changes do not publish. Source policy
changes select the affected applications, and shared packaging/runtime changes
select all applications. Changed release inputs require appropriate version
increments. Each matrix entry has independent failure status and concurrency.

An authorized local publication is also possible after a committed build:

```powershell
$env:GITHUB_REPOSITORY = $repo
$env:AZURE_SUBSCRIPTION_ID = $outputs.AZURE_SUBSCRIPTION_ID
.\.venv\Scripts\python.exe scripts\download-installer.py --application chrome
.\.venv\Scripts\python.exe scripts\build-package.py --application chrome
$version = (Get-Content applications\chrome\application.yaml | Select-String '  version:').Line.Split('"')[1]
# Preview validates all package/provenance checks but makes no Azure calls:
.\.venv\Scripts\python.exe scripts\publish-application.py --application chrome --version $version --resource-group $outputs.AZURE_RESOURCE_GROUP --gallery $outputs.AZURE_GALLERY --storage-account $outputs.AZURE_STORAGE_ACCOUNT --container $outputs.AZURE_CONTAINER --location $outputs.AZURE_LOCATION
# Add --execute ONLY after explicitly authorizing publication with a permitted Azure CLI identity.
```

For automation use OIDC, not an interactive login or client secret. The script uses
Azure CLI's current authenticated identity and checks the explicit subscription,
repository, manifest, current commit and ZIP provenance. No script deploys to VMs.
