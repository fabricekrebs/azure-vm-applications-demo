"""Compute REST + private Blob Storage; application versions are never overwritten."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlencode

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.identity import AzureCliCredential
from azure.storage.blob import BlobLeaseClient, BlobServiceClient
import requests

from catalog import CatalogError, canonical
from package import layout_blob_name

API_VERSION = "2025-12-03"


class AzureError(RuntimeError):
    pass


class Azure:
    def __init__(self, account: str, container: str):
        self.credential = AzureCliCredential()
        self.container = BlobServiceClient(
            account_url=f"https://{account}.blob.core.windows.net",
            credential=self.credential).get_container_client(container)
        self.session = requests.Session()

    def request(self, method, resource_id, body=None, *, expand=False, missing_ok=False):
        query = {"api-version": API_VERSION}
        if expand:
            query["$expand"] = "ReplicationStatus"
        url = f"https://management.azure.com{resource_id}?{urlencode(query)}"
        for attempt in range(6):
            token = self.credential.get_token("https://management.azure.com/.default").token
            response = self.session.request(method, url, json=body,
                                            headers={"Authorization": f"Bearer {token}"}, timeout=(30, 180))
            if response.status_code == 404 and missing_ok:
                return None
            # Only retry safe reads. A timed-out PUT is an uncertain mutation: rerun, do not overwrite.
            if method == "GET" and response.status_code in (429, 500, 502, 503, 504) and attempt < 5:
                time.sleep(min(int(response.headers.get("Retry-After", "15")), 120))
                continue
            if not response.ok:
                try:
                    error = response.json().get("error", {})
                except ValueError:
                    error = {}
                raise AzureError(f"Azure {method} {resource_id}: HTTP {response.status_code}, "
                                 f"{error.get('code', 'unknown')}: {error.get('message', 'request failed')}")
            return response.json() if response.content else {}
        raise AzureError("Azure retry limit reached")

    def get(self, resource_id, *, expand=False):
        return self.request("GET", resource_id, expand=expand, missing_ok=True)

    def put(self, resource_id, body):
        return self.request("PUT", resource_id, body)

    def delete(self, resource_id):
        return self.request("DELETE", resource_id)

    def list_resources(self, resource_id):
        result = self.request("GET", resource_id)
        if result.get("nextLink"):
            raise AzureError("Cleanup listing is paginated; narrow the scope before deletion")
        return result["value"]

    def read_record(self, name):
        try:
            return json.loads(self.container.download_blob(name).readall())
        except ResourceNotFoundError:
            return None

    def immutable_record(self, name, value):
        try:
            self.container.upload_blob(name, canonical(value), overwrite=False, metadata={"managed_by": "github"})
        except ResourceExistsError:
            if self.read_record(name) != value:
                raise CatalogError("Publication record conflicts with an existing immutable release")

    def stage(self, name, path: Path, expected_hash: str, repository: str):
        blob = self.container.get_blob_client(name)
        try:
            with path.open("rb") as stream:
                blob.upload_blob(stream, overwrite=False, validate_content=True,
                                 metadata={"sha256": expected_hash, "managed_by": "github",
                                           "source_repository": repository})
        except ResourceExistsError:
            pass  # Existing bytes are independently hashed below, never blindly trusted.
        digest = hashlib.sha256()
        for chunk in blob.download_blob().chunks():
            digest.update(chunk)
        if digest.hexdigest() != expected_hash:
            raise CatalogError("Staging blob content conflicts with the approved package")
        return blob.url

    @contextmanager
    def lock(self, name):
        blob = self.container.get_blob_client(name)
        try:
            blob.upload_blob(b"", overwrite=False, metadata={"managed_by": "github"})
        except ResourceExistsError:
            pass
        lease = BlobLeaseClient(blob)
        # An indefinite lease fences other workflows/operators even after a crash.
        # Recovery requires an explicit, audited lease break; never silently steal it.
        lease.acquire(lease_duration=-1)
        try:
            yield
        finally:
            lease.release()


def region_key(value):
    return value.replace(" ", "").lower()


def manage_actions(commands):
    def command(script):
        # Windows VM Apps executes through cmd.exe. Explicit PowerShell invocation is required.
        action = (
            "$ErrorActionPreference='Stop'; "
            "Expand-Archive -LiteralPath '.\\application.zip' -DestinationPath '.\\payload' -Force; "
            f"& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File '.\\payload\\{script}'; "
            "$code=$LASTEXITCODE; "
            "if($code -eq 3010){Write-Output 'Reboot required; see ProgramData\\VmAppCatalog';exit 0}; "
            "exit $code"
        )
        return 'powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + action + '"'
    return {"install": command(commands["install"]),
            "update": command(commands.get("upgrade", commands["install"])),
            "remove": command(commands["uninstall"])}


def version_body(app, record, blob_url, location):
    return {
        "location": location,
        "tags": {
            "managed-by": "github", "source-repository": record["repository"],
            "source-commit": record["gitCommit"], "application-id": app["id"],
            "application-version": app["version"], "environment": app["metadata"]["environment"],
            "package-sha256": record["packageSha256"],
        },
        "properties": {"publishingProfile": {
            "source": {"mediaLink": blob_url}, "manageActions": manage_actions(app["commands"]),
            "settings": {"packageFileName": "application.zip"},
            "excludeFromLatest": app["azure"]["excludeFromLatest"],
            "replicaCount": 1, "storageAccountType": "Standard_LRS", "replicationMode": "Full",
            "targetRegions": [{"name": region, "regionalReplicaCount": 1, "storageAccountType": "Standard_LRS"}
                              for region in app["azure"]["targetRegions"]],
        }},
    }


def verify_properties(resource, expected):
    if region_key(resource["location"]) != region_key(expected["location"]):
        raise CatalogError("Published location differs from approved source")
    for key, value in expected["tags"].items():
        if resource.get("tags", {}).get(key) != value:
            raise CatalogError(f"Published provenance tag differs: {key}")
    actual = resource["properties"]["publishingProfile"]
    profile = expected["properties"]["publishingProfile"]
    for field in ("source", "manageActions", "settings"):
        if any(actual.get(field, {}).get(k) != v for k, v in profile[field].items()):
            raise CatalogError(f"Published {field} differs from approved source")
    for field in ("excludeFromLatest", "replicaCount", "storageAccountType"):
        if actual.get(field) != profile[field]:
            raise CatalogError(f"Published {field} differs from approved source")
    # ARM can omit this optional field even after every requested replica has completed.
    if actual.get("replicationMode", "Full") != profile["replicationMode"]:
        raise CatalogError("Published replicationMode differs from approved source")
    regions = {region_key(r["name"]): r for r in actual.get("targetRegions", [])}
    targets = {region_key(r["name"]): r for r in profile["targetRegions"]}
    if regions.keys() != targets.keys():
        raise CatalogError("Published target regions differ")
    for name in targets:
        for field in ("regionalReplicaCount", "storageAccountType"):
            if regions[name].get(field) != targets[name][field]:
                raise CatalogError("Published regional replica configuration differs")


def replication_complete(resource, target_regions):
    properties = resource.get("properties", {})
    state = properties.get("provisioningState")
    replication = properties.get("replicationStatus", {})
    summary = replication.get("summary", [])
    if state in ("Failed", "Canceled", "Deleting") or replication.get("aggregatedState") == "Failed" or any(
            r.get("state") == "Failed" for r in summary):
        raise AzureError(f"Gallery publication/replication failed: {state}, {replication}")
    actual = {region_key(r.get("region", "")): r.get("state") for r in summary}
    return (state == "Succeeded" and replication.get("aggregatedState") == "Completed" and
            all(actual.get(region_key(r)) == "Completed" for r in target_regions))


def wait_version(azure, resource_id, expected, *, timeout=7200, interval=30):
    deadline = time.monotonic() + timeout
    while True:
        resource = azure.get(resource_id, expand=True)
        if resource:
            if replication_complete(resource, [r["name"] for r in expected["properties"]["publishingProfile"]["targetRegions"]]):
                # Creating/replicating responses can be partial; verify the final persisted resource.
                verify_properties(resource, expected)
                return resource
        if time.monotonic() >= deadline:
            raise AzureError("Timed out waiting for ALL target regions to finish replication; release is not verified")
        time.sleep(interval)


def publish(azure, app, record, package, gallery_id, location, *, timeout=7200, layout_store=None):
    if region_key(location) not in {region_key(r) for r in app["azure"]["targetRegions"]}:
        raise CatalogError("Target regions must include the source/gallery publication region")
    prefix = f"{app['azure']['applicationName']}/{app['version']}"
    definition_id = f"{gallery_id}/applications/{app['azure']['applicationName']}"
    resource_id = f"{definition_id}/versions/{app['version']}"
    blob_name = f"packages/{prefix}/{record['packageSha256']}.zip"
    record_name = f"records/{prefix}.json"
    # Do not include runId/timestamp in immutable identity: same-commit reruns are safe.
    identity = {k: record[k] for k in (
        "applicationId", "applicationName", "version", "installerSha256", "packageSha256",
        "gitCommit", "repository", "releaseFingerprint")}
    identity.update({"resourceId": resource_id, "stagingBlob": blob_name})
    external = record.get("externalLayout")
    if app["installer"]["type"] == "ssms-layout":
        if not external or layout_store is None:
            raise CatalogError("SSMS publication requires the verified private offline layout")
        identity["externalLayout"] = external
    elif external is not None:
        raise CatalogError("Unexpected external layout in a self-contained release")
    with azure.lock(f"locks/{app['azure']['applicationName']}.lock"):
        gallery = azure.get(gallery_id)
        if not gallery or gallery.get("tags", {}).get("source-repository") != record["repository"]:
            raise CatalogError("Gallery is missing or belongs to a different source repository")
        if not gallery.get("identity", {}).get("userAssignedIdentities"):
            raise CatalogError("Gallery has no user-assigned ingestion identity")
        existing = azure.get(resource_id, expand=True)
        previous = azure.read_record(record_name)
        if previous is not None and previous != identity:
            raise CatalogError("Immutable publication record conflicts; use a new version")
        if existing and previous is None:
            raise CatalogError("Existing version has no trusted publication record; refusing adoption/overwrite")
        definition_tags = {
            "managed-by": "github", "source-repository": record["repository"], "application-id": app["id"],
        }
        definition = azure.get(definition_id)
        if definition is None:
            if existing:
                raise CatalogError("Version exists without an application definition")
            azure.put(definition_id, {
                "location": location,
                "tags": definition_tags,
                "properties": {"supportedOSType": "Windows", "description": app["description"]},
            })
            deadline = time.monotonic() + 300
            definition = azure.get(definition_id)
            while definition is None:
                if time.monotonic() >= deadline:
                    raise AzureError("Application definition did not become readable after creation")
                time.sleep(10)
                definition = azure.get(definition_id)
        # Gallery application definitions can omit provisioningState, unlike versions.
        properties = definition.get("properties", {})
        if "provisioningState" in properties and properties["provisioningState"] != "Succeeded":
            raise AzureError(f"Application definition is not ready: {properties['provisioningState']}")
        if (properties.get("supportedOSType") != "Windows" or
                any(definition.get("tags", {}).get(k) != v for k, v in definition_tags.items())):
            raise CatalogError("Gallery application definition conflicts with approved identity")
        if external:
            layout_blob = layout_store.stage(layout_blob_name(app, external["sha256"]),
                                             package.with_suffix(".layout.zip"),
                                             external["sha256"], record["repository"])
            if layout_blob != external["url"]:
                raise CatalogError("Staged layout URL differs from the verified release")
        blob_url = azure.stage(blob_name, package, record["packageSha256"], record["repository"])
        expected = version_body(app, record, blob_url, location)
        azure.immutable_record(record_name, identity)
        if not existing:
            azure.put(resource_id, expected)
        resource = wait_version(azure, resource_id, expected, timeout=timeout)
        # Independent completed receipt; never delete the immutable intent record on failure.
        receipt = {"publication": identity, "status": "replicated", "expectedResource": expected}
        azure.immutable_record(f"receipts/{prefix}.json", receipt)
        return {"resourceId": resource["id"], "version": app["version"], "packageSha256": record["packageSha256"],
                "gitCommit": record["gitCommit"], "alreadyPublished": existing is not None,
                "replication": "Completed", "record": record_name}
