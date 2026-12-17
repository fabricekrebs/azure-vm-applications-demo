from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from catalog import ROOT, CatalogError, canonical, release_fingerprint, safe_path, sha256


def verify_installer(application: str, installer: Path, manifest: dict, root=ROOT):
    if os.name != "nt":
        raise CatalogError("Release packaging requires Windows Authenticode and installer identity verification")
    if sha256(installer) != manifest["application"]["installer"]["sha256"]:
        raise CatalogError("Installer SHA256 mismatch")
    policy = json.loads((root / "scripts/source-policy.json").read_text())[application]
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "application.json"
        path.write_bytes(canonical(manifest))
        # Builder uses PowerShell 7; packaged guest scripts remain Windows PowerShell 5.1 compatible.
        subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(root / "scripts/verify-installer.ps1"), "-Path", str(installer.resolve()),
                        "-ApplicationManifest", str(path), "-Signer", policy["signer"]],
                       check=True, timeout=180)


def create_package(application: str, installer: Path, output: Path, manifest: dict,
                   commit: str, run_id: str, repository: str, root=ROOT, layout: Path | None = None):
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit):
        raise CatalogError("A full Git commit SHA is required")
    app = manifest["application"]
    if sha256(installer) != app["installer"]["sha256"]:
        raise CatalogError("Installer checksum mismatch")
    files = {}
    for name in app["commands"].values():
        files[name] = (root / "applications" / application / name).read_bytes().replace(b"\r\n", b"\n")
    files["guest-common.ps1"] = (root / "scripts/guest-common.ps1").read_bytes().replace(b"\r\n", b"\n")
    files[app["installer"]["fileName"]] = installer
    if app["installer"]["type"] == "ssms-layout":
        if layout is None:
            raise CatalogError("SSMS requires the complete approved offline layout")
        from importlib.util import module_from_spec, spec_from_file_location
        spec = spec_from_file_location("prepare_layout", root / "scripts/prepare-layout.py")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        contents = module.inventory(layout)
        if hashlib.sha256(canonical(contents)).hexdigest() != app["installer"]["layoutSha256"]:
            raise CatalogError("Offline layout digest differs from approved manifest")
        for name in contents:
            files[f"layout/{name}"] = layout / name
    file_hashes = {n: sha256(v) if isinstance(v, Path) else hashlib.sha256(v).hexdigest()
                   for n, v in files.items()}
    embedded = {
        "application": app, "installerSha256": app["installer"]["sha256"],
        "releaseFingerprint": release_fingerprint(application, root),
        "files": file_hashes,
    }
    files["package-manifest.json"] = canonical(embedded)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{app['azure']['applicationName']}-{app['version']}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as target:
        for name, value in sorted(files.items()):
            info = zipfile.ZipInfo(safe_path(name), date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            with target.open(info, "w", force_zip64=True) as destination:
                if isinstance(value, Path):
                    with value.open("rb") as source:
                        import shutil
                        shutil.copyfileobj(source, destination, 1024 * 1024)
                else:
                    destination.write(value)
    record = {
        "applicationId": app["id"], "applicationName": app["azure"]["applicationName"],
        "version": app["version"], "installerSha256": app["installer"]["sha256"],
        "packageSha256": sha256(archive), "gitCommit": commit, "runId": str(run_id),
        "repository": repository, "buildTimestamp": datetime.now(timezone.utc).isoformat(),
        "releaseFingerprint": embedded["releaseFingerprint"],
    }
    sidecar = archive.with_suffix(".provenance.json")
    sidecar.write_bytes(canonical(record))
    verify_package(archive, sidecar, application, manifest, commit, root)
    return archive, sidecar


def verify_package(archive: Path, sidecar: Path, application: str, manifest: dict, commit: str, root=ROOT):
    record = json.loads(sidecar.read_text())
    app = manifest["application"]
    if record["packageSha256"] != sha256(archive):
        raise CatalogError("Package digest mismatch")
    expected = {"applicationId": app["id"], "applicationName": app["azure"]["applicationName"],
                "version": app["version"], "installerSha256": app["installer"]["sha256"],
                "gitCommit": commit, "releaseFingerprint": release_fingerprint(application, root)}
    if any(record.get(k) != v for k, v in expected.items()):
        raise CatalogError("Provenance does not match approved manifest/commit")
    with zipfile.ZipFile(archive) as source:
        names = source.namelist()
        if len(names) != len(set(n.lower() for n in names)):
            raise CatalogError("Duplicate or case-colliding ZIP entries")
        for info in source.infolist():
            safe_path(info.filename)
            if info.is_dir() or info.external_attr >> 28 == 0xA or info.flag_bits & 1:
                raise CatalogError("Directories, links and encrypted entries are not supported")
        embedded = json.loads(source.read("package-manifest.json"))
        if embedded["application"] != app or embedded["releaseFingerprint"] != expected["releaseFingerprint"]:
            raise CatalogError("Embedded manifest differs from approved source")
        required = set(app["commands"].values()) | {"guest-common.ps1", app["installer"]["fileName"]}
        extras = set(embedded["files"]) - required
        if app["installer"]["type"] == "msi" and extras:
            raise CatalogError("Unexpected MSI package contents")
        if app["installer"]["type"] == "ssms-layout":
            if not extras or any(not n.startswith("layout/") for n in extras):
                raise CatalogError("Invalid SSMS layout contents")
            layout_hashes = {n.removeprefix("layout/"): embedded["files"][n] for n in extras}
            if hashlib.sha256(canonical(layout_hashes)).hexdigest() != app["installer"]["layoutSha256"]:
                raise CatalogError("Packaged layout differs from approved digest")
        if not required.issubset(embedded["files"]) or set(names) != set(embedded["files"]) | {"package-manifest.json"}:
            raise CatalogError("Incorrect ZIP contents")
        for name, expected_hash in embedded["files"].items():
            digest = hashlib.sha256()
            with source.open(name) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected_hash:
                raise CatalogError(f"Corrupt ZIP payload: {name}")
            if name in app["commands"].values() or name == "guest-common.ps1":
                original = root / ("scripts" if name == "guest-common.ps1" else f"applications/{application}") / name
                if source.read(name) != original.read_bytes().replace(b"\r\n", b"\n"):
                    raise CatalogError(f"Script differs from approved checkout: {name}")
        if embedded["files"][app["installer"]["fileName"]] != app["installer"]["sha256"]:
            raise CatalogError("Packaged installer differs from approved checksum")
    return record
