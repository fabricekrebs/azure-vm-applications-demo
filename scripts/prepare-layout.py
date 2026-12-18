"""Materialize the pinned SSMS offline layout. Never installs SSMS on the builder."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from catalog import ROOT, CatalogError, canonical, load_manifest, safe_path, sha256


def inventory(layout: Path) -> dict:
    files = {}
    for path in sorted(layout.rglob("*")):
        if path.is_symlink():
            raise CatalogError("Layout must not contain links")
        if path.is_file():
            name = safe_path(path.relative_to(layout).as_posix())
            files[name] = sha256(path)
    if not files or "vs_SSMS.exe" not in files or "Catalog.json" not in files or "ChannelManifest.json" not in files:
        raise CatalogError("Incomplete SSMS offline layout")
    return files


def verify_layout(command: list[str]) -> None:
    verify = [*command, "--verify", "--quiet", "--wait"]
    try:
        subprocess.run(verify, check=True, timeout=3600)
    except subprocess.CalledProcessError as error:
        # 1603 is generic; --fix checks which files actually need redownloading.
        if error.returncode != 1603:
            raise
        print("SSMS layout verification returned 1603; attempting vendor repair once.",
              file=sys.stderr, flush=True)
        subprocess.run([*command, "--fix", "--quiet", "--wait"], check=True, timeout=10800)
        subprocess.run(verify, check=True, timeout=3600)


def prepare(installer: Path, layout: Path, app: dict) -> tuple[dict, str]:
    if os.name != "nt":
        raise CatalogError("SSMS layout creation requires a Windows builder")
    if len(str(layout.resolve())) >= 80:
        raise CatalogError("SSMS layout path must be shorter than 80 characters; use a short TEMP/RUNNER_TEMP path")
    if sha256(installer) != app["installer"]["sha256"]:
        raise CatalogError("Bootstrapper digest mismatch")
    if layout.exists() and any(layout.iterdir()):
        raise CatalogError("Use a NEW empty layout directory, never update an approved layout")
    layout.mkdir(parents=True, exist_ok=True)
    command = [str(installer.resolve()), "--layout", str(layout.resolve()), "--lang", "en-US",
               "--add", "Microsoft.VisualStudio.Component.CoreEditor"]
    subprocess.run([*command, "--quiet", "--wait"], check=True, timeout=10800)
    verify_layout(command)
    # Response.json contains the builder's absolute path. It is not a vendor catalog.
    # Normalize only this generated response; retain signed catalogs byte-for-byte.
    response = layout / "Response.json"
    if not response.exists():
        raise CatalogError("Layout has no Response.json")
    value = json.loads(response.read_text(encoding="utf-8-sig"))

    def relative_paths(item):
        if isinstance(item, dict):
            return {k: relative_paths(v) for k, v in item.items()}
        if isinstance(item, list):
            return [relative_paths(v) for v in item]
        if isinstance(item, str):
            return item.replace(str(layout.resolve()), ".")
        return item

    response.write_bytes(canonical(relative_paths(value)))
    catalog = json.loads((layout / "Catalog.json").read_text(encoding="utf-8-sig"))
    if catalog.get("info", {}).get("productDisplayVersion") != app["productVersion"]:
        raise CatalogError("Offline catalog productDisplayVersion differs from approved SSMS release")
    if sha256(layout / "vs_SSMS.exe") != app["installer"]["sha256"]:
        raise CatalogError("Layout replaced the approved bootstrapper; review and approve a new release")
    files = inventory(layout)
    return files, hashlib.sha256(canonical(files)).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Review-only offline layout acquisition; does NOT publish")
    parser.add_argument("--application", default="ssms")
    parser.add_argument("--installer", required=True, type=Path)
    parser.add_argument("--layout", required=True, type=Path)
    args = parser.parse_args()
    manifest = load_manifest(args.application, allow_placeholders=True)
    app = manifest["application"]
    if app["installer"]["type"] != "ssms-layout":
        raise CatalogError("This command is only for SSMS offline layouts")
    from package import verify_installer
    verify_installer(args.application, args.installer, manifest)
    files, digest = prepare(args.installer, args.layout, app)
    report = args.layout.parent / (args.layout.name + "-inventory.json")
    report.write_bytes(canonical({"files": files, "layoutSha256": digest}))
    print(f"REVIEW REQUIRED: layoutSha256={digest}\nInventory: {report}")
    print("Repeat on a clean builder and review differences before approving this digest in a PR.")


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, OSError, subprocess.SubprocessError) as error:
        print(f"LAYOUT PREPARATION FAILED: {error}", file=sys.stderr)
        sys.exit(1)
