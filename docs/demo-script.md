# Live customer demonstration - 24 minutes

## Before the session (not part of the 24 minutes)

Complete [setup](setup.md), strict manifest approval, authorized provisioning,
real publication/replication of **both** apps and disposable Windows smoke tests.
Resolve all placeholders. Validate the selected SSMS support lifecycle and update
the pinned release if required. Rehearse on the customer's region/network/runner.

Have two browser windows signed into independent authorized GitHub accounts (or a
second reviewer present). Prepare a PR changing a legitimate increasing gallery
version, or a separately preapproved PR with passing checks. A packaging-only
version increment can demonstrate release identity without inventing a vendor
release: change only `application.version`, preserve `productVersion` and approved
installer hashes. Do not alter source/hash arbitrarily just to make a demo change.
Verify Google's rolling MSI still matches before the event.

Keep GitHub Actions, the Azure gallery and a known completed run open in tabs.
SSMS full-layout acquisition/replication can exceed five minutes; prepublish both
apps and stage the live PR/approval before the session if necessary. Fallbacks
must be clearly labeled earlier evidence, not portrayed as the live operation.
Never disable checks, forge an approval or make blobs anonymous to rescue timing.

## Scene 1 - Introduce the problem (2 minutes)

**Screen:** repository README business problem and Mermaid architecture.

**Say:** Organizations struggle with inconsistent installation methods,
uncontrolled versions, manual packaging, limited traceability and standardization.

> Instead of managing application packages manually, we define and govern the
> application lifecycle through GitHub.

Explain the boundary: this demo publishes reusable software artifacts; it does not
roll them out to VMs. GitHub governs definitions, Azure stores the deployable bytes.

**Expected:** audience can distinguish governance from artifact distribution.
**Fallback:** use the architecture page if Mermaid is not rendered.

## Scene 2 - Show the GitHub catalog (3 minutes)

**Screens:** GitHub Code:
`applications/chrome/application.yaml`,
`applications/ssms/application.yaml`, and each `install.ps1`.

Highlight vendor product version versus three-part gallery release, exact URL,
SHA256, Windows/x64, target `swedencentral`, owner and installation entrypoints.
Show SSMS's approved full-layout digest and the source policy.

**Say:** This is the authoritative approved desired state. A hash locks exact
bytes; it does not by itself prove safety. SSMS is packaged offline so the VM
does not download an unreviewed newer product at installation time.

**Expected:** both manifests have no placeholders.
**Fallback:** if not approved, explicitly show validation rejecting SSMS and
present this as a validation-only demo, not a completed publication demo.

## Scene 3 - Propose a change (3 minutes)

**Screens/actions:** GitHub Code branch selector > create feature branch from
main; edit a safe, increasing gallery packaging version; commit; Compare & pull
request. Prefer a genuinely newly verified vendor release if prepared beforehand.
Open Files changed and Actions/checks.

For example, derive the next free gallery patch from the current approved release;
do not reuse a version already published. A package revision changes
`application.version`, not vendor `productVersion`.

**Say:** Every change is reviewed before release. Schema, version, official
source, script references, PowerShell syntax, tests and Terraform checks run
without Azure credentials. We cannot change install behavior and reuse a version.

**Expected:** `Validate catalog` runs and passes.
**Fallback:** show the prepared equivalent PR/check run and identify its commit.

## Scene 4 - Review and approval (3 minutes)

**Screens:** PR Checks, Files changed, Reviews, and
Settings > Rules > Rulesets > governed-catalog-main.

Show one required approving reviewer, fresh approval, required `Validate catalog`,
no bypass actors, and protected main. Have the **second authorized account**
approve; resolve discussions; merge.

**Say:** A push is not automatically proof of approval. These active GitHub rules,
not documentation alone, make the merge a controlled release event. The author
cannot approve their own PR.

**Expected:** independently approved merge into main.
**Fallback:** merge the preapproved PR, or show the earlier approved merge if a
reviewer is unavailable. Do not self-approve or bypass controls.

## Scene 5 - Automated publication (5 minutes)

**Screens:** Actions > Publish applications > new main run > affected app matrix
entry. Approve the publication environment from the authorized reviewer account.

Show validation, official download, SHA256, Authenticode/identity checks, packaging,
OIDC login, private staging, gallery creation, and regional verification. Show that
only affected apps were selected and a failed app would not label another as failed
or successful incorrectly.

Open the job summary/JSON provenance: version resource ID, ZIP digest and commit.
Explain the intent record and completed receipt; retrying the original commit is
idempotent and conflicting bytes fail.

**Expected:** replicated version, no VM deployment.
**Fallback:** leave the real run visible if still building/replicating. Open a
clearly labeled prepublished successful run for **both Chrome and SSMS**; do not
pretend a queued job or `Succeeded` provisioning without replication is complete.

## Scene 6 - Verify in Azure (4 minutes)

**Screens:** Azure portal > Azure Compute Galleries > `acg_vmapps_demo` >
Applications > `GoogleChrome` and `SQLServerManagementStudio` > Versions.

Show separate definitions, Windows support, selected versions, target regions,
replication status and tags (`source-commit`, repository, version, digest).
Open the dedicated staging account's container to show private access and separate
publication records, not anonymous URLs.

**Say:** Azure Compute Gallery hosts and replicates these deployable artifacts.
Applications are available for later deployment without rebuilding a Windows VM
image. GitHub is not the physical binary distribution store.

**Expected:** all requested replica regions show completed state.
**Fallback:** use the known completed versions, identify them explicitly and keep
the live run's pending/failure state honest.

## Scene 7 - Explain traceability (2 minutes)

**Screens:** PR merge commit, its Actions run, downloaded JSON provenance, and
matching Azure tags/record/receipt.

Trace:

```text
Approved Git Commit -> GitHub Actions Run -> Verified Package
                    -> Azure VM Application Version
```

Show that the final package SHA256 is stored outside the ZIP to avoid circular
self-hashing and independently from resource tags. The first run's provenance is
preserved even when the same commit is safely rerun.

**Say:** GitHub governs the definition and release process; Azure provides the
deployable artifact. Administrative access is still powerful and must be audited.

**Fallback:** use the prepared matching commit/run/version evidence chain.

## Scene 8 - Closing message (2 minutes)

**Screen:** README architecture and optional deployment-extension page.

Summarize standardized definitions, governed changes, automated publication,
versioned reusable artifacts and separation from infrastructure/fleet deployment.
Mention explicit approval for Terraform apply and cleanup; nothing is destroyed
after the presentation. Do not run VM deployment commands.

Finish with:

> GitHub defines what software is approved and how it is packaged. Azure Compute
> Gallery makes that approved software available for consistent deployment across
> Azure virtual machines.
