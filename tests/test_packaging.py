import hashlib
import json
import os
import subprocess
import zipfile

import pytest

from catalog import CatalogError, canonical, safe_path, sha256
from package import create_package, verify_package
from conftest import load_script


COMMIT = "a" * 40


@pytest.fixture
def package_fixture(tmp_path, repo, chrome):
    installer = tmp_path / "synthetic.msi"
    installer.write_bytes(b"synthetic test installer; not a vendor binary")
    chrome["application"]["installer"]["sha256"] = sha256(installer)
    archive, sidecar = create_package("chrome", installer, tmp_path / "dist", chrome,
                                      COMMIT, "1", "test/catalog", repo)
    return archive, sidecar, chrome, repo, installer


def test_valid_package(package_fixture):
    archive, sidecar, manifest, repo, _ = package_fixture
    record = verify_package(archive, sidecar, "chrome", manifest, COMMIT, repo)
    assert record["gitCommit"] == COMMIT


def test_upgrade_script_is_included_in_package_integrity_record(package_fixture):
    archive, _, manifest, repo, _ = package_fixture
    script = manifest["application"]["commands"]["upgrade"]
    source = (repo / "applications/chrome" / script).read_bytes().replace(b"\r\n", b"\n")
    with zipfile.ZipFile(archive) as payload:
        embedded = json.loads(payload.read("package-manifest.json"))
        assert embedded["files"][script] == hashlib.sha256(source).hexdigest()
        assert payload.read(script) == source


def test_package_rejects_archive_over_gallery_limit(package_fixture, monkeypatch):
    archive, sidecar, manifest, repo, _ = package_fixture
    size = archive.stat().st_size
    monkeypatch.setattr("package.MAX_VM_APPLICATION_PACKAGE_BYTES", size)
    verify_package(archive, sidecar, "chrome", manifest, COMMIT, repo)
    monkeypatch.setattr("package.MAX_VM_APPLICATION_PACKAGE_BYTES", size - 1)
    with pytest.raises(CatalogError, match="Azure VM Applications allow at most"):
        verify_package(archive, sidecar, "chrome", manifest, COMMIT, repo)


def test_reproducible_zip_separate_provenance(package_fixture, tmp_path):
    archive, sidecar, manifest, repo, installer = package_fixture
    second, second_record = create_package("chrome", installer, tmp_path / "other", manifest,
                                          COMMIT, "different-run", "test/catalog", repo)
    assert sha256(archive) == sha256(second)
    assert json.loads(sidecar.read_text())["runId"] != json.loads(second_record.read_text())["runId"]


@pytest.mark.parametrize("name", ["../evil.ps1", "C:/evil", "folder\\evil", "/absolute", "a//b", "a/./b", "CON.txt", "a/b."])
def test_unsafe_zip_path(name):
    with pytest.raises(CatalogError):
        safe_path(name)


def test_incorrect_zip_contents(package_fixture):
    archive, sidecar, manifest, repo, _ = package_fixture
    with zipfile.ZipFile(archive, "a") as stream:
        stream.writestr("surprise.ps1", "bad")
    record = json.loads(sidecar.read_text())
    record["packageSha256"] = sha256(archive)
    sidecar.write_bytes(canonical(record))
    with pytest.raises(CatalogError, match="ZIP contents"):
        verify_package(archive, sidecar, "chrome", manifest, COMMIT, repo)


def test_package_digest_mismatch(package_fixture):
    archive, sidecar, manifest, repo, _ = package_fixture
    with archive.open("ab") as stream:
        stream.write(b"tamper")
    with pytest.raises(CatalogError, match="digest mismatch"):
        verify_package(archive, sidecar, "chrome", manifest, COMMIT, repo)


def test_commit_mismatch(package_fixture):
    archive, sidecar, manifest, repo, _ = package_fixture
    with pytest.raises(CatalogError, match="Provenance"):
        verify_package(archive, sidecar, "chrome", manifest, "b" * 40, repo)


def test_invalid_download_checksum(tmp_path, monkeypatch):
    downloader = load_script("download-installer")
    class Response:
        is_redirect = False
        def raise_for_status(self): pass
        def iter_content(self, size): yield b"bad installer"
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(downloader.requests.Session, "get", lambda *a, **k: Response())
    with pytest.raises(CatalogError, match="SHA256 mismatch"):
        downloader.download("chrome", "https://dl.google.com/dl/chrome/install/a.msi", "a" * 64, tmp_path / "a.msi")
    assert not (tmp_path / "a.msi").exists()
    assert not (tmp_path / "a.msi.partial").exists()


def test_unapproved_redirect_not_contacted(tmp_path, monkeypatch):
    downloader = load_script("download-installer")
    urls = []
    class Response:
        is_redirect = True
        headers = {"Location": "https://attacker.invalid/installer.msi"}
        def close(self): pass
    def get(self, url, **kwargs):
        urls.append(url)
        return Response()
    monkeypatch.setattr(downloader.requests.Session, "get", get)
    with pytest.raises(CatalogError, match="Unapproved"):
        downloader.download("chrome", "https://dl.google.com/dl/chrome/install/a.msi", "a" * 64, tmp_path / "a.msi")
    assert len(urls) == 1


@pytest.fixture
def ssms_layout(tmp_path, repo):
    from catalog import load_manifest
    app = load_manifest("ssms", repo, allow_placeholders=True)
    layout = tmp_path / "layout"
    layout.mkdir()
    installer = tmp_path / "synthetic-bootstrapper.exe"
    installer.write_bytes(b"synthetic bootstrapper, not a vendor binary")
    (layout / "vs_SSMS.exe").write_bytes(installer.read_bytes())
    (layout / "Catalog.json").write_bytes(canonical({"info": {"productDisplayVersion": app["application"]["productVersion"]}}))
    (layout / "ChannelManifest.json").write_bytes(b"synthetic channel")
    (layout / "Response.json").write_bytes(b"{}")
    files = {p.name: sha256(p) for p in layout.iterdir()}
    app["application"]["installer"]["sha256"] = sha256(installer)
    app["application"]["installer"]["layoutSha256"] = hashlib.sha256(canonical(files)).hexdigest()
    return app, layout, installer, repo


def test_approved_offline_ssms_package(ssms_layout, tmp_path):
    manifest, layout, installer, repo = ssms_layout
    container = "https://testaccount.blob.core.windows.net/vm-app-layouts"
    archive, record = create_package("ssms", installer, tmp_path / "dist", manifest,
                                     COMMIT, "test", "test/catalog", repo, layout=layout,
                                     layout_container_url=container)
    verified = verify_package(archive, record, "ssms", manifest, COMMIT, repo, layout_container_url=container)
    with zipfile.ZipFile(archive) as source:
        assert not any(name.endswith(".exe") or name.startswith("layout/") for name in source.namelist())
        assert "layout.ps1" in source.namelist()
        assert "instances.ps1" in source.namelist()
    with zipfile.ZipFile(archive.with_suffix(".layout.zip")) as source:
        assert set(source.namelist()) == {"vs_SSMS.exe", "Catalog.json", "ChannelManifest.json", "Response.json"}
    assert verified["externalLayout"]["url"].startswith(f"{container}/SQLServerManagementStudio/")
    with pytest.raises(CatalogError, match="approved Blob reference"):
        verify_package(archive, record, "ssms", manifest, COMMIT, repo,
                       layout_container_url="https://otheraccount.blob.core.windows.net/vm-app-layouts")
    with archive.with_suffix(".layout.zip").open("ab") as stream:
        stream.write(b"tamper")
    with pytest.raises(CatalogError, match="archive or its approved Blob reference"):
        verify_package(archive, record, "ssms", manifest, COMMIT, repo, layout_container_url=container)


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell 5.1 guest paths")
def test_ssms_guest_paths_fit_longest_approved_entry(repo):
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    env["SSMS_LAYOUT_SCRIPT"] = str(repo / "applications/ssms/layout.ps1")
    script = r"""
    $ErrorActionPreference = 'Stop'
    . $env:SSMS_LAYOUT_SCRIPT
    $version = '22.13.7'
    $logs = "C:\ProgramData\VmAppCatalog\sql-server-management-studio\$version"
    $entry = 'Microsoft.DiagnosticsHub.Collection.Service,version=18.5.37003.3,productarch=neutral,machinearch=arm64/Microsoft.DiagnosticsHub.Collection.Service.Msi.arm64.msi'
    $files = [pscustomobject]@{$entry = 'unused'}
    $paths = Get-SsmsLayoutPaths $logs $version
    Assert-SsmsLayoutPaths $paths.Extracted $files
    Assert-SsmsLayoutPaths $paths.Layout $files
    try {
        Assert-SsmsLayoutPaths (Join-Path $logs "download-$('a' * 32)\extracted") $files
    } catch {
        if ($_.Exception.Message -like '*PowerShell 5.1 path limits*') { exit 0 }
        throw
    }
    throw 'The old extraction path incorrectly passed the path guard'
    """
    powershell = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-Command", script], env=env, check=True, timeout=30)


def test_ssms_cannot_package_bootstrapper_alone(ssms_layout, tmp_path):
    manifest, _, installer, repo = ssms_layout
    with pytest.raises(CatalogError, match="complete approved offline layout"):
        create_package("ssms", installer, tmp_path / "dist", manifest,
                       COMMIT, "test", "test/catalog", repo)


def test_changed_offline_layout_blocks_packaging(ssms_layout, tmp_path):
    manifest, layout, installer, repo = ssms_layout
    (layout / "Catalog.json").write_bytes(b"different vendor content")
    with pytest.raises(CatalogError, match="layout digest"):
        create_package("ssms", installer, tmp_path / "dist", manifest,
                       COMMIT, "test", "test/catalog", repo, layout=layout)


@pytest.mark.parametrize(("exit_codes", "operations", "failure"), [
    ([0], ["--verify"], None),
    ([1603, 0, 0], ["--verify", "--fix", "--verify"], None),
    ([1603, 1603], ["--verify", "--fix"], 1603),
    ([1603, 0, 1603], ["--verify", "--fix", "--verify"], 1603),
    ([87], ["--verify"], 87),
])
def test_ssms_layout_verification_and_repair(monkeypatch, exit_codes, operations, failure):
    prepare = load_script("prepare-layout")
    command = ["vs_SSMS.exe", "--layout", "layout", "--lang", "en-US",
               "--add", "Microsoft.VisualStudio.Component.CoreEditor"]
    results = iter(exit_codes)
    calls = []

    def run(args, *, check, timeout):
        assert check
        calls.append(args)
        if code := next(results):
            raise subprocess.CalledProcessError(code, args)

    monkeypatch.setattr(prepare.subprocess, "run", run)
    if failure is None:
        prepare.verify_layout(command)
    else:
        with pytest.raises(subprocess.CalledProcessError) as error:
            prepare.verify_layout(command)
        assert error.value.returncode == failure
    assert calls == [[*command, operation, "--quiet", "--wait"] for operation in operations]


@pytest.mark.skipif(os.name != "nt", reason="Windows-only vendor layout acquisition")
def test_long_layout_path_fails_before_executing_bootstrapper(tmp_path, monkeypatch):
    prepare = load_script("prepare-layout")
    monkeypatch.setattr(prepare.subprocess, "run", lambda *a, **k: pytest.fail("Must not execute bootstrapper"))
    with pytest.raises(CatalogError, match="shorter than 80"):
        prepare.prepare(tmp_path / "not-present.exe", tmp_path / ("a" * 90), {})
