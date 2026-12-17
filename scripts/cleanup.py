"""List or remove ONE explicitly selected, provenance-owned release. Dry-run by default."""
import argparse
import json
import re
import sys
import time

from azure.core.exceptions import AzureError as StorageError
import requests

from azure_publication import Azure, AzureError
from catalog import CatalogError


def owned(resource, repository):
    tags = resource.get("tags", {})
    return tags.get("managed-by") == "github" and tags.get("source-repository") == repository


def cleanup(azure, gallery_id, repository, application_name=None, version=None, *, staging=False,
            execute=False, confirm_resource_id=None):
    gallery = azure.get(gallery_id)
    if not gallery or not owned(gallery, repository) or gallery.get("tags", {}).get("demo-catalog") != gallery_id.rsplit("/", 1)[1]:
        raise CatalogError("Gallery is not tagged as this repository's dedicated demo gallery")
    print(f"Gallery: {gallery_id}")
    if not application_name or not version:
        if execute:
            raise CatalogError("Deletion requires one explicit application name AND version")
        for definition in azure.list_resources(f"{gallery_id}/applications"):
            if owned(definition, repository):
                for release in azure.list_resources(f"{definition['id']}/versions"):
                    print(json.dumps({"resourceId": release["id"], "owned": owned(release, repository)}))
        print("Read-only listing. No resources were deleted.")
        return
    record_name = f"records/{application_name}/{version}.json"
    record = azure.read_record(record_name)
    resource_id = f"{gallery_id}/applications/{application_name}/versions/{version}"
    if not record or record["resourceId"].lower() != resource_id.lower() or record["repository"] != repository:
        raise CatalogError("Release has no matching immutable ownership record")
    expected_prefix = f"packages/{application_name}/{version}/"
    blob = record["stagingBlob"]
    if not blob.startswith(expected_prefix) or ".." in blob or "\\" in blob:
        raise CatalogError("Unsafe staging blob in record")
    resource = azure.get(resource_id)
    if resource and (not owned(resource, repository) or resource.get("tags", {}).get("package-sha256") != record["packageSha256"]):
        raise CatalogError("Azure resource ownership/digest no longer matches the publication record")
    plan = {"deleteVersion": resource_id if resource else None,
            "deleteStagingBlob": blob if staging else None,
            "preserve": [record_name, f"receipts/{application_name}/{version}.json", "GitHub history and logs"],
            "execute": execute}
    print(json.dumps(plan, indent=2))
    if not execute:
        print("DRY RUN. Check VM/VMSS references before authorizing deletion.")
        return
    if confirm_resource_id != resource_id:
        raise CatalogError("--confirm-resource-id must exactly match the displayed version resource ID")
    with azure.lock(f"locks/{application_name}.lock"):
        # Re-read ownership under the same lock used by publishers.
        current_record = azure.read_record(record_name)
        current = azure.get(resource_id)
        if current_record != record or (current and (not owned(current, repository) or
                current.get("tags", {}).get("package-sha256") != record["packageSha256"])):
            raise CatalogError("Release changed after cleanup preview; refusing deletion")
        if current:
            azure.delete(resource_id)
            deadline = time.monotonic() + 1800
            while azure.get(resource_id) is not None:
                if time.monotonic() >= deadline:
                    raise AzureError("Deletion did not finish; staging blob was not removed")
                time.sleep(15)
        if staging:
            azure.container.delete_blob(blob, delete_snapshots="include")
        print("Selected release cleanup complete. Definitions, gallery, records and history remain.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("gallery-id", "storage-account", "container", "repository"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--application-name")
    parser.add_argument("--version")
    parser.add_argument("--staging", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--confirm-resource-id")
    args = parser.parse_args()
    if args.execute and args.dry_run:
        parser.error("--execute and --dry-run are mutually exclusive")
    if (args.application_name and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,63}", args.application_name)
            or args.version and not re.fullmatch(r"\d+\.\d+\.\d+", args.version)
            or not re.fullmatch(r"/subscriptions/[A-Fa-f0-9-]{36}/resourceGroups/[A-Za-z0-9_.-]+/providers/Microsoft.Compute/galleries/[A-Za-z0-9_]+", args.gallery_id)):
        raise CatalogError("Invalid resource identifier/application/version")
    cleanup(Azure(args.storage_account, args.container), args.gallery_id, args.repository,
            args.application_name, args.version, staging=args.staging, execute=args.execute,
            confirm_resource_id=args.confirm_resource_id)


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, AzureError, StorageError, requests.RequestException, OSError) as error:
        print(f"CLEANUP FAILED: {error}", file=sys.stderr)
        sys.exit(1)
