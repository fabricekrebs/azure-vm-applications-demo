. (Join-Path $PSScriptRoot 'guest-common.ps1')

function Invoke-SsmsSetup {
    param($Application, [string]$Logs, [string]$Target, [bool]$Update)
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
    $layout = Get-SsmsLayout -Application $Application -Logs $Logs
    $installer = Join-Path $layout 'vs_SSMS.exe'
    Assert-CatalogSigner -Path $installer -Publisher 'Microsoft Corporation'
    $channel = Join-Path $layout 'ChannelManifest.json'
    $catalog = Join-Path $layout 'Catalog.json'
    $arguments = "--installPath `"$target`" --quiet --wait --norestart --noWeb --noUpdateInstaller " +
        "--addProductLang en-US --channelUri `"$channel`" --installChannelUri `"$channel`" --installCatalogUri `"$catalog`""
    if ($Update) {
        $arguments = "update $arguments"
    } else {
        $arguments += ' --add Microsoft.VisualStudio.Component.CoreEditor'
    }
    # Setup writes dd_* logs under the caller's TEMP directory.
    $oldTemp = $env:TEMP
    $oldTmp = $env:TMP
    try {
        $env:TEMP = $Logs
        $env:TMP = $Logs
        return Invoke-CatalogInstaller -Path $installer -Arguments $arguments -LogDirectory $Logs
    } finally {
        $env:TEMP = $oldTemp
        $env:TMP = $oldTmp
    }
}

$app = Get-CatalogPackage
. (Join-Path $PSScriptRoot 'instances.ps1')
. (Join-Path $PSScriptRoot 'layout.ps1')
$logs = Get-CatalogDirectory -Application $app
Write-SsmsMaintenanceLog $logs "Starting SSMS install/upgrade for gallery revision $($app.version)"
try {
    Assert-SsmsRebootCompleted $logs
    $code = Invoke-SsmsMaintenance $app $logs
} catch {
    Write-SsmsMaintenanceLog $logs "SSMS maintenance failed: $($_.Exception.Message)"
    throw
}
if ($code -eq 3010) { Stop-SsmsForReboot $logs }
exit $code
