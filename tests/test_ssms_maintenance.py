import os
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="SSMS guest runs Windows PowerShell 5.1")


def run_guest_test(repo, script, **settings):
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    env["SSMS_INSTANCES_SCRIPT"] = str(repo / "applications" / "ssms" / "instances.ps1")
    env.update(settings)
    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-Command", f"Set-StrictMode -Version Latest\n$ErrorActionPreference = 'Stop'\n"
                    f". $env:SSMS_INSTANCES_SCRIPT\n{script}"], env=env, check=True, timeout=30)


@pytest.mark.parametrize(
    "scenario", ["setup-failed", "replacement-unhealthy", "current", "newer",
                 "old-remains", "reboot", "discovery-failed", "upgrade-in-place",
                 "forced-current", "forced-setup-failed", "forced-old-remains"]
)
def test_ssms_replacement_and_cleanup(repo, scenario):
    script = r"""
    $scenario = $env:SSMS_TEST_SCENARIO
    $force = $scenario.StartsWith('forced-')
    $mode = $scenario -replace '^forced-'
    function Modern($id, $product, $path, $channel) {
        [pscustomobject]@{
            Kind='Modern'; Id=$id; Product=(ConvertTo-SsmsVersion $product); Path=$path; Channel=$channel
        }
    }
    function Legacy($id) {
        [pscustomobject]@{ Kind='Legacy'; Id=$id; Product=(ConvertTo-SsmsVersion '20.2') }
    }
    $old = Legacy 'legacy|Registry32|approved'
    $unapproved = Legacy 'legacy|Registry64|unmanaged'
    $oldModern = Modern 'modern|old' '21.9' 'C:\Old SSMS' 'SSMS.21.SSMS.Release'
    $script:state = @($old, $unapproved, $oldModern)
    if ($mode -eq 'upgrade-in-place') {
        $oldModern.Channel = $script:SsmsReleaseChannel
        $oldModern.Product = ConvertTo-SsmsVersion '22.12'
    }
    if ($mode -in @('current', 'old-remains', 'reboot', 'newer')) {
        $script:state += Modern 'modern|current' '22.13.2' 'C:\Retained' $script:SsmsReleaseChannel
        $script:state += Modern 'modern|newer' '23.0' 'C:\Newer' 'SSMS.23.SSMS.Release'
        if ($mode -eq 'newer') { $script:state = @($script:state | Where-Object Id -ne 'modern|current') }
    }
    $script:removals = @()
    $script:setupCalls = 0
    function Get-SsmsInventory {
        if ($mode -eq 'discovery-failed') { throw 'Discovery failed' }
        $script:state
    }
    function Get-SsmsOwner {}
    function Get-SsmsTakeover {
        if ($force) { throw 'Catalog takeover must not depend on guest registry approval' }
        "$($old.Id)|$($old.Product)"; "$($oldModern.Id)|$($oldModern.Product)"
    }
    function Set-SsmsOwner($logs, $instance) {}
    function Write-SsmsMaintenanceLog($logs, $message) {}
    function Test-SsmsHealthy($instance) {
        return ($instance.Kind -eq 'Modern' -and $mode -ne 'replacement-unhealthy')
    }
    function Invoke-SsmsSetup($app, $logs, $path, $update) {
        $script:setupCalls++
        if ($mode -eq 'setup-failed') { throw 'Setup failed' }
        if ($mode -eq 'upgrade-in-place') {
            if (-not $update -or $path -ne $oldModern.Path) { throw 'Wrong update path' }
            $script:state = @($script:state | Where-Object Id -ne $oldModern.Id)
            $script:state += Modern $oldModern.Id '22.13.2' $path $script:SsmsReleaseChannel
        } else {
            if ($update) { throw 'Unexpected in-place upgrade' }
            $script:state += Modern 'modern|replacement' '22.13.2' $path $script:SsmsReleaseChannel
        }
        return 0
    }
    function Invoke-SsmsRemoval($instance, $logs) {
        $script:removals += $instance.Id
        if ($mode -eq 'reboot') { return 3010 }
        if ($mode -ne 'old-remains') { $script:state = @($script:state | Where-Object Id -ne $instance.Id) }
        return 0
    }
    $expectedFailure = @{
        'setup-failed'='Setup failed'; 'replacement-unhealthy'='replacement did not verify'
        'old-remains'='remains registered'; 'discovery-failed'='Discovery failed'
    }
    $code = $null
    try {
        $app = [pscustomobject]@{productVersion='22.13.2';version='22.13.9'}
        if ($force) { $app | Add-Member -NotePropertyName takeoverUnmanagedOlder -NotePropertyValue $true }
        $code = Invoke-SsmsMaintenance $app 'C:\Unused'
        if ($expectedFailure.ContainsKey($mode)) { throw 'Expected maintenance failure' }
    } catch {
        if (-not $expectedFailure.ContainsKey($mode) -or
            $_.Exception.Message -notlike "*$($expectedFailure[$mode])*") { throw }
    }
    $expectedCalls = if ($mode -in @('setup-failed', 'replacement-unhealthy', 'upgrade-in-place')) { 1 } else { 0 }
    if ($script:setupCalls -ne $expectedCalls) { throw 'Unexpected setup count' }
    $expectedRemovals = switch ($mode) {
        { $_ -in @('current', 'newer') } { $old.Id; if ($force) { $unapproved.Id }; $oldModern.Id }
        { $_ -in @('old-remains', 'reboot', 'upgrade-in-place') } { $old.Id }
    }
    if (($script:removals -join ',') -ne ($expectedRemovals -join ',')) { throw 'Unexpected removal list' }
    if (-not $expectedFailure.ContainsKey($mode)) {
        $expectedCode = if ($mode -eq 'reboot') { 3010 } else { 0 }
        if ($code -ne $expectedCode) { throw 'Unexpected maintenance exit code' }
    }
    if (($script:state.Id -notcontains $unapproved.Id) -ne ($force -and $mode -eq 'current')) {
        throw 'Unexpected unmanaged SSMS state'
    }
    if ($mode -eq 'current' -and ($script:state.Id -notcontains 'modern|current' -or
        $script:state.Id -notcontains 'modern|newer')) { throw 'Current or newer SSMS was removed' }
    if ($mode -in @('setup-failed', 'replacement-unhealthy') -and
        ($script:state.Id -notcontains $old.Id -or $script:state.Id -notcontains $oldModern.Id)) {
        throw 'Failed replacement removed older SSMS'
    }
    """
    run_guest_test(repo, script, SSMS_TEST_SCENARIO=scenario)


def test_ssms_updates_ownership_after_in_place_upgrade(repo, tmp_path):
    run_guest_test(repo, r"""
    $logs = Join-Path $env:SSMS_TEST_DIRECTORY '22.13.8'
    $instance = [pscustomobject]@{Id='modern|instance';Product=(ConvertTo-SsmsVersion '22.12')}
    Set-SsmsOwner $logs $instance
    $instance.Product = ConvertTo-SsmsVersion '22.13.2'
    Set-SsmsOwner $logs $instance
    $owner = Get-SsmsOwner $logs
    if (-not (Test-SsmsAuthorized $instance $owner @())) { throw 'Upgrade ownership not recorded' }
    $instance.Product = ConvertTo-SsmsVersion '22.14'
    if (Test-SsmsAuthorized $instance $owner @()) { throw 'Ownership matched an unrelated product version' }
    """, SSMS_TEST_DIRECTORY=str(tmp_path))


def test_ssms_modern_removal_waits_and_logs_actual_exit_code(repo, tmp_path):
    run_guest_test(repo, r"""
    function Assert-CatalogSigner($path, $publisher) {
        if ((Split-Path -Leaf $path) -ne 'setup.exe' -or $publisher -ne 'Microsoft Corporation') {
            throw 'Wrong installer signature target'
        }
    }
    function Start-Process($FilePath, $ArgumentList, [switch]$Wait, [switch]$PassThru, [switch]$NoNewWindow) {
        if (-not $Wait -or -not $PassThru -or (Split-Path -Leaf $FilePath) -ne 'setup.exe' -or
            $ArgumentList -ne 'uninstall --installPath "C:\Older SSMS" --quiet --norestart') {
            throw 'Incorrect installed Visual Studio Installer invocation'
        }
        [pscustomobject]@{ExitCode=3010}
    }
    $old = [pscustomobject]@{ Kind='Modern'; Id='modern|old'; Path='C:\Older SSMS'; Product='21.5' }
    if ((Invoke-SsmsRemoval $old $env:SSMS_TEST_DIRECTORY) -ne 3010) { throw 'Reboot result was lost' }
    $log = Get-Content -LiteralPath (Join-Path $env:SSMS_TEST_DIRECTORY 'ssms-maintenance.log') -Raw
    if ($log -notlike '*Removal exit code 3010 for modern|old*') { throw 'Reboot exit code was not logged' }
    """, SSMS_TEST_DIRECTORY=str(tmp_path))
