. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$match = @(Get-ChromeRegistration | Where-Object { $_.PSChildName -eq $app.installer.productCode })
if ($match.Count -eq 0) { Write-Output 'Approved MSI product is absent; nothing to remove'; exit 0 }
if ($match.Count -ne 1) { throw 'Ambiguous Chrome product registration' }
$exe = Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'
if ((Test-Path -LiteralPath $exe) -and
    [version](Get-Item -LiteralPath $exe).VersionInfo.ProductVersion -ne [version]$app.productVersion) {
    throw 'Chrome changed since publication; refusing to remove a different version'
}
$logs = Get-CatalogDirectory -Application $app
$log = Join-Path $logs 'uninstall.log'
$code = Invoke-CatalogInstaller -Path "$env:SystemRoot\System32\msiexec.exe" `
    -Arguments "/x $($app.installer.productCode) /qn /norestart /L*v `"$log`"" -LogDirectory $logs
if ($code -eq 0 -and @(Get-ChromeRegistration | Where-Object { $_.PSChildName -eq $app.installer.productCode }).Count -ne 0) {
    throw 'Chrome MSI product remains registered after uninstall'
}
exit $code
