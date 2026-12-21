# GitHub-governed Azure VM Application catalog

Define approved Windows software in Git, review it through pull requests, and publish
verified packages as **Azure Compute Gallery VM Applications**. No workflow deploys
applications to virtual machines.

**GitHub is the authoritative definition and approval history. Azure Blob Storage
stages private packages. Azure Compute Gallery stores, replicates and distributes
the published deployment artifacts.** A merge is a governed release event only when
the repository's actual ruleset and environment controls are enabled.

## What business problem does this solve?

Manual packaging, inconsistent installation scripts and uncontrolled software
versions make fleet standardization difficult. This catalog ties each approved
application release to a reviewed definition, exact vendor installer bytes, a Git
commit, an Actions run, a verified ZIP digest and a gallery version.

## Implementation and verification status

| Area | Status |
|---|---|
| Chrome Enterprise x64 | Official MSI signature, ProductVersion `159.0.8154.113`, ProductCode and SHA256 reverified on 2026-12-18. Gallery version `159.8154.114` is a packaging revision of this same installer; `159.8154.113` remains available. |
| SSMS x64 | Official `22.13.2` bootstrapper resolved to a pinned direct URL; Microsoft signature, version and SHA256 verified on 2026-12-17. Catalog revision `22.13.10` keeps the approved core editor layout and improves [older-instance discovery, setup logging, and owned-instance removal](docs/vendor-verification.md#guest-installation). |
| SSMS offline layout | Both the all-components and core-only combined ZIPs exceeded Azure's 2 GiB gallery limit. The gallery package is now a wrapper; a dedicated private Blob container retains the complete approved layout for VM managed-identity downloads. |
| PuTTY | Historical demo definition for PuTTY `0.83` (x64 MSI). It lacks later security fixes and is excluded from Azure's `latest` selection. Use only on isolated demo VMs with no production credentials or data. |
| WinSCP upgrade demo | Use the same `WinSCP` application for `6.5.7` (excluded from `latest`) and the `6.7.2` upgrade. [Pin both versions for a repeatable demo](docs/deployment-extension.md#winscp-upgrade-demo). Use an isolated VM without a newer WinSCP installed. |
| Dedicated Azure update | Gallery revisions Chrome `159.8154.115`, SSMS `22.13.5`, WinSCP `6.7.1001`, and PuTTY `0.83.1001` add a dedicated update command without changing any vendor installer. |
| Local checks | Python tests, real Chrome ZIP integrity, PowerShell syntax, workflow lint and Terraform static validation are recorded in [validation](docs/validation.md). |

| Azure infrastructure/publication/replication | Foundation deployed in Sweden Central. Application publication and replication have not been executed. |
| Windows install/update/remove | **Not executed.** Requires disposable supported Windows test VMs, offline prerequisites and an authorized smoke test. |
| GitHub governance | GitHub currently rejects ruleset verification for this private repository. Do not merge or enable publication until enforceable branch rules and environment protections are confirmed. |

This is executable implementation code, not fabricated evidence of a cloud release.
No application versions have been published and no VMs have been deployed.

## Architecture

```mermaid
flowchart TD
  A[GitHub: application YAML, scripts, Terraform] --> B[Pull request]
  B --> C[Schema, source, version, hygiene and test checks]
  C --> D[Independent approval and protected main merge]
  D --> E[GitHub Actions: approved installer and hash verification]
  E --> F[Deterministic ZIP and separate build provenance]
  F --> G[OIDC publication identity]
  G --> H[Private authenticated Blob staging]
  H --> I[Gallery ingestion managed identity]
  I --> J[Azure Compute Gallery application versions]
  J --> K[Regional replication verified]
  K --> L[Available for later VM deployment - out of scope]
```

See [architecture and resource ownership](docs/architecture.md).

## Quick start

Read [prerequisites](docs/prerequisites.md), then follow the complete
[setup runbook](docs/setup.md). Commands below use PowerShell from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\validate-manifest.py --allow-placeholders
.\.venv\Scripts\python.exe scripts\check-repository.py
terraform -chdir=infrastructure init -backend=false -input=false
terraform -chdir=infrastructure fmt -check -recursive
terraform -chdir=infrastructure validate
```

`--allow-placeholders` is only a scaffolding inspection mode. It is **never** used
by PR checks or publication. Complete SSMS approval before expecting a green PR:

```powershell
.\.venv\Scripts\python.exe scripts\download-installer.py --application ssms
$layout = Join-Path $env:TEMP ('ssms-' + [guid]::NewGuid().ToString('N').Substring(0,8))
.\.venv\Scripts\python.exe scripts\prepare-layout.py --installer .\downloads\ssms\vs_SSMS.exe --layout $layout
# Review the inventory and repeat on a clean Windows builder.
# Set installer.layoutSha256 to the approved digest in application.yaml.
.\.venv\Scripts\python.exe scripts\validate-manifest.py
```

Use a Windows builder with PowerShell 7 and enough disk for the entire SSMS layout.
The guest scripts use Windows PowerShell 5.1. Preparation downloads files; it does
not install SSMS on the builder. Do not commit any downloaded binaries or layout.

### Provision foundation (authorized operator only)

```powershell
if (-not (Test-Path infrastructure\terraform.tfvars)) {
    Copy-Item infrastructure\terraform.tfvars.example infrastructure\terraform.tfvars
}
gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub
# Edit subscription_id, github_repository and github_oidc_subject_prefix in terraform.tfvars.
# For repeatable use: configure a SEPARATE pre-existing remote state store first.
if (-not (Test-Path infrastructure\backend.tf)) {
    Copy-Item infrastructure\backend.tf.example infrastructure\backend.tf
    # Edit the new backend.tf with that state store's names.
}
az login
az account set --subscription YOUR_SUBSCRIPTION_ID
az provider register --namespace Microsoft.Compute --wait
az provider register --namespace Microsoft.Storage --wait
az provider register --namespace Microsoft.ManagedIdentity --wait
az provider register --namespace Microsoft.OperationalInsights --wait
terraform -chdir=infrastructure init -reconfigure
terraform -chdir=infrastructure plan -out=demo.tfplan
# Review the plan before this explicit authorization:
terraform -chdir=infrastructure apply demo.tfplan
terraform -chdir=infrastructure output -json github_variables
```

The demo defaults to a new `rg-vmapp-dev-swc-001-demo` resource group in Sweden
Central (`swedencentral`), which is also the replica region in both manifests.
Set the subscription in your ignored `terraform.tfvars`.

The foundation includes `law-vmapp-dev-swc-001-demo`, a dedicated Log Analytics
workspace with pay-as-you-go ingestion and 30-day retention. It does not collect
VM or gallery logs by itself; data collection is configured separately.

There is **no** automatic apply on application merges. Local state is for isolated
development only. Remote state and workflow OIDC bootstrap are detailed in
[setup](docs/setup.md). AzureRM `5.16.x`, AzAPI `2.x`, and all resolved versions are
locked. AzAPI owns the gallery because AzureRM's gallery resource lacks identity.

### Configure GitHub governance and OIDC

```powershell
.\.venv\Scripts\python.exe scripts\configure-github.py --repository OWNER/REPOSITORY
# Review, then explicitly apply and read back the actual GitHub ruleset:
.\.venv\Scripts\python.exe scripts\configure-github.py --repository OWNER/REPOSITORY --execute
```

In **Settings > Environments**, create `publication`, `terraform-plan` and
`terraform-apply`, restrict deployments to `main`, require an independent reviewer,
and prevent self-review. Update `CODEOWNERS` to real customer owners with write
access. The ruleset requires an approving reviewer, fresh approval, resolved
threads and the GitHub Actions `Validate catalog` check; direct pushes, force
pushes, deletion and bypass are restricted. CODEOWNER approval is optional until a
real team is configured; enable it in the ruleset for customer use.

In **Settings > Secrets and variables > Actions > Variables**, set:

| Variable | Value/source |
|---|---|
| `AZURE_CLIENT_ID` | Terraform `azure_client_id` (publication identity) |
| `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | Terraform outputs |
| `AZURE_RESOURCE_GROUP`, `AZURE_GALLERY` | Terraform `resource_group`, `gallery` |
| `AZURE_STORAGE_ACCOUNT`, `AZURE_CONTAINER`, `AZURE_LOCATION` | Terraform outputs |
| `OIDC_SUBJECT_PREFIX` | Exact GitHub `sub_claim_prefix`; **may contain immutable IDs** |
| `PUBLICATION_ENABLED` | Leave unset/`false` until all controls and infrastructure are ready; then `true` |
| `WINDOWS_PACKAGING_RUNNER` | Optional trusted Windows runner label with ample disk for SSMS; defaults to `windows-2025` |
| `TERRAFORM_CLIENT_ID` | Separate operator-bootstrapped provisioning identity |
| `TF_STATE_RESOURCE_GROUP`, `TF_STATE_STORAGE_ACCOUNT`, `TF_STATE_CONTAINER`, `TF_STATE_KEY` | Separate remote backend |

Client, tenant and subscription IDs are identifiers, not client secrets. No client
secret, storage key or SAS token is needed. Terraform creates the publication
federation with the **actual subject prefix** and `:environment:publication`.
Initial provisioning identity and state-store creation require elevated bootstrap
permissions; see [security](docs/security.md).

GitHub plan/visibility restrictions can prevent rulesets or environment approvals.
The configuration script fails visibly on denied/unsupported API calls. **Do not
enable publication or present an enforced-governance demo without these controls.**

## Application definitions and release identity

```yaml
schemaVersion: "1.0"
application:
  # See applications/chrome/application.yaml for the full, schema-validated definition.
  id: google-chrome
  version: "159.8154.115"       # Three gallery integers, each <= 2147483647.
  productVersion: "159.0.8154.113" # Vendor identity, checked from the real installer.
```

Both full manifests include installer source and SHA256, reviewed PowerShell
entrypoints, Windows/x64, target regions and owner/environment metadata. The
separate source policy rejects unknown applications, non-HTTPS URLs, arbitrary
hosts, unexpected redirects and URL credentials. Adding an application requires a
new folder and a reviewed source policy, not another publication workflow.

Changes to an application's files, effective source policy, or shared
packaging/runtime inputs require an increasing gallery version. Unrelated policy
entries and validation-only changes do not force a new version. Build provenance
still captures the full inputs; rerun the original release commit to resume a
previous publication. A packaging revision does not imply a new vendor version.

## Publication workflow and first release

1. Complete both strict manifests, review installer evidence and test on Windows.
2. Provision the foundation explicitly, set variables and protect environments.
3. Keep `PUBLICATION_ENABLED=false` while merging the initial repository through
   an approved PR; then enable it. Run **Actions > Publish applications > Run
   workflow > main > chrome** for the first Chrome release. Repeat for SSMS after
   its layout approval. Future affected application merges publish automatically.
4. The matrix revalidates the exact commit, downloads and verifies approved bytes,
   verifies Authenticode/product identity, builds the ZIP, signs in with OIDC,
   uploads privately, creates a new gallery version and waits for **all** regions.
5. Inspect the resource ID/digest/commit in the job summary and preserved JSON
   provenance. A failed matrix entry stays failed independently of other entries.

The gallery ZIP contains `install.ps1`, `upgrade.ps1`, `uninstall.ps1`,
`detect.ps1`, `guest-common.ps1`, and `package-manifest.json`. Azure maps its
update action to `upgrade.ps1`, which uses the packaged installer and preserves
the app's version checks, exit codes, and reboot handling. SSMS keeps its
installer and complete layout in a separate private ZIP referenced by the
gallery wrapper; the MSI packages include their installers.
A ZIP cannot contain its own final SHA256 without a circular
definition: the final digest, commit, run ID and timestamp live in the separate
`.provenance.json` build manifest. No timestamps or run IDs are embedded in the ZIP.

The publisher creates a write-once intent record before version creation and a
completed receipt after replication. Same-commit reruns with identical digests
resume/skip without overwriting; conflicting content or provenance fails. **Rerun
the original workflow**, not a later unrelated commit with the same version.
An interrupted indefinite blob lease requires explicit operator recovery.

### Verify in Azure portal

Open **Azure Compute Galleries > acg_vmapps_demo > Applications**. Select
**GoogleChrome** and **SQLServerManagementStudio**, open each version, and inspect
Windows OS, target regions, replication status, source commit and package tags.
The public staging endpoint still requires Entra authentication; it is not an
anonymous container. Gallery artifacts remain deployable after staging cleanup.

## Repository structure

```text
.github/
  CODEOWNERS
  copilot-instructions.md
  pull_request_template.md
  rulesets/main.json
  workflows/
    validate-applications.yml
    publish-applications.yml
    terraform-plan.yml
    terraform-apply.yml
applications/
  chrome/{application.yaml,install.ps1,upgrade.ps1,uninstall.ps1,detect.ps1}
  ssms/{application.yaml,install.ps1,upgrade.ps1,uninstall.ps1,detect.ps1}
  winscp/{application.yaml,install.ps1,upgrade.ps1,uninstall.ps1,detect.ps1}
  winscp-legacy/{application.yaml,install.ps1,upgrade.ps1,uninstall.ps1,detect.ps1}
  putty/{application.yaml,install.ps1,upgrade.ps1,uninstall.ps1,detect.ps1}
infrastructure/
  {main,providers,variables,outputs,versions}.tf
  .terraform.lock.hcl
  terraform.tfvars.example
  backend.tf.example
scripts/
  catalog.py
  validate-manifest.py
  detect-changes.py
  download-installer.py
  verify-installer.ps1
  prepare-layout.py
  package.py
  build-package.py
  guest-common.ps1
  source-policy.json
  azure_publication.py
  publish-application.py
  verify-publication.py
  configure-backend.py
  configure-github.py
  check-repository.py
  cleanup.py
schemas/application.schema.json
tests/
  conftest.py
  test_manifest.py
  test_versioning.py
  test_packaging.py
  test_change_detection.py
  test_publication.py
  test_cleanup.py
docs/
  architecture.md
  prerequisites.md
  setup.md
  security.md
  vendor-verification.md
  validation.md
  demo-script.md
  troubleshooting.md
  cleanup.md
  deployment-extension.md
.gitattributes
.gitignore
requirements.txt
requirements-dev.txt
README.md
```

## Customer demonstration and cleanup

Follow the [24-minute live demo](docs/demo-script.md), including a preapproved PR,
prepublished fallback versions and a separate reviewer. Never weaken controls to
make the demo fit its time slot.

[Cleanup](docs/cleanup.md) defaults to a read-only inventory/dry run and requires
`--execute` plus the exact version resource ID. No resources are destroyed after
the demo automatically. Terraform's gallery deletion guard must be deliberately
removed for a separately reviewed destroy of demo-owned infrastructure.

## Known limitations

- SSMS layout digest approval and all live Azure/Windows verification remain
  prerequisites, not claimed successes. Full layouts can take longer than a demo
  slot and may need a larger trusted runner.
- SSMS support follows the vendor's current release policy; recheck before later
  demos and update via a reviewed release, never substitute a newer installer silently.
- Google's MSI URL rolls forward; a changed file causes a hash failure. Approve a
  new source snapshot/version before the demo. Do not disable checksum checks.
- Chrome auto-update policy is not changed. A subsequent vendor update can change
  detection; uninstall refuses to remove a version other than the approved one.
- SSMS requires preinstalled approved VC++ x86/x64 runtimes, .NET 4.8 and trusted
  certificates. Missing dependencies fail, never download on the VM.
- Reboot-required exits create a marker and are translated for the VM Application
  agent; a later operator reboot and detection are required. No forced restart.
- The baseline uses authenticated public storage endpoints for hosted runners,
  not private endpoints. See security guidance for private-network runners.
- Version immutability is enforced by code, blob leases and separate records,
  not tamper-proof against Azure subscription administrators. RBAC and audit
  logging remain essential. SHA256 and approval do not prove software authenticity.
- PR Terraform jobs are unprivileged static validation. Live plans require a
  trusted operator or manually dispatched protected-main job.

## Official references

- [VM Applications](https://learn.microsoft.com/azure/virtual-machines/vm-applications)
- [Packaging](https://learn.microsoft.com/azure/virtual-machines/vm-applications-create-app-package)
- [Publication and manageActions](https://learn.microsoft.com/azure/virtual-machines/vm-applications-how-to)
- [Version REST API](https://learn.microsoft.com/rest/api/compute/gallery-application-versions/create-or-update)
- [Managed-identity ingestion](https://learn.microsoft.com/azure/virtual-machines/vm-applications-publish-with-managed-identity)
- [Managed identity overview](https://learn.microsoft.com/entra/identity/managed-identities-azure-resources/overview)
- [GitHub OIDC in Azure](https://docs.github.com/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure)
- [OIDC subject reference](https://docs.github.com/actions/reference/security/oidc)
- [AzureRM resources](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs)
- [AzAPI resource](https://registry.terraform.io/providers/Azure/azapi/latest/docs/resources/resource)
- [GitHub rulesets](https://docs.github.com/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)
- [Vendor evidence and commands](docs/vendor-verification.md)
