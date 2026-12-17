. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$target = Join-Path $env:ProgramFiles 'Microsoft SQL Server Management Studio 22\Release'
$instances = @(Get-SsmsInstance | Where-Object {
    $_.installationPath -eq $target -and $_.isComplete -and
    $_.catalog.productDisplayVersion -eq $app.productVersion
})
if ($instances.Count -eq 1) { Write-Output "Detected SSMS $($app.productVersion)"; exit 0 }
Write-Output 'Approved complete SSMS instance not detected'
exit 1
