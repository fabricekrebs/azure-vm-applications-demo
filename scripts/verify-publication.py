import argparse
import json
import re
import sys

from azure.core.exceptions import AzureError as StorageError
import requests

from azure_publication import Azure, AzureError, wait_version
from catalog import CatalogError


def main():
    parser = argparse.ArgumentParser(description="Independently verify a completed immutable publication receipt")
    parser.add_argument("--application-name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--storage-account", required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,63}", args.application_name) or not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        raise CatalogError("Invalid application name/version")
    azure = Azure(args.storage_account, args.container)
    receipt = azure.read_record(f"receipts/{args.application_name}/{args.version}.json")
    record = azure.read_record(f"records/{args.application_name}/{args.version}.json")
    if not receipt or receipt["publication"] != record:
        raise CatalogError("A matching completed publication receipt and immutable intent record are required")
    resource = wait_version(azure, record["resourceId"], receipt["expectedResource"], timeout=args.timeout)
    definition = azure.get(record["resourceId"].rsplit("/versions/", 1)[0])
    if not definition or definition["properties"]["supportedOSType"] != "Windows":
        raise CatalogError("Published definition is missing or not Windows")
    print(json.dumps({"resourceId": resource["id"], "replication": "Completed",
                      "packageSha256": record["packageSha256"]}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, AzureError, StorageError, requests.RequestException, OSError) as error:
        print(f"VERIFICATION FAILED: {error}", file=sys.stderr)
        sys.exit(1)
