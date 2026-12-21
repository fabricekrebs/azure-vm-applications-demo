$script:SsmsReleaseChannel = 'SSMS.22.SSMS.Release'
$script:SsmsPolicyKey = 'SOFTWARE\VmAppCatalog\SSMS'

function ConvertTo-SsmsVersion {
    param([string]$Value)
    if ($Value -notmatch '^\d+(\.\d+){1,3}$') { throw "Invalid SSMS version: '$Value'" }
    $parts = @($Value.Split('.'))
    while ($parts.Count -lt 4) { $parts += '0' }
    return [version]($parts -join '.')
}

function Get-SsmsPath {
    param([string]$Path)
    if ($Path -notmatch '^[A-Za-z]:\\' -or $Path -match '["\x00-\x1f]') {
        throw "Invalid local SSMS path: '$Path'"
    }
    $resolved = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if ($resolved.Length -le 2) { throw "Refusing an SSMS path at the drive root: '$Path'" }
    return $resolved
}

function Get-SsmsModernInstance {
    $installer = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer'
    $vswhere = Join-Path $installer 'vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere -PathType Leaf)) {
        $state = Join-Path $env:ProgramData 'Microsoft\VisualStudio\Packages\_Instances'
        if ((Test-Path -LiteralPath $installer) -or (Test-Path -LiteralPath $state)) {
            throw 'SSMS discovery unavailable: Visual Studio Installer state exists but vswhere.exe is missing'
        }
        return
    }
    Assert-CatalogSigner -Path $vswhere -Publisher 'Microsoft Corporation'
    $oldEncoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        $json = & $vswhere -products Microsoft.VisualStudio.Product.SSMS -all -prerelease -format json -utf8 | Out-String
        if ($LASTEXITCODE -ne 0) { throw "vswhere failed: $LASTEXITCODE" }
    } finally {
        [Console]::OutputEncoding = $oldEncoding
    }
    ConvertFrom-SsmsVswhereJson $json
}

function ConvertFrom-SsmsVswhereJson {
    param([string]$Json)
    $Json = $Json.Trim()
    if (-not ($Json.StartsWith('[') -and $Json.EndsWith(']'))) { throw 'Invalid SSMS vswhere response' }
    foreach ($instance in (ConvertFrom-Json -InputObject $Json)) {
        if ($null -eq $instance -or $instance.productId -ne 'Microsoft.VisualStudio.Product.SSMS' -or
            -not $instance.instanceId -or -not $instance.channelId -or $instance.isComplete -isnot [bool]) {
            throw 'Incomplete SSMS instance discovery'
        }
        $path = Get-SsmsPath $instance.installationPath
        # installationVersion is the engine build; catalog.productDisplayVersion is the SSMS release.
        $build = ConvertTo-SsmsVersion $instance.installationVersion
        $product = ConvertTo-SsmsVersion $instance.catalog.productDisplayVersion
        if ($product.Major -lt 21) { throw "Unexpected SSMS product version at $path" }
        [pscustomobject]@{
            Kind = 'Modern'; Id = "modern|$($instance.instanceId)|$path"
            Path = $path; Product = $product; Build = $build
            Channel = $instance.channelId; Complete = $instance.isComplete
            ChannelUri = if ($instance.PSObject.Properties['channelUri']) { $instance.channelUri }
        }
    }
}

function Get-SsmsLegacyInstance {
    param([int[]]$ModernMajors)
    foreach ($view in @('Registry64', 'Registry32')) {
        $machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', $view)
        try {
            $uninstall = $machine.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall')
            if ($null -eq $uninstall) { throw "Missing HKLM uninstall registry in $view" }
            try {
                foreach ($name in $uninstall.GetSubKeyNames()) {
                    $key = $uninstall.OpenSubKey($name)
                    if ($null -eq $key) { throw "Uninstall registry changed during SSMS inventory ($view)" }
                    try {
                        $display = $key.GetValue('DisplayName')
                        if ($display -notmatch '^(?:Microsoft )?SQL Server Management Studio(?:(?: - | )\d+(?:\.\d+){0,3}(?: \(?Preview\)?)?| - [A-Za-z]{2}(?:-[A-Za-z]{2})?)?$' -or
                            $key.GetValue('Publisher') -ne 'Microsoft Corporation' -or
                            $key.GetValue('SystemComponent') -eq 1) { continue }
                        $product = ConvertTo-SsmsVersion $key.GetValue('DisplayVersion')
                        $major = if ($display -match ' Studio (?:- )?(?<major>\d+)(?:\.| |$)') {
                            [int]$Matches.major
                        } else { $product.Major }
                        if ($major -ge 21) {
                            if ($ModernMajors -notcontains $major) {
                                throw "SSMS $major is registered in HKLM $view but missing from vswhere inventory"
                            }
                            continue
                        }
                        [pscustomobject]@{
                            Kind = 'Legacy'; Id = "legacy|$view|$name"; Product = $product
                            Key = $name; Name = $display; Msi = ($key.GetValue('WindowsInstaller') -eq 1)
                            Quiet = $key.GetValue('QuietUninstallString')
                        }
                    } finally { $key.Dispose() }
                }
            } finally { $uninstall.Dispose() }
        } finally { $machine.Dispose() }
    }
}

function Get-SsmsInventory {
    $modern = @(Get-SsmsModernInstance)
    if (@($modern | Group-Object Path | Where-Object Count -gt 1).Count) {
        throw 'Ambiguous SSMS instance paths'
    }
    $modern
    Get-SsmsLegacyInstance @($modern | ForEach-Object { $_.Product.Major })
}

function Get-SsmsCatalogPaths {
    Join-Path $env:ProgramFiles 'Microsoft SQL Server Management Studio 22\Release'
    Join-Path $env:ProgramFiles 'Microsoft SQL Server Management Studio 22\CatalogRelease'
}

function Test-SsmsHealthy {
    param($Instance)
    if ($Instance.Kind -ne 'Modern' -or -not $Instance.Complete) { return $false }
    $exe = Join-Path $Instance.Path 'Common7\IDE\Ssms.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $false }
    try {
        Assert-CatalogSigner -Path $exe -Publisher 'Microsoft Corporation'
    } catch {
        Write-Warning $_.Exception.Message
        return $false
    }
    return $true
}

function Get-SsmsOwnershipPath {
    param([string]$Logs)
    return Join-Path (Split-Path -Parent $Logs) 'owned-ssms-instance.json'
}

function Get-SsmsOwner {
    param([string]$Logs)
    $path = Get-SsmsOwnershipPath $Logs
    if (Test-Path -LiteralPath $path) {
        if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing reparse-point SSMS ownership record: $path"
        }
        $owner = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        if (-not $owner.Id -or -not $owner.Product) { throw 'Invalid SSMS ownership record' }
        return $owner
    }
}

function Set-SsmsOwner {
    param([string]$Logs, $Instance)
    $path = Get-SsmsOwnershipPath $Logs
    $tmp = "$path.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        @{ Id = $Instance.Id; Product = $Instance.Product.ToString() } |
            ConvertTo-Json -Compress | Set-Content -LiteralPath $tmp -Encoding UTF8
        if (Test-Path -LiteralPath $path) { [IO.File]::Replace($tmp, $path, [NullString]::Value) }
        else { [IO.File]::Move($tmp, $path) }
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
    }
}

function Find-SsmsCatalogInstance {
    param($Inventory, [version]$Target, [string]$Logs)
    $paths = @(Get-SsmsCatalogPaths)
    $eligible = @($Inventory | Where-Object {
        $_.Kind -eq 'Modern' -and $_.Product -eq $Target -and
        $_.Channel -eq $script:SsmsReleaseChannel -and $paths -contains $_.Path
    })
    if ($eligible.Count -gt 1) { throw 'Ambiguous catalog SSMS installation paths' }
    if ($eligible.Count -ne 1 -or -not (Test-SsmsHealthy $eligible[0])) { return }
    $instance = $eligible[0]
    if (-not $instance.PSObject.Properties['ChannelUri'] -or -not $instance.ChannelUri) { return }
    $uri = $null
    if (-not [uri]::TryCreate($instance.ChannelUri, [UriKind]::Absolute, [ref]$uri) -or
        -not $uri.IsFile -or $uri.IsUnc) { return }
    $channel = Get-SsmsPath $uri.LocalPath
    $root = Split-Path (Split-Path $Logs -Parent) -Parent
    # Older catalog revisions used the app log tree; newer revisions use the short protected cache.
    $cache = '^' + [regex]::Escape($root) +
        '\\(?:s\\\d+\.\d+\.\d+\\l|sql-server-management-studio\\\d+\.\d+\.\d+\\layout)\\ChannelManifest\.json$'
    if ($channel -notmatch $cache -or -not (Test-Path -LiteralPath $channel -PathType Leaf)) { return }
    for ($path = $channel; $path -ne $root; $path = Split-Path $path -Parent) {
        if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing reparse-point SSMS channel evidence: $path"
        }
    }
    $package = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
    if ((Get-FileHash -LiteralPath $channel -Algorithm SHA256).Hash -ne
        $package.externalLayout.files.'ChannelManifest.json') {
        throw 'Cached SSMS channel evidence differs from the approved channel manifest'
    }
    return $instance
}

function Get-SsmsTakeover {
    $machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
    try {
        $key = $machine.OpenSubKey($script:SsmsPolicyKey)
        if ($null -eq $key) { return }
        try {
            if ($key.GetValueNames() -notcontains 'Takeover') { return }
            if ($key.GetValueKind('Takeover') -ne 'MultiString') { throw 'SSMS Takeover must be REG_MULTI_SZ' }
            $key.GetValue('Takeover')
        } finally { $key.Dispose() }
    } finally { $machine.Dispose() }
}

function Test-SsmsAuthorized {
    param($Instance, $Owner, [string[]]$Takeover, [bool]$AllowUnmanaged = $false)
    return ($AllowUnmanaged -or
        ($Owner -and $Owner.Id -eq $Instance.Id -and $Owner.Product -eq $Instance.Product.ToString()) -or
        $Takeover -contains "$($Instance.Id)|$($Instance.Product)")
}

function Write-SsmsMaintenanceLog {
    param([string]$Logs, [string]$Message)
    $line = "$(Get-Date -Format o) $Message"
    Add-Content -LiteralPath (Join-Path $Logs 'ssms-maintenance.log') -Value $line -Encoding UTF8
    Write-Host $line
}

function Assert-SsmsRebootCompleted {
    param([string]$Logs)
    $path = Join-Path (Split-Path -Parent $Logs) 'ssms-reboot-required.txt'
    if (-not (Test-Path -LiteralPath $path)) { return }
    $marker = Get-Item -LiteralPath $path -Force
    if ($marker.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Invalid SSMS reboot marker: $path" }
    $boot = (Get-CimInstance -ClassName Win32_OperatingSystem).LastBootUpTime
    if ($boot.ToUniversalTime() -le $marker.LastWriteTimeUtc) {
        throw 'SSMS maintenance is incomplete pending a reboot (3010)'
    }
    Remove-Item -LiteralPath $path
}

function Set-SsmsRebootRequired {
    param([string]$Logs)
    $path = Join-Path (Split-Path -Parent $Logs) 'ssms-reboot-required.txt'
    if (-not (Test-Path -LiteralPath $path)) { [void](New-Item -ItemType File -Path $path) }
}

function Stop-SsmsForReboot {
    param([string]$Logs)
    Set-SsmsRebootRequired $Logs
    Write-SsmsMaintenanceLog $Logs 'Reboot required (3010); reboot manually and rerun SSMS maintenance.'
    # The gallery command wrapper treats raw 3010 as success.
    throw 'SSMS maintenance is incomplete pending a reboot (3010)'
}

function Invoke-SsmsBootstrapper {
    param([string]$Path, [string]$Arguments, [string]$Logs)
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $Path
    $start.Arguments = $Arguments
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        # Starting the process directly retains its native handle until ExitCode is read.
        $process = [Diagnostics.Process]::Start($start)
        try {
            if (-not $process.WaitForExit(7200000)) {
                Stop-Process -Id $process.Id -ErrorAction Continue
                throw "SSMS setup timed out; inspect its logs before retrying: $Logs"
            }
            $code = $process.ExitCode
        } finally { $process.Dispose() }
        Write-SsmsMaintenanceLog $Logs "Setup attempt $attempt exit code $code"
        if ($code -eq 1618 -and $attempt -lt 3) { Start-Sleep -Seconds 30; continue }
        if ($code -in @(3010, 1641)) { return 3010 }
        if ($code -ne 0) { throw "SSMS setup failed with exit code $code. Logs: $Logs" }
        return 0
    }
}

function Invoke-SsmsRemoval {
    param($Instance, [string]$Logs)
    if ($Instance.Kind -eq 'Modern') {
        $exe = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\setup.exe'
        $arguments = "uninstall --installPath `"$($Instance.Path)`" --quiet --norestart"
    } elseif ($Instance.Msi) {
        $guid = [guid]::Empty
        if (-not [guid]::TryParseExact($Instance.Key, 'B', [ref]$guid)) {
            throw "Invalid SSMS MSI product code: $($Instance.Id)"
        }
        $msi = New-Object -ComObject WindowsInstaller.Installer
        try {
            $name = $msi.GetType().InvokeMember('ProductInfo', 'GetProperty', $null, $msi, @($Instance.Key, 'ProductName'))
            $version = $msi.GetType().InvokeMember('ProductInfo', 'GetProperty', $null, $msi, @($Instance.Key, 'VersionString'))
            if ($name -ne $Instance.Name -or (ConvertTo-SsmsVersion $version) -ne $Instance.Product) {
                throw "Windows Installer identity does not match SSMS registration: $($Instance.Id)"
            }
        } finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($msi) }
        $exe = Join-Path ([Environment]::SystemDirectory) 'msiexec.exe'
        $arguments = "/x $($Instance.Key) /quiet /norestart"
    } else {
        # Never pass a registry command to a shell. Only accept the SSMS bundle's quiet uninstall switches.
        if ($Instance.Quiet -notmatch '^"(?<exe>[^"]+)"\s+(?<args>.+)$') {
            throw "No supported quiet SSMS uninstaller registered: $($Instance.Id)"
        }
        $switches = @($Matches.args -split '\s+')
        $exe = Get-SsmsPath $Matches.exe
        $cache = (Get-SsmsPath (Join-Path $env:ProgramData 'Package Cache')) + '\'
        if (-not $exe.StartsWith($cache, [StringComparison]::OrdinalIgnoreCase) -or
            (Split-Path -Leaf $exe) -notmatch '^SSMS-Setup(?:-[A-Za-z0-9-]+)?\.exe$' -or
            $switches -notcontains '/uninstall' -or $switches -notcontains '/quiet' -or
            @($switches | Where-Object { $_ -notin @('/uninstall', '/quiet', '/norestart') }).Count) {
            throw "Unrecognized quiet SSMS uninstall registration: $($Instance.Id)"
        }
        $arguments = '/uninstall /quiet /norestart'
    }
    Assert-CatalogSigner -Path $exe -Publisher 'Microsoft Corporation'
    Write-SsmsMaintenanceLog $Logs "Removing $($Instance.Id) ($($Instance.Product))"
    try {
        $process = Start-Process -FilePath $exe -ArgumentList $arguments -Wait -PassThru -NoNewWindow
        $code = $process.ExitCode
        if ($null -eq $code) { throw 'Windows did not report an uninstall exit code' }
    } catch {
        Write-SsmsMaintenanceLog $Logs "Removal could not complete for $($Instance.Id): $($_.Exception.Message)"
        throw
    }
    Write-SsmsMaintenanceLog $Logs "Removal exit code $code for $($Instance.Id)"
    if ($code -in @(3010, 1641)) { return 3010 }
    if ($code -ne 0) { throw "SSMS removal failed with exit code $code; see $Logs" }
    return 0
}

function Invoke-SsmsPackageRemoval {
    param($Application, [string]$Logs)
    $target = ConvertTo-SsmsVersion $Application.productVersion
    $owner = Get-SsmsOwner $Logs
    $inventory = @(Get-SsmsModernInstance)
    $instance = $null
    if ($owner -and $owner.Product -eq $target.ToString()) {
        $owned = @($inventory | Where-Object Id -eq $owner.Id)
        if ($owned.Count -gt 1 -or ($owned.Count -eq 1 -and $owned[0].Product -ne $target)) {
            throw 'Refusing to remove a different or ambiguous SSMS version'
        }
        if ($owned.Count -eq 1) { $instance = $owned[0] }
    }
    if (-not $instance) {
        $instance = Find-SsmsCatalogInstance $inventory $target $Logs
        if ($instance) {
            Set-SsmsOwner $Logs $instance
            Write-SsmsMaintenanceLog $Logs "Recovered ownership of $($instance.Id) from the approved catalog channel"
        }
    }
    if (-not $instance) {
        if (@($inventory | Where-Object { $_.Product -eq $target -and $_.Channel -eq $script:SsmsReleaseChannel }).Count) {
            throw "SSMS $target is present, but catalog ownership could not be verified; nothing removed"
        }
        Write-SsmsMaintenanceLog $Logs "Catalog SSMS $target is absent; nothing to remove"
        return 0
    }
    if ((Invoke-SsmsRemoval $instance $Logs) -eq 3010) { return 3010 }
    if (@(Get-SsmsModernInstance | Where-Object {
        $_.Id -eq $instance.Id -or ($_.Path -eq $instance.Path -and $_.Product -eq $target)
    }).Count) { throw 'Owned SSMS instance remains after uninstall' }
    $currentOwner = Get-SsmsOwner $Logs
    if ($currentOwner -and $currentOwner.Id -eq $instance.Id -and $currentOwner.Product -eq $target.ToString()) {
        Remove-Item -LiteralPath (Get-SsmsOwnershipPath $Logs)
    }
    Write-SsmsMaintenanceLog $Logs "Verified removal of $($instance.Id) ($target)"
    return 0
}

function Assert-SsmsRetained {
    param($Inventory, $Retained)
    $current = @($Inventory | Where-Object { $_.Id -eq $Retained.Id -and $_.Product -eq $Retained.Product })
    if ($current.Count -ne 1 -or -not (Test-SsmsHealthy $current[0])) {
        throw "Retained SSMS instance no longer verifies: $($Retained.Id)"
    }
}

function Invoke-SsmsMaintenance {
    param($Application, [string]$Logs)
    $target = ConvertTo-SsmsVersion $Application.productVersion
    $policy = $Application.PSObject.Properties['takeoverUnmanagedOlder']
    if ($policy -and $policy.Value -isnot [bool]) { throw 'Invalid SSMS takeoverUnmanagedOlder policy' }
    $allowUnmanaged = $policy -and $policy.Value
    $owner = Get-SsmsOwner $Logs
    $takeover = @()
    if (-not $allowUnmanaged) { $takeover = @(Get-SsmsTakeover) }
    Write-SsmsMaintenanceLog $Logs "Inventorying SSMS; target $target; catalog takeover of older unmanaged instances: $allowUnmanaged"
    $inventory = @(Get-SsmsInventory)
    Write-SsmsMaintenanceLog $Logs "Discovered $($inventory.Count) SSMS instance(s)"
    foreach ($instance in $inventory) {
        Write-SsmsMaintenanceLog $Logs "Discovered $($instance.Id) (product $($instance.Product))"
    }
    $retained = $inventory | Where-Object { $_.Product -ge $target -and (Test-SsmsHealthy $_) } |
        Sort-Object Product -Descending | Select-Object -First 1
    if (-not $retained) {
        $defaultPath, $alternatePath = Get-SsmsCatalogPaths
        $path = $defaultPath
        $compatible = @($inventory | Where-Object { $_.Kind -eq 'Modern' -and $_.Channel -eq $script:SsmsReleaseChannel })
        if ($compatible.Count -gt 1) { throw 'Ambiguous SSMS release-channel instances' }
        $update = $compatible.Count -eq 1
        if ($update) {
            $candidate = $compatible[0]
            if ($candidate.Product -ge $target) { throw 'An unhealthy target or newer SSMS release cannot be replaced by this package' }
            if (-not (Test-SsmsAuthorized $candidate $owner $takeover $allowUnmanaged)) {
                throw "In-place SSMS upgrade needs takeover authorization: $($candidate.Id)|$($candidate.Product)"
            }
            $path = $candidate.Path
        } elseif ((Test-Path -LiteralPath $path) -or @($inventory | Where-Object {
            $_.Kind -eq 'Modern' -and $_.Path -eq $path
        }).Count) {
            $path = $alternatePath
            if ((Test-Path -LiteralPath $path) -or @($inventory | Where-Object {
                $_.Kind -eq 'Modern' -and $_.Path -eq $path
            }).Count) { throw 'No unoccupied SSMS catalog installation path' }
        }
        Write-SsmsMaintenanceLog $Logs "Starting approved SSMS setup at $path (in-place update: $update)"
        $code = Invoke-SsmsSetup $Application $Logs $path $update
        if ($code -eq 3010) { Set-SsmsRebootRequired $Logs }
        elseif ($code -ne 0) { throw "SSMS setup failed with exit code $code" }
        $inventory = @(Get-SsmsInventory)
        $registered = @($inventory | Where-Object {
            $_.Kind -eq 'Modern' -and $_.Path -eq $path -and $_.Channel -eq $script:SsmsReleaseChannel -and
            $_.Product -eq $target -and (-not $update -or $_.Id -eq $candidate.Id)
        })
        if ($registered.Count -eq 1 -and ($code -eq 3010 -or (Test-SsmsHealthy $registered[0]))) {
            $retained = $registered[0]
            Set-SsmsOwner $Logs $registered[0]
        }
        if ($code -eq 3010) { return 3010 }
        if (-not $retained) { throw 'Approved SSMS replacement did not verify; no cleanup started' }
    } elseif (-not $owner -or -not @($inventory | Where-Object {
        $_.Id -eq $owner.Id -and $_.Product.ToString() -eq $owner.Product
    }).Count) {
        $catalogInstance = Find-SsmsCatalogInstance $inventory $target $Logs
        if ($catalogInstance) {
            Set-SsmsOwner $Logs $catalogInstance
            Write-SsmsMaintenanceLog $Logs "Recovered ownership of $($catalogInstance.Id) from the approved catalog channel"
        }
    }

    Write-SsmsMaintenanceLog $Logs "Retaining $($retained.Id) ($($retained.Product))"
    foreach ($old in @($inventory | Where-Object Product -lt $target)) {
        Write-SsmsMaintenanceLog $Logs "Found older SSMS: $($old.Id)|$($old.Product)"
        if (-not (Test-SsmsAuthorized $old $owner $takeover $allowUnmanaged)) {
            Write-SsmsMaintenanceLog $Logs "Unmanaged SSMS left unchanged: $($old.Id)|$($old.Product)"
            continue
        }
        $inventory = @(Get-SsmsInventory)
        Assert-SsmsRetained $inventory $retained
        $current = @($inventory | Where-Object { $_.Id -eq $old.Id })
        if ($current.Count -eq 0) { continue }
        if ($current.Count -ne 1 -or $current[0].Product -ne $old.Product) {
            throw "SSMS removal candidate changed during inventory: $($old.Id)"
        }
        if ((Invoke-SsmsRemoval $current[0] $Logs) -eq 3010) { return 3010 }
        $inventory = @(Get-SsmsInventory)
        if (@($inventory | Where-Object { $_.Id -eq $old.Id -and $_.Product -lt $target }).Count) {
            throw "Older SSMS remains registered after uninstall: $($old.Id)"
        }
    }
    $inventory = @(Get-SsmsInventory)
    Assert-SsmsRetained $inventory $retained
    if (@($inventory | Where-Object {
        $_.Product -lt $target -and (Test-SsmsAuthorized $_ $owner $takeover $allowUnmanaged)
    }).Count) {
        throw 'Authorized older SSMS remains after cleanup'
    }
    return 0
}
