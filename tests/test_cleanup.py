from contextlib import contextmanager

import pytest

from catalog import CatalogError
from conftest import load_script

cleanup = load_script("cleanup").cleanup
GALLERY = "/subscriptions/test/resourceGroups/demo/providers/Microsoft.Compute/galleries/catalog"
RESOURCE = GALLERY + "/applications/GoogleChrome/versions/1.0.0"


class FakeCleanupAzure:
    def __init__(self):
        self.deleted = []
        self.record = {
            "resourceId": RESOURCE, "repository": "test/catalog", "packageSha256": "a" * 64,
            "stagingBlob": "packages/GoogleChrome/1.0.0/file.zip",
        }
        self.resource = {"tags": {"managed-by": "github", "source-repository": "test/catalog", "package-sha256": "a" * 64}}
    def get(self, resource_id):
        if resource_id == GALLERY:
            return {"tags": {"managed-by": "github", "source-repository": "test/catalog", "demo-catalog": "catalog"}}
        return self.resource
    def read_record(self, name):
        return self.record
    @contextmanager
    def lock(self, name):
        yield
    def delete(self, resource_id):
        self.deleted.append(resource_id)
        self.resource = None


def test_cleanup_default_dry_run():
    azure = FakeCleanupAzure()
    cleanup(azure, GALLERY, "test/catalog", "GoogleChrome", "1.0.0")
    assert azure.deleted == []


def test_cleanup_requires_exact_confirmation():
    azure = FakeCleanupAzure()
    with pytest.raises(CatalogError, match="confirm-resource-id"):
        cleanup(azure, GALLERY, "test/catalog", "GoogleChrome", "1.0.0", execute=True)
    assert azure.deleted == []


def test_cleanup_refuses_unrelated_repository():
    azure = FakeCleanupAzure()
    with pytest.raises(CatalogError, match="dedicated demo gallery"):
        cleanup(azure, GALLERY, "other/repository", "GoogleChrome", "1.0.0", execute=True, confirm_resource_id=RESOURCE)
    assert azure.deleted == []


def test_cleanup_selected_owned_version_only():
    azure = FakeCleanupAzure()
    cleanup(azure, GALLERY, "test/catalog", "GoogleChrome", "1.0.0", execute=True, confirm_resource_id=RESOURCE)
    assert azure.deleted == [RESOURCE]
    assert azure.record is not None
