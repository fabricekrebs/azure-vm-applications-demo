# Prerequisites

## Local engineering and approval

- Git, Python 3.13, PowerShell 7, Azure CLI, GitHub CLI and Terraform >=1.10,<2.
  The checked workflow uses Terraform 1.17.3 and locks provider versions.
- Windows builder for Authenticode, MSI metadata and SSMS layout generation.
  Reserve at least 60 GB free disk for full layout, ZIP, caches and logs; measure
  actual requirements for the selected release. Do not execute installers on a
  shared workstation to test guest behavior.
- Internet access to approved Google/Microsoft sources and Terraform/Python/Actions
  registries. TLS inspection must preserve trusted signatures; never bypass TLS.
- A second authorized GitHub reviewer. Authors cannot approve their own PRs.
- Real write-capable CODEOWNERS and customer acceptance of vendor licenses,
  distribution terms, selected SSMS support lifecycle and software authenticity.

## Azure bootstrap

- An explicitly selected Azure subscription and permission to register Compute,
  Storage and ManagedIdentity resource providers.
- For initial provisioning: Contributor plus Role Based Access Control
  Administrator at the dedicated resource-group scope. Creating custom role
  definitions may require Owner or User Access Administrator at an appropriate
  parent scope. Creating the resource group itself requires subscription scope.
  Remove bootstrap elevation after setup.
- A separate Azure Storage backend, with Blob Data Contributor for Terraform
  operators/workflow identity. Do not store state inside the stack being destroyed.
- Availability/quota for Compute Gallery, managed identities and Storage in
  Sweden Central and every configured replica region.
- A trusted runner with storage network access. The default authenticated public
  endpoint works with hosted runners; network-isolated accounts need private
  runners and corresponding Azure network configuration.

## GitHub

- Admin permission to apply rulesets and manage Actions/environments.
- Plan/repository visibility supporting required rules and environment protection.
  Public repositories generally expose these controls; private/internal repos may
  require a paid plan. Treat API rejection or unavailable approvals as a blocker,
  not evidence that a YAML file enforces governance.
- Permission for Actions OIDC and the exact configured federated subject. Newer
  repositories can use immutable owner/repository IDs in `sub`.

## Future Windows smoke test (not executed automatically)

Use a disposable supported x64 Windows Server 2022/2025 desktop-experience VM,
current guest agent and Windows PowerShell 5.1. Follow SSMS's current OS support
matrix. Preinstall approved .NET Framework 4.8+, VC++ v14 x86/x64 runtimes, and
trusted Microsoft root/intermediate certificates. Ensure disk for the persistent
offline layout as well as installed components. These prerequisites belong in
the baseline image or their own governed application packages, not opportunistic
installer downloads.
