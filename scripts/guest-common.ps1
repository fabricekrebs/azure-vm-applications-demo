Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-CatalogPackage {
    $package = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
    foreach ($entry in $package.files.PSObject.Properties) {
        $path = Join-Path $PSScriptRoot $entry.Name
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) {
            throw "Package integrity check failed: $($entry.Name)"
        }
    }
    return $package.application
}

function Get-CatalogDirectory {
    param([Parameter(Mandatory = $true)]$Application)
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    $administrators = New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')
    $acl.SetOwner($administrators)
    foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
        $identity = New-Object System.Security.Principal.SecurityIdentifier($sid)
        $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
            $identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    $path = $env:ProgramData
    foreach ($part in @('VmAppCatalog', $Application.id, $Application.version)) {
        $path = Join-Path $path $part
        if (Test-Path -LiteralPath $path) {
            if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Refusing reparse-point cache directory: $path"
            }
        } else {
            [void](New-Item -ItemType Directory -Path $path)
        }
        Set-Acl -LiteralPath $path -AclObject $acl
    }
    return $path
}

function Assert-CatalogSigner {
    param([string]$Path, [string]$Publisher)
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne $Publisher) {
        throw "Untrusted installer signature: $Path"
    }
}

function Invoke-CatalogInstaller {
    param([string]$Path, [string]$Arguments, [string]$LogDirectory, [int]$TimeoutSeconds = 7200)
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        $process = Start-Process -FilePath $Path -ArgumentList $Arguments -PassThru -NoNewWindow
        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            # Do not terminate shared msiexec or installer services by name.
            Stop-Process -Id $process.Id -ErrorAction Continue
            throw "Installer timed out. Inspect child processes and logs before retrying: $LogDirectory"
        }
        $process.WaitForExit()
        $code = $process.ExitCode
        if ($code -eq 1618 -and $attempt -lt 3) { Start-Sleep -Seconds 30; continue }
        if ($code -notin @(0, 3010, 1641)) { throw "Installer failed with exit code $code. Logs: $LogDirectory" }
        if ($code -in @(3010, 1641)) {
            "Reboot required; installer exit code $code" | Set-Content -LiteralPath (Join-Path $LogDirectory 'reboot-required.txt')
            Write-Output "Reboot required. No restart will be initiated by this package." | Out-Host
            return 3010
        }
        return 0
    }
}

function Get-ChromeRegistration {
    $paths = @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
               'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall')
    $products = @(foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path) {
            Get-ChildItem -LiteralPath $path | Get-ItemProperty
        }
    })
    return @($products |
        Where-Object { $_.PSObject.Properties['DisplayName'] -and $_.DisplayName -eq 'Google Chrome' -and
            $_.PSObject.Properties['Publisher'] -and $_.Publisher -eq 'Google LLC' -and
            $_.PSChildName -match '^\{[0-9A-Fa-f-]{36}\}$' })
}

function Get-SsmsInstance {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { return @() }
    Assert-CatalogSigner -Path $vswhere -Publisher 'Microsoft Corporation'
    $json = & $vswhere -products Microsoft.VisualStudio.Product.SSMS -all -format json -utf8
    if ($LASTEXITCODE -ne 0) { throw "vswhere failed: $LASTEXITCODE" }
    return @($json | Out-String | ConvertFrom-Json)
}
