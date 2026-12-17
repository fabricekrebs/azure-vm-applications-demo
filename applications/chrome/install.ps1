. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$exe = Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'
if (Test-Path -LiteralPath $exe) {
    $current = [version](Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
    if ($current -gt [version]$app.productVersion) { throw 'Refusing to downgrade a newer Chrome installation' }
    if ($current -eq [version]$app.productVersion) {
        $match = @(Get-ChromeRegistration | Where-Object { $_.PSChildName -eq $app.installer.productCode })
        if ($match.Count -eq 1) { exit 0 }
        throw 'Same Chrome version exists but is not the approved machine-wide MSI product'
    }
}
$installer = Join-Path $PSScriptRoot $app.installer.fileName
Assert-CatalogSigner -Path $installer -Publisher 'Google LLC'
$logs = Get-CatalogDirectory -Application $app
$log = Join-Path $logs 'install.log'
$code = Invoke-CatalogInstaller -Path "$env:SystemRoot\System32\msiexec.exe" `
    -Arguments "/i `"$installer`" /qn /norestart ALLUSERS=1 /L*v `"$log`"" -LogDirectory $logs
$process = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -ArgumentList "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$(Join-Path $PSScriptRoot 'detect.ps1')`"" `
    -Wait -PassThru -NoNewWindow
if ($process.ExitCode -ne 0 -and $code -ne 3010) { throw 'Chrome post-install detection failed' }
exit $code
