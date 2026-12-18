import argparse
import json
import os
from pathlib import Path
import re
import sys

from azure.core.exceptions import AzureError as StorageError
import requests

from azure_publication import Azure, AzureError, publish
from catalog import ROOT, CatalogError, git, load_manifest, release_fingerprint, validate_catalog
from package import verify_package


def main():
    parser = argparse.ArgumentParser(description="Publish an immutable release; NEVER deploys to a VM")
    for name in ("application", "version", "resource-group", "gallery", "storage-account", "container", "location"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--package-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--layout-container", default=os.getenv("AZURE_LAYOUT_CONTAINER"))
    parser.add_argument("--timeout", type=int, default=7200)
    parser.add_argument("--execute", action="store_true", help="Explicit authorization for Azure mutations")
    args = parser.parse_args()
    validate_catalog(selected=[args.application])
    manifest = load_manifest(args.application)
    app = manifest["application"]
    if args.version != app["version"]:
        raise CatalogError("--version must equal the approved manifest gallery version")
    commit = git("rev-parse", "HEAD").decode().strip()
    if release_fingerprint(args.application, ref=commit) != release_fingerprint(args.application):
        raise CatalogError("Working release inputs differ from the approved commit")
    archive = args.package_dir / f"{app['azure']['applicationName']}-{app['version']}.zip"
    layout_container_url = None
    if app["installer"]["type"] == "ssms-layout":
        if not args.layout_container or args.layout_container == args.container:
            raise CatalogError("SSMS requires a dedicated layout container separate from gallery staging")
        layout_container_url = f"https://{args.storage_account}.blob.core.windows.net/{args.layout_container}"
    record = verify_package(archive, archive.with_suffix(".provenance.json"), args.application, manifest, commit,
                            layout_container_url=layout_container_url)
    repository = os.environ.get("GITHUB_REPOSITORY")
    if not repository or record["repository"] != repository:
        raise CatalogError("Set GITHUB_REPOSITORY to the approved owner/repo (also required for local publication)")
    subscription = os.environ.get("AZURE_SUBSCRIPTION_ID", "")
    if not re.fullmatch(r"[a-fA-F0-9-]{36}", subscription):
        raise CatalogError("AZURE_SUBSCRIPTION_ID is required")
    for value in (args.resource_group, args.gallery, args.storage_account, args.container, args.location):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
            raise CatalogError("Invalid Azure resource name")
    gallery_id = (f"/subscriptions/{subscription}/resourceGroups/{args.resource_group}"
                  f"/providers/Microsoft.Compute/galleries/{args.gallery}")
    if not args.execute:
        print(json.dumps({"dryRun": True, "gallery": gallery_id, "package": str(archive),
                          "version": args.version, "packageSha256": record["packageSha256"]}, indent=2))
        return
    layout_store = Azure(args.storage_account, args.layout_container) if layout_container_url else None
    summary = publish(Azure(args.storage_account, args.container), app, record, archive,
                      gallery_id, args.location, timeout=args.timeout, layout_store=layout_store)
    args.package_dir.joinpath(f"{args.application}-publication.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(f"### {app['azure']['applicationName']} {app['version']}\n\n")
            stream.write(f"Replication **Completed**. Already published: `{summary['alreadyPublished']}`.\n\n")
            stream.write(f"Resource: `{summary['resourceId']}`\n\nSHA256: `{summary['packageSha256']}`\n\nCommit: `{commit}`\n")


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, AzureError, StorageError, requests.RequestException, OSError) as error:
        print(f"PUBLICATION FAILED: {error}", file=sys.stderr)
        sys.exit(1)
