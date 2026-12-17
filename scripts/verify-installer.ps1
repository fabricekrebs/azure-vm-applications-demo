param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string]$ApplicationManifest,
    [Parameter(Mandatory = $true)][string]$Signer
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$app = (Get-Content -LiteralPath $ApplicationManifest -Raw | ConvertFrom-Json).application
$signature = Get-AuthenticodeSignature -LiteralPath $Path
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne $Signer) {
    throw "Invalid Authenticode signature or signer for $Path"
}
if ($app.installer.type -eq 'msi') {
    $installer = New-Object -ComObject WindowsInstaller.Installer
    $database = $installer.OpenDatabase((Resolve-Path -LiteralPath $Path).Path, 0)
    foreach ($pair in @(@('ProductVersion', $app.productVersion), @('ProductCode', $app.installer.productCode))) {
        $view = $database.OpenView("SELECT ``Value`` FROM ``Property`` WHERE ``Property``='$($pair[0])'")
        $view.Execute()
        if ($view.Fetch().StringData(1) -ne $pair[1]) { throw "MSI $($pair[0]) differs from approved manifest" }
        $view.Close()
    }
} else {
    $version = (Get-Item -LiteralPath $Path).VersionInfo.ProductVersion
    if ($version -ne $app.productVersion) { throw "Bootstrapper version $version differs from approved manifest" }
}
