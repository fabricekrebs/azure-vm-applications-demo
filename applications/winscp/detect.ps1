param([switch]$Library)
. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$msi = New-Object -ComObject WindowsInstaller.Installer

function ConvertTo-MsiVersion([string]$Version) {
    if ($Version -notmatch '^[0-9]+(\.[0-9]+){1,3}$') { throw "Invalid MSI version: $Version" }
    return [version](($Version.Split('.') + @('0', '0'))[0..3] -join '.')
}

function Test-ApprovedProduct {
    $product = $app.installer.productCode
    if ($msi.ProductState($product) -ne 5) { return $false }
    if ($msi.ProductInfo($product, 'AssignmentType') -ne '1' -or
        (ConvertTo-MsiVersion $msi.ProductInfo($product, 'VersionString')) -ne
        (ConvertTo-MsiVersion $app.productVersion)) {
        throw "Installed MSI $product does not match the approved machine-wide product version"
    }
    return $true
}

if (-not $Library) {
    if (Test-ApprovedProduct) { Write-Output "Detected $($app.displayName)"; exit 0 }
    Write-Output "Approved MSI product/version not detected"
    exit 1
}
