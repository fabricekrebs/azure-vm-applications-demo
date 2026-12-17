. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
$target = Join-Path $env:ProgramFiles 'Microsoft SQL Server Management Studio 22\Release'
$instances = @(Get-SsmsInstance | Where-Object { $_.installationPath -eq $target })
if ($instances.Count -gt 1) { throw 'Ambiguous SSMS instance' }
if ($instances.Count -eq 1) {
    $current = [version]$instances[0].catalog.productDisplayVersion
    if ($current -gt [version]$app.productVersion) { throw 'Refusing to downgrade newer SSMS' }
    if ($current -eq [version]$app.productVersion -and $instances[0].isComplete) { exit 0 }
}
foreach ($arch in @('x86', 'x64')) {
    $keys = @("HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\$arch",
              "HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\$arch")
    $found = $false
    foreach ($key in $keys) {
        if ((Test-Path -LiteralPath $key) -and (Get-ItemProperty -LiteralPath $key).Installed -eq 1) {
            $found = $true
        }
    }
    if (-not $found) {
        throw "Preinstall approved Visual C++ v14 runtime ($arch); this package never downloads prerequisites"
    }
}
$net = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full'
if ($net.Release -lt 528040) { throw 'Preinstall .NET Framework 4.8 or later' }
$logs = Get-CatalogDirectory -Application $app
$layout = Join-Path $logs 'layout'
if (Test-Path -LiteralPath $layout) {
    $package = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
    foreach ($entry in $package.files.PSObject.Properties | Where-Object { $_.Name.StartsWith('layout/') }) {
        $cached = Join-Path $layout $entry.Name.Substring(7)
        if (-not (Test-Path -LiteralPath $cached) -or
            (Get-FileHash -LiteralPath $cached -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) {
            throw "Prior layout cache is incomplete or modified: $cached. Inspect logs before removing this version's cache."
        }
    }
    Write-Output 'Reusing verified offline layout from the previous attempt'
} else {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'layout') -Destination $layout -Recurse
}
$installer = Join-Path $layout 'vs_SSMS.exe'
Assert-CatalogSigner -Path $installer -Publisher 'Microsoft Corporation'
$channel = Join-Path $layout 'ChannelManifest.json'
$catalog = Join-Path $layout 'Catalog.json'
$arguments = "--installPath `"$target`" --quiet --wait --norestart --noWeb --noUpdateInstaller " +
    "--addProductLang en-US --channelUri `"$channel`" --installChannelUri `"$channel`" --installCatalogUri `"$catalog`""
if ($instances.Count -eq 1) { $arguments = "update $arguments" }
# Setup writes dd_* logs under the caller's TEMP directory.
$oldTemp = $env:TEMP
$oldTmp = $env:TMP
try {
    $env:TEMP = $logs
    $env:TMP = $logs
    $code = Invoke-CatalogInstaller -Path $installer -Arguments $arguments -LogDirectory $logs
} finally {
    $env:TEMP = $oldTemp
    $env:TMP = $oldTmp
}
$found = @(Get-SsmsInstance | Where-Object { $_.installationPath -eq $target -and $_.isComplete -and
    $_.catalog.productDisplayVersion -eq $app.productVersion })
if ($found.Count -ne 1 -and $code -ne 3010) { throw 'SSMS post-install detection failed' }
exit $code
