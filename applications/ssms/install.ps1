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
$package = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
$external = $package.externalLayout
if ($external.url -cnotmatch '^https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/[a-z0-9-]+/SQLServerManagementStudio/[0-9]+\.[0-9]+\.[0-9]+/[a-f0-9]{64}\.zip$' -or
    $external.sha256 -cnotmatch '^[a-f0-9]{64}$' -or
    -not $external.url.EndsWith("/$($app.version)/$($external.sha256).zip", [StringComparison]::Ordinal)) {
    throw 'Invalid SSMS layout Blob reference'
}

function Assert-LayoutFiles([string]$Path) {
    foreach ($entry in $external.files.PSObject.Properties) {
        $cached = Join-Path $Path $entry.Name
        if (-not (Test-Path -LiteralPath $cached) -or
            (Get-FileHash -LiteralPath $cached -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) {
            throw "Offline layout is incomplete or modified: $cached"
        }
    }
}

if (Test-Path -LiteralPath $layout) {
    Assert-LayoutFiles $layout
    Write-Output 'Reusing verified offline layout from the previous attempt'
} else {
    Add-Type -AssemblyName System.Net.Http
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $work = Join-Path $logs ('download-' + [guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $work)
    $archive = Join-Path $work 'layout.zip'
    $handler = New-Object System.Net.Http.HttpClientHandler
    $handler.UseProxy = $false
    $handler.AllowAutoRedirect = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    try {
        $imds = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, 'http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fstorage.azure.com%2F')
        try {
            $imds.Headers.Add('Metadata', 'true')
            $tokenResponse = $client.SendAsync($imds).GetAwaiter().GetResult()
            try {
                if (-not $tokenResponse.IsSuccessStatusCode) {
                    throw "VM managed identity token request failed: HTTP $([int]$tokenResponse.StatusCode)"
                }
                $token = ($tokenResponse.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json).access_token
                if (-not $token) { throw 'VM managed identity returned no access token' }
            } finally { $tokenResponse.Dispose() }
        } finally { $imds.Dispose() }
        $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, $external.url)
        try {
            $request.Headers.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $token)
            $request.Headers.Add('x-ms-version', '2023-11-03')
            $response = $client.SendAsync($request, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
            try {
                if (-not $response.IsSuccessStatusCode) {
                    throw "SSMS layout download failed: HTTP $([int]$response.StatusCode). Check VM Blob Data Reader and network access."
                }
                $timeout = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes(60))
                try {
                    $inputStream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
                    $output = [IO.File]::Open($archive, [IO.FileMode]::CreateNew)
                    try {
                        [void]$inputStream.CopyToAsync($output, 1048576, $timeout.Token).GetAwaiter().GetResult()
                    } finally { $output.Dispose() }
                } finally { $timeout.Dispose() }
            } finally { $response.Dispose() }
        } finally { $request.Dispose() }
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $external.sha256) {
            throw 'SSMS layout ZIP differs from the approved SHA256'
        }
        $extracted = Join-Path $work 'extracted'
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $extracted)
        Assert-LayoutFiles $extracted
        [IO.Directory]::Move($extracted, $layout)
    } finally {
        $client.Dispose()
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
$installer = Join-Path $layout 'vs_SSMS.exe'
Assert-CatalogSigner -Path $installer -Publisher 'Microsoft Corporation'
$channel = Join-Path $layout 'ChannelManifest.json'
$catalog = Join-Path $layout 'Catalog.json'
$arguments = "--installPath `"$target`" --quiet --wait --norestart --noWeb --noUpdateInstaller " +
    "--addProductLang en-US --channelUri `"$channel`" --installChannelUri `"$channel`" --installCatalogUri `"$catalog`""
if ($instances.Count -eq 1) {
    $arguments = "update $arguments"
} else {
    $arguments += ' --add Microsoft.VisualStudio.Component.CoreEditor'
}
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
