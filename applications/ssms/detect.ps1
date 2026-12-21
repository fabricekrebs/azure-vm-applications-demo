. (Join-Path $PSScriptRoot 'guest-common.ps1')
$app = Get-CatalogPackage
. (Join-Path $PSScriptRoot 'instances.ps1')
$target = ConvertTo-SsmsVersion $app.productVersion
$instance = Get-SsmsModernInstance | Where-Object { $_.Product -ge $target -and (Test-SsmsHealthy $_) } |
    Sort-Object Product -Descending | Select-Object -First 1
if ($instance) { Write-Output "Detected SSMS $($instance.Product) at $($instance.Path)"; exit 0 }
Write-Output 'No healthy SSMS instance at or above the approved product version'
exit 1
