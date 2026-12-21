. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
. (Join-Path $PSScriptRoot 'instances.ps1')
$logs = Get-CatalogDirectory -Application $app
Assert-SsmsRebootCompleted $logs
$owner = Get-SsmsOwner $logs
if (-not $owner -or $owner.Product -ne (ConvertTo-SsmsVersion $app.productVersion).ToString()) {
    Write-Output 'No SSMS instance owned by this package product version; nothing removed'
    exit 0
}
$owned = @(Get-SsmsModernInstance | Where-Object { $_.Id -eq $owner.Id })
if ($owned.Count -eq 0) { Write-Output 'Owned SSMS instance is absent'; exit 0 }
if ($owned.Count -ne 1 -or $owned[0].Product.ToString() -ne $owner.Product) {
    throw 'Refusing to remove a different or ambiguous SSMS version'
}
if ((Invoke-SsmsRemoval $owned[0] $logs) -eq 3010) { Stop-SsmsForReboot $logs }
if (@(Get-SsmsModernInstance | Where-Object Id -eq $owner.Id).Count) {
    throw 'Owned SSMS instance remains after uninstall'
}
Remove-Item -LiteralPath (Get-SsmsOwnershipPath $logs)
exit 0
