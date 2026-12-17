. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$target = Join-Path $env:ProgramFiles 'Microsoft SQL Server Management Studio 22\Release'
$instances = @(Get-SsmsInstance | Where-Object { $_.installationPath -eq $target })
if ($instances.Count -eq 0) { Write-Output 'SSMS instance is absent'; exit 0 }
if ($instances.Count -ne 1 -or $instances[0].catalog.productDisplayVersion -ne $app.productVersion) {
    throw 'Refusing to remove a different or ambiguous SSMS version'
}
$logs = Get-CatalogDirectory -Application $app
$installer = Join-Path $logs 'layout\vs_SSMS.exe'
if (-not (Test-Path -LiteralPath $installer)) { throw 'Approved offline layout cache is missing' }
if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $app.installer.sha256) {
    throw 'Cached bootstrapper differs from approved hash'
}
Assert-CatalogSigner -Path $installer -Publisher 'Microsoft Corporation'
$code = Invoke-CatalogInstaller -Path $installer `
    -Arguments "uninstall --installPath `"$target`" --quiet --wait --norestart --noWeb --noUpdateInstaller" -LogDirectory $logs
if ($code -eq 0 -and @(Get-SsmsInstance | Where-Object { $_.installationPath -eq $target }).Count -ne 0) {
    throw 'SSMS instance remains after uninstall'
}
# Keep approved cache, logs, shared runtimes, other instances and user data intact.
exit $code
