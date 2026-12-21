. (Join-Path $PSScriptRoot 'detect.ps1') -Library
$target = ConvertTo-MsiVersion $app.productVersion
$property = [Reflection.BindingFlags]::GetProperty
$related = $msi.GetType().InvokeMember('RelatedProducts', $property, $null, $msi,
    @('{029F9450-CFEF-4408-A2BB-B69ECE29EB18}'))
$count = $related.GetType().InvokeMember('Count', $property, $null, $related, $null)
for ($i = 0; $i -lt $count; $i++) {
    $product = $related.GetType().InvokeMember('Item', $property, $null, $related, @($i))
    if ($msi.ProductState($product) -eq 5) {
        $version = ConvertTo-MsiVersion $msi.ProductInfo($product, 'VersionString')
        if ($version -gt $target -or ($version -eq $target -and $product -ne $app.installer.productCode)) {
            throw "Refusing to replace unapproved MSI $product at version $version"
        }
    }
}
if (Test-ApprovedProduct) { exit 0 }
$path = Join-Path $PSScriptRoot $app.installer.fileName
Assert-CatalogSigner -Path $path -Publisher $app.publisher
$logs = Get-CatalogDirectory -Application $app
$log = Join-Path $logs 'install.log'
$code = Invoke-CatalogInstaller -Path "$env:SystemRoot\System32\msiexec.exe" `
    -Arguments "/i `"$path`" /qn /norestart ALLUSERS=1 /L*v `"$log`"" -LogDirectory $logs
if ($code -eq 0 -and -not (Test-ApprovedProduct)) { throw "Approved MSI missing after installation: $log" }
exit $code
