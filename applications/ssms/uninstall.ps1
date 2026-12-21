. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
. (Join-Path $PSScriptRoot 'instances.ps1')
$logs = Get-CatalogDirectory -Application $app
Write-SsmsMaintenanceLog $logs "Starting SSMS uninstall for gallery revision $($app.version)"
try {
    Assert-SsmsRebootCompleted $logs
    $code = Invoke-SsmsPackageRemoval $app $logs
} catch {
    Write-SsmsMaintenanceLog $logs "SSMS uninstall failed: $($_.Exception.Message)"
    throw
}
if ($code -eq 3010) { Stop-SsmsForReboot $logs }
exit $code
