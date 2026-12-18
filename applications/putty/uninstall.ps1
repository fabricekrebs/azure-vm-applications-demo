. (Join-Path $PSScriptRoot 'detect.ps1') -Library
if (-not (Test-ApprovedProduct)) { Write-Output 'Approved MSI product is absent; nothing to remove'; exit 0 }
$logs = Get-CatalogDirectory -Application $app
$log = Join-Path $logs 'uninstall.log'
$code = Invoke-CatalogInstaller -Path "$env:SystemRoot\System32\msiexec.exe" `
    -Arguments "/x $($app.installer.productCode) /qn /norestart /L*v `"$log`"" -LogDirectory $logs
if ($code -eq 0 -and (Test-ApprovedProduct)) { throw "Approved MSI remains installed: $log" }
exit $code
