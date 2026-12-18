from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from catalog import ROOT, CatalogError, canonical, release_fingerprint, safe_path, sha256

MAX_VM_APPLICATION_PACKAGE_BYTES = 2 * 1024**3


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


def layout_blob_name(app, digest):
    return f"{app['azure']['applicationName']}/{app['version']}/{digest}.zip"


def layout_url(container_url, app, digest):
    if not container_url or not re.fullmatch(
            r"https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", container_url):
        raise CatalogError("SSMS requires a private Azure Blob layout container URL")
    return f"{container_url}/{layout_blob_name(app, digest)}"


def write_zip(archive, files):
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as target:
        for name, value in sorted(files.items()):
            info = zipfile.ZipInfo(safe_path(name), date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            with target.open(info, "w", force_zip64=True) as destination:
                if isinstance(value, Path):
                    with value.open("rb") as source:
                        shutil.copyfileobj(source, destination, 1024 * 1024)
                else:
                    destination.write(value)


def zip_names(source):
    names = source.namelist()
    if len(names) != len(set(n.lower() for n in names)):
        raise CatalogError("Duplicate or case-colliding ZIP entries")
    for info in source.infolist():
        safe_path(info.filename)
        if info.is_dir() or info.external_attr >> 28 == 0xA or info.flag_bits & 1:
            raise CatalogError("Directories, links and encrypted entries are not supported")
    return set(names)


def check_zip_payload(source, files):
    for name, expected_hash in files.items():
        with source.open(name) as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expected_hash:
            raise CatalogError(f"Corrupt ZIP payload: {name}")


def create_package(application: str, installer: Path, output: Path, manifest: dict,
                   commit: str, run_id: str, repository: str, root=ROOT, layout: Path | None = None,
                   layout_container_url: str | None = None):
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit):
        raise CatalogError("A full Git commit SHA is required")
    app = manifest["application"]
    if sha256(installer) != app["installer"]["sha256"]:
        raise CatalogError("Installer checksum mismatch")
    files = {}
    for name in app["commands"].values():
        files[name] = (root / "applications" / application / name).read_bytes().replace(b"\r\n", b"\n")
    files["guest-common.ps1"] = (root / "scripts/guest-common.ps1").read_bytes().replace(b"\r\n", b"\n")
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{app['azure']['applicationName']}-{app['version']}.zip"
    external = None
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
        layout_archive = archive.with_suffix(".layout.zip")
        write_zip(layout_archive, {name: layout / name for name in contents})
        layout_hash = sha256(layout_archive)
        external = {"url": layout_url(layout_container_url, app, layout_hash),
                    "sha256": layout_hash, "files": contents}
    else:
        files[app["installer"]["fileName"]] = installer
    file_hashes = {n: sha256(v) if isinstance(v, Path) else hashlib.sha256(v).hexdigest()
                   for n, v in files.items()}
    embedded = {
        "application": app, "installerSha256": app["installer"]["sha256"],
        "releaseFingerprint": release_fingerprint(application, root),
        "files": file_hashes,
    }
    if external is not None:
        embedded["externalLayout"] = external
    files["package-manifest.json"] = canonical(embedded)
    write_zip(archive, files)
    record = {
        "applicationId": app["id"], "applicationName": app["azure"]["applicationName"],
        "version": app["version"], "installerSha256": app["installer"]["sha256"],
        "packageSha256": sha256(archive), "gitCommit": commit, "runId": str(run_id),
        "repository": repository, "buildTimestamp": datetime.now(timezone.utc).isoformat(),
        "releaseFingerprint": embedded["releaseFingerprint"],
    }
    if external is not None:
        record["externalLayout"] = {key: external[key] for key in ("url", "sha256")}
    sidecar = archive.with_suffix(".provenance.json")
    sidecar.write_bytes(canonical(record))
    verify_package(archive, sidecar, application, manifest, commit, root, layout_container_url=layout_container_url)
    return archive, sidecar


def verify_package(archive: Path, sidecar: Path, application: str, manifest: dict, commit: str, root=ROOT,
                   *, layout_container_url: str | None = None):
    size = archive.stat().st_size
    if size > MAX_VM_APPLICATION_PACKAGE_BYTES:
        raise CatalogError(f"Package is {size} bytes; Azure VM Applications allow at most "
                           f"{MAX_VM_APPLICATION_PACKAGE_BYTES} bytes per package")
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
        names = zip_names(source)
        embedded = json.loads(source.read("package-manifest.json"))
        if embedded["application"] != app or embedded["releaseFingerprint"] != expected["releaseFingerprint"]:
            raise CatalogError("Embedded manifest differs from approved source")
        required = set(app["commands"].values()) | {"guest-common.ps1"}
        if app["installer"]["type"] == "ssms-layout":
            external = embedded.get("externalLayout", {})
            layout_hashes = external.get("files", {})
            if (hashlib.sha256(canonical(layout_hashes)).hexdigest() != app["installer"]["layoutSha256"] or
                    layout_hashes.get("vs_SSMS.exe") != app["installer"]["sha256"] or
                    not {"Catalog.json", "ChannelManifest.json", "Response.json"} <= layout_hashes.keys()):
                raise CatalogError("Packaged layout differs from approved digest")
            layout_archive = archive.with_suffix(".layout.zip")
            layout_hash = sha256(layout_archive)
            reference = {"url": layout_url(layout_container_url, app, layout_hash), "sha256": layout_hash}
            if record.get("externalLayout") != reference or any(external.get(k) != v for k, v in reference.items()):
                raise CatalogError("External layout archive or its approved Blob reference does not match")
            with zipfile.ZipFile(layout_archive) as layout_source:
                if zip_names(layout_source) != layout_hashes.keys():
                    raise CatalogError("Incorrect external layout ZIP contents")
                check_zip_payload(layout_source, layout_hashes)
        else:
            required.add(app["installer"]["fileName"])
            if ("externalLayout" in embedded or "externalLayout" in record or
                    embedded["files"].get(app["installer"]["fileName"]) != app["installer"]["sha256"]):
                raise CatalogError("Packaged installer differs from approved checksum")
        if required != embedded["files"].keys() or names != required | {"package-manifest.json"}:
            raise CatalogError("Incorrect ZIP contents")
        check_zip_payload(source, embedded["files"])
        for name in set(app["commands"].values()) | {"guest-common.ps1"}:
            original = root / ("scripts" if name == "guest-common.ps1" else f"applications/{application}") / name
            if source.read(name) != original.read_bytes().replace(b"\r\n", b"\n"):
                raise CatalogError(f"Script differs from approved checkout: {name}")
    return record
