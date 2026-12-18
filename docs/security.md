# Security and governance boundaries

## Separation of duties

| Identity/control | Scope and purpose |
|---|---|
| GitHub reviewer | Approves a PR; cannot be the PR author or last pusher for required approval |
| Publication UAMI | Custom create/read-only gallery application/version control-plane role; Blob Data Contributor scoped to staging container |
| Gallery ingestion UAMI | Only staging storage account; documented ingestion role, no subscription/VM permissions |
| Provisioning identity | Separate Contributor + role-administration permissions on dedicated group; separate state access |
| Environment reviewers | Authorize cloud workflow execution on protected `main` |

The publication role cannot manage VMs, delete versions, modify the gallery or
grant RBAC. Blob Data Contributor includes deletion/overwrite abilities even
though publication code uses create-only uploads and records. Narrow this data
role further after validating SDK lease/read/upload operations if production
policy requires stronger separation. Cleanup needs a separate authorized operator.

Microsoft's current gallery-managed-identity ingestion documentation explicitly
requires **Storage Blob Data Contributor at the storage account**. This demo uses
that supported baseline, rather than claiming untested Reader-only ingestion
works. This is broader than a read-only conceptual responsibility. Reader-only or
container-scoped ingestion must be Azure-verified before changing it. The account
is dedicated to this demo, with no unrelated data.

## OIDC, not long-lived secrets

OIDC issuer is `https://token.actions.githubusercontent.com`, audience
`api://AzureADTokenExchange`. Use GitHub's actual repository subject prefix
(including immutable IDs where enabled) and the exact environment suffix.
Environment subjects do not themselves restrict branch, so environment branch
protection is essential. No `AZURE_CLIENT_SECRET`, account keys, long-lived SAS or
repository contents write permissions are used.

The top-level workflow permission is `contents: read`; only authorized cloud jobs
request `id-token: write`. PR jobs have no Azure login, no state backend access and
no OIDC permission. They never use `pull_request_target`. Terraform privileged
jobs only dispatch against protected main. Restrict Actions to trusted full-SHA
pins and review pin/dependency updates like code. Dependency registry compromise
is still a risk; pinned versions alone are not end-to-end software provenance.

## Staging network and access

- The tenant operator owns the `SecurityControl` resource-group tag. Terraform
  neither sets nor removes it; policy exceptions are managed outside this stack.
- Anonymous blob access is disabled at account and container.
- Shared Key authentication is disabled; the provider uses Entra authentication.
- TLS 1.2+, HTTPS, blob versioning and seven-day soft-delete are configured.
- The default endpoint is network-public **but authentication-private** for hosted
  runners. This is not equivalent to a private endpoint.
- For network isolation, supply a private-network trusted runner, disable public
  access and add the required private endpoint/DNS/network configuration separately.
  Test gallery trusted-service ingestion against the selected network policy.
  No unsupported claim of firewall bypass is made by this Terraform stack.
- No SAS is stored in gallery properties. The attached gallery UAMI reads the
  plain blob URL through supported managed-identity ingestion.

## Approval, hashes and authenticity

SHA256 proves content equality to a reviewed digest, not that the content is safe
or genuinely supplied by a vendor. PR approval is a human governance event, not a
malware scan. The download allowlist, HTTPS, redirect validation, valid expected
Authenticode signer, installer identity and offline SSMS layout digest provide
multiple checks but do not eliminate supply-chain attacks or compromised vendors.
Review vendor licensing, support lifecycle, revocation status, vulnerabilities and
customer controls separately.

Repository hygiene rejects common installer/key/state files and recognized token
patterns. It is not a comprehensive secret scanner or antivirus product. Enable
GitHub secret scanning/push protection/dependency alerts where available.

Published content identity is recorded separately from tags. Final SHA256,
repository, commit, version and release fingerprint are stored in create-only
records, with storage versioning. The implementation never overwrites a conflicting
release, even if Azure's API technically permits updates. A storage administrator
can still alter records or break leases; Azure administrators can change resources.
Use Azure Activity Logs, data-access diagnostics and independently retained audit
records for stronger production guarantees. Audit diagnostic destinations and
tamper-resistant retention are not provisioned automatically.

## Windows scope and maintenance

Guest scripts execute elevated through the VM Application manager. They trust only
the verified package, use explicit commands and secure their ProgramData cache to
SYSTEM/Administrators. They do not execute arbitrary registry uninstall strings,
enumerate `Win32_Product`, download online prerequisites, remove shared components,
force reboot or kill processes by name. Windows prerequisites must be preapproved.

Chrome auto-updates can change the installed vendor version independently of the
catalog unless customer policy governs them. The demo does not silently disable
vendor security updates. Detection/removal therefore fail/refuse when the installed
version is no longer the approved one, rather than misrepresenting state.

## GitHub plan limitations

Rulesets/environments vary by plan and repository visibility. Verify active
settings with the API and UI, not just files. For the source public repository the
main ruleset was applied and verified with **no bypass actors**. Environment
reviewers and cloud identities still require operator setup. If required controls
are unavailable, keep `PUBLICATION_ENABLED` unset/false and demonstrate validation
only, or use a repository/plan that supports enforced governance.
