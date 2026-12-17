. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$installed = @(Get-ChromeRegistration | Where-Object { $_.PSChildName -eq $app.installer.productCode })
$exe = Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'
if ($installed.Count -eq 1 -and (Test-Path -LiteralPath $exe) -and
    [version](Get-Item -LiteralPath $exe).VersionInfo.ProductVersion -eq [version]$app.productVersion) {
    Write-Output "Detected Google Chrome $($app.productVersion)"
    exit 0
}
Write-Output "Approved Chrome product/version not detected"
exit 1
