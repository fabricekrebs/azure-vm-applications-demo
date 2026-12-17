# Vendor evidence and release approval

Verified on **2026-12-17** using official downloads, SHA256, Windows Authenticode
and installer metadata. These checks do not replace vendor trust or licensing
review and do not prove a successful installation.

## Chrome Enterprise

- [Google bundle guidance](https://support.google.com/chrome/a/answer/7650032)
- [Google deployment guidance](https://support.google.com/chrome/a/answer/7650247)
- Official x64 MSI:
  `https://dl.google.com/dl/chrome/install/googlechromestandaloneenterprise64.msi`
- Downloaded MSI ProductVersion: `159.0.8154.113`.
- ProductCode: `{3BB9EA8C-8ED1-32BE-B987-81824D84FA03}`.
- Authenticode: Valid, signer `Google LLC`.
- SHA256: `530d3deb436dda7d8f83c03a86043b31023d1dff9f853000916467630a3fe6b9`.
- Gallery release mapping: `159.8154.113`; vendor version is separately preserved.

The Google URL is rolling, not an immutable version archive. Every build checks
both its approved hash and MSI identity. If it changes, publication **fails**;
there is no "accept latest" or automatic hash refresh. Reacquire from the official
source, inspect signature/identity, review licensing and security, select an
increasing gallery version and approve a PR. Prepare releases shortly before a
customer demo and preserve already-approved Azure gallery versions as fallback.

Installation: Windows Installer `/i "<msi>" /qn /norestart ALLUSERS=1 /L*v "<log>"`.
Removal: `/x {approved-product-code} /qn /norestart /L*v "<log>"`. No `Win32_Product`
enumeration (which can trigger repair), no blind DisplayName wildcard uninstall,
and no removal of a subsequently updated unrelated version. Chrome auto-update
settings are deliberately not changed; govern those separately if needed.

## SSMS 22

- [Release history and fixed bootstrappers](https://learn.microsoft.com/ssms/release-history)
- [Command-line parameters](https://learn.microsoft.com/ssms/install/command-line-parameters)
- [Command-line examples](https://learn.microsoft.com/ssms/install/command-line-examples)
- [Offline layouts](https://learn.microsoft.com/ssms/install/create-offline)
- [Offline certificates](https://learn.microsoft.com/ssms/install/install-certificates)
- [System requirements](https://learn.microsoft.com/ssms/system-requirements)
- [Support policy](https://learn.microsoft.com/ssms/support-policy)

The official `https://aka.ms/ssms/22/release/vs_SSMS.exe` channel resolved to
`22.13.2` during verification. The manifest pins the resulting direct URL and
verified digest below, **not** the evergreen link:

```text
https://download.visualstudio.microsoft.com/download/pr/9c7f87fc-cb71-46b9-8031-d25fdb20ff5a/fd3976d6ffb56ce127a0a9025c8b7d2fa49e0f8610c81ca1417a50c4afc545d3/vs_SSMS.exe
SHA256: fd3976d6ffb56ce127a0a9025c8b7d2fa49e0f8610c81ca1417a50c4afc545d3
ProductVersion: 22.13.2
Authenticode: Valid, Microsoft Corporation
```

A bootstrapper alone is **not** an offline installer. The build downloads a complete
layout with documented `--layout <path> --lang en-US --all --quiet --wait`, performs
`--verify`, and, if verification exits with `1603`, tries Microsoft's `--fix`
once to redownload missing or corrupt files before running `--verify` again.
If repair or the second verification fails, no digest is emitted. Keep the
failed layout and `%TEMP%\dd_*.log` files for diagnosis; start the next build
with a new empty directory. The script also checks `Catalog.json`
productDisplayVersion and the layout bootstrapper's approved hash. The generated
`Response.json` alone is normalized to remove builder-local paths; signed
catalogs stay untouched.

### Approve the layout

```powershell
.\.venv\Scripts\python.exe scripts\download-installer.py --application ssms
$layout = Join-Path $env:TEMP ('ssms-' + [guid]::NewGuid().ToString('N').Substring(0,8))
.\.venv\Scripts\python.exe scripts\prepare-layout.py --installer .\downloads\ssms\vs_SSMS.exe --layout $layout
```

The command prints the SHA256 of canonical `{relative-path: file-sha256}` inventory
and writes `<layout-path>-inventory.json` beside the layout directory. Keep the
absolute layout path shorter than 80 characters; the release builder automatically
uses a fresh short temporary directory instead of the checkout path. Review the complete
inventory, catalog version, URLs/trust of vendor framework acquisition, optional
components, licensing and disk requirements. Repeat using a different **empty**
layout path on a clean builder and compare inventories. No binaries enter Git.
Replace `installer.layoutSha256` with the reviewed digest. Keep the inventory as
review evidence outside Git if it is too large; a digest alone is not evidence
that a human reviewed it.

Some servicing/layout-generation metadata can change between acquisitions. An
unexpected change is a deliberate release blocker, not an excuse to omit files
from the inventory. Diagnose it, capture repeatable approved bytes, or approve
an increasing package version. If the vendor retires this release, select a
supported fixed bootstrapper and reapprove all hashes.

For initial setup, approve this missing digest before the first merge. If the
placeholder version was already committed to the PR base, increment the gallery
version (for example `22.13.3`) while preserving productVersion `22.13.2`; this is
a **packaging revision**, not a claim that Microsoft shipped that product version.

### Guest installation

The package includes the entire layout. Installation calls its approved
`vs_SSMS.exe` with `--quiet --wait --norestart --noWeb --noUpdateInstaller`,
an explicit instance path, en-US, and local channel/catalog files. Updates use the
`update` verb for that exact instance. No network package acquisition is allowed
on the VM. Missing prerequisites or an installer self-update requirement produce
a failure. The persistent channel points to the local approved cache.

Detection uses signed `vswhere.exe`, product `Microsoft.VisualStudio.Product.SSMS`,
the exact instance path, `isComplete` and `catalog.productDisplayVersion`. It does
not compare SSMS's product version to the unrelated bootstrapper FileVersion or
Visual Studio engine version. Uninstall uses the approved cached bootstrapper's
documented `uninstall --installPath ...` verb and refuses another product version.
Shared components, Visual Studio, other SSMS instances and user data remain.

For both products, exit 0 succeeds; 3010/1641 mean reboot required; 1618 retries
up to three times. Other failures/timeouts remain failures. No script forces a
reboot or kills processes by name. Reboot-required success is logged and marked
under ProgramData; an operator must reboot and run detection in a later extension.
