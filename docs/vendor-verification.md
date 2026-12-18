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
- Gallery release `159.8154.114` is a packaging revision of `159.8154.113`,
  retaining the same verified installer bytes and vendor product version.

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

## WinSCP and PuTTY historical demo releases

On 2026-12-18, the last three stable releases in vendor order were
[WinSCP `6.7.2`, `6.7.1`, `6.7`](https://winscp.net/eng/docs/history)
and [PuTTY `0.85`, `0.84`, `0.83`](https://www.chiark.greenend.org.uk/~sgtatham/putty/changes.html).
The catalog pins the third in each list. Both miss later security fixes:
use explicit gallery versions only in isolated test VMs, with no production
credentials, data, or connections to untrusted hosts. Do not use these releases
as a production baseline.

| Gallery version | Vendor evidence | Verified MSI |
| --- | --- | --- |
| WinSCP `6.7.0` | [Vendor release notes and SHA256](https://winscp.net/download/WinSCP-6.7-ReadMe.txt), [official SourceForge file](https://sourceforge.net/projects/winscp/files/WinSCP/6.7/WinSCP-6.7.msi/download) | ProductVersion `6.7`, ProductCode `{4AA55A86-5225-4762-B9E9-DB089914BAAE}`, valid Martin P&#345;ikryl signature. Vendor MSI is 32-bit and runs on x64 Windows. |
| PuTTY `0.83.0` | [Official release](https://www.chiark.greenend.org.uk/~sgtatham/putty/releases/0.83.html), [vendor SHA256 list](https://the.earth.li/~sgtatham/putty/0.83/sha256sums) | ProductVersion `0.83.0.0`, ProductCode `{ED41CD4E-33BB-400C-AB20-B09388DC83EF}`, valid Simon Tatham signature, x64 MSI. |

Both hashes matched the vendor lists. The WinSCP archive can redirect to a
reviewed SourceForge mirror only for the same file path; the MSI must still
match the pinned SHA256 and identity. Both packages use machine-wide silent MSI
install/removal without automatic restart. They refuse to replace a newer
related MSI or uninstall a different product code. Guest installation remains
untested.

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
layout for the selected core editor with
`--layout <path> --lang en-US --add Microsoft.VisualStudio.Component.CoreEditor --quiet --wait`, performs
`--verify`, and, if verification exits with `1603`, tries Microsoft's `--fix`
once to redownload missing or corrupt files before running `--verify` again.
Verification and repair receive the same component and language selection;
omitting `--add` would target all components.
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

Approve any changed core layout digest before merging. Catalog revision
`22.13.7` is a **packaging revision** for vendor product version `22.13.2`;
it retains the approved installer and layout digest and shortens the guest cache path.

### SSMS 22 private Blob layout

The full en-US layout for SSMS `22.13.2` produced a roughly 3.9 GB ZIP. Azure
rejected it: [the VM Application package limit is 2 GB](https://learn.microsoft.com/en-us/azure/virtual-machines/vm-applications#considerations-and-current-limits-for-vm-applications).
The publisher rejects oversized ZIPs locally rather than sending them to Azure.

The core-editor candidate also exceeded the limit: the combined ZIP was
2,227,335,414 bytes. The build therefore creates two ZIPs: a small gallery
wrapper and a separate, complete core-editor layout. The publisher uploads the
layout under an immutable version-and-digest Blob name in `vm-app-layouts`,
verifies the stored bytes, and then publishes the wrapper. Keep the layout Blob
for as long as a published wrapper may need it; it is not temporary gallery
staging. Neither ZIP belongs in Git.

The VM must be able to reach the storage endpoint and use its **system-assigned
managed identity** with `Storage Blob Data Reader` on the layout container.
The wrapper obtains a Storage token via Azure Instance Metadata Service,
downloads the pinned Blob, verifies its ZIP and file digests, and only then
runs the offline installer. The gallery replicates the wrapper, not the layout.
This keeps Microsoft package downloads out of the guest install but does not
support a VM with no network path to Blob Storage.

### Guest installation

The private Blob includes the entire selected layout. Fresh installation selects
the same core editor as the builder. Installation calls its approved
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
