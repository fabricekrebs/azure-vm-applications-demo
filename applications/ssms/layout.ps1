function Assert-SsmsLayoutDirectory([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing an unsafe SSMS layout directory: $Path"
    }
}

function Get-SsmsLayoutPaths([string]$Logs, [string]$Version) {
    # Get-CatalogDirectory protects VmAppCatalog. Put payloads beside the log tree.
    $root = Join-Path (Split-Path (Split-Path $Logs -Parent) -Parent) 's'
    $release = Join-Path $root $Version
    $extracted = Join-Path $release ('w-' + [IO.Path]::GetRandomFileName())
    return @{
        Root = $root; Release = $release; Layout = (Join-Path $release 'l')
        Archive = "$extracted.zip"; Extracted = $extracted
    }
}

function Assert-SsmsLayoutPaths([string]$Root, $Files) {
    foreach ($entry in $Files.PSObject.Properties) {
        $path = [IO.Path]::Combine($Root, $entry.Name.Replace('/', '\'))
        if ($path.Length -ge 260 -or $path.LastIndexOf('\') -ge 248) {
            throw "Approved SSMS layout entry exceeds Windows PowerShell 5.1 path limits under $Root`: $($entry.Name)"
        }
    }
}

function Assert-SsmsLayoutFiles([string]$Root, $Files) {
    Assert-SsmsLayoutDirectory $Root
    foreach ($entry in $Files.PSObject.Properties) {
        $file = Join-Path $Root $entry.Name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf) -or
            (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -cne $entry.Value) {
            throw "Offline layout is incomplete or modified: $file"
        }
    }
}

function Receive-SsmsLayout([string]$Url, [string]$Archive) {
    Add-Type -AssemblyName System.Net.Http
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
        $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, $Url)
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
                    $output = [IO.File]::Open($Archive, [IO.FileMode]::CreateNew)
                    try {
                        [void]$inputStream.CopyToAsync($output, 1048576, $timeout.Token).GetAwaiter().GetResult()
                    } finally { $output.Dispose() }
                } finally { $timeout.Dispose() }
            } finally { $response.Dispose() }
        } finally { $request.Dispose() }
    } finally { $client.Dispose() }
}

function Get-SsmsLayout($Application, [string]$Logs) {
    $package = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'package-manifest.json') -Raw | ConvertFrom-Json
    $external = $package.externalLayout
    if ($external.url -cnotmatch '^https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/[a-z0-9-]+/SQLServerManagementStudio/[0-9]+\.[0-9]+\.[0-9]+/[a-f0-9]{64}\.zip$' -or
        $external.sha256 -cnotmatch '^[a-f0-9]{64}$' -or
        -not $external.url.EndsWith("/$($Application.version)/$($external.sha256).zip", [StringComparison]::Ordinal)) {
        throw 'Invalid SSMS layout Blob reference'
    }

    $paths = Get-SsmsLayoutPaths $Logs $Application.version
    $layout = $paths.Layout
    Assert-SsmsLayoutPaths $layout $external.files
    $acl = Get-Acl -LiteralPath $Logs
    foreach ($dir in @($paths.Root, $paths.Release)) {
        if (-not (Test-Path -LiteralPath $dir)) {
            [void][IO.Directory]::CreateDirectory($dir, $acl)
        }
        Assert-SsmsLayoutDirectory $dir
        Set-Acl -LiteralPath $dir -AclObject $acl
    }
    if (Test-Path -LiteralPath $layout) {
        Assert-SsmsLayoutFiles $layout $external.files
        Write-Host 'Reusing verified offline layout'
        return $layout
    }

    $extracted = $paths.Extracted
    $archive = $paths.Archive
    Assert-SsmsLayoutPaths $extracted $external.files
    try {
        Receive-SsmsLayout $external.url $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $external.sha256) {
            throw 'SSMS layout ZIP differs from the approved SHA256'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $extracted)
        Assert-SsmsLayoutFiles $extracted $external.files
        Rename-Item -LiteralPath $extracted -NewName 'l'
    } finally {
        if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force }
        if (Test-Path -LiteralPath $extracted) { Remove-Item -LiteralPath $extracted -Recurse -Force }
    }
    return $layout
}
