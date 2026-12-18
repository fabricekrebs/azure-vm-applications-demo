from contextlib import contextmanager
import copy

import pytest

from azure_publication import AzureError, publish, replication_complete, version_body, wait_version
from catalog import CatalogError

GALLERY = "/subscriptions/test/resourceGroups/demo/providers/Microsoft.Compute/galleries/catalog"


class FakeAzure:
    def __init__(self):
        self.resources = {GALLERY: {
            "tags": {"source-repository": "test/catalog"},
            "identity": {"userAssignedIdentities": {"identity": {}}},
        }}
        self.records = {}
        self.puts = []
        self.fail_put = False
        self.replication = "Completed"

    @contextmanager
    def lock(self, name):
        yield

    def get(self, resource_id, **kwargs):
        return copy.deepcopy(self.resources.get(resource_id))

    def read_record(self, name):
        return copy.deepcopy(self.records.get(name))

    def immutable_record(self, name, value):
        if name in self.records and self.records[name] != value:
            raise CatalogError("record conflict")
        self.records[name] = copy.deepcopy(value)

    def put(self, resource_id, body):
        if self.fail_put:
            raise AzureError("mock Azure publication failure")
        self.puts.append(resource_id)
        result = copy.deepcopy(body)
        result["id"] = resource_id
        if "/versions/" in resource_id:
            result["properties"]["provisioningState"] = "Succeeded"
            result["properties"]["publishingProfile"].pop("replicationMode", None)
            result["properties"]["replicationStatus"] = {
                "aggregatedState": self.replication,
                "summary": [{"region": "Switzerland North", "state": self.replication}],
            }
        self.resources[resource_id] = result

    def stage(self, name, path, digest, repository):
        return f"https://test.blob.core.windows.net/staging/{name}"


@pytest.fixture
def release(chrome):
    chrome["application"]["azure"]["targetRegions"] = ["switzerlandnorth"]
    record = {
        "applicationId": chrome["application"]["id"], "applicationName": "GoogleChrome",
        "version": chrome["application"]["version"], "installerSha256": "a" * 64,
        "packageSha256": "b" * 64, "gitCommit": "c" * 40,
        "runId": "1", "buildTimestamp": "synthetic", "repository": "test/catalog", "releaseFingerprint": "d" * 64,
    }
    return chrome["application"], record


def test_publication_idempotency(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    first = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    puts = len(azure.puts)
    record["runId"] = "rerun"
    second = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    assert first["alreadyPublished"] is False
    assert second["alreadyPublished"] is True
    assert len(azure.puts) == puts


@pytest.mark.parametrize("dedicated", [True, False])
def test_version_routes_azure_update_to_the_declared_script(release, dedicated):
    app, record = release
    if not dedicated:
        del app["commands"]["upgrade"]
    profile = version_body(app, record, "https://test.blob.core.windows.net/staging/package.zip",
                           "switzerlandnorth")["properties"]["publishingProfile"]
    actions = profile["manageActions"]
    assert r".\payload\install.ps1" in actions["install"]
    assert r".\payload\uninstall.ps1" in actions["remove"]
    if dedicated:
        assert r".\payload\upgrade.ps1" in actions["update"]
        assert r".\payload\install.ps1" not in actions["update"]
    else:
        assert actions["update"] == actions["install"]


@pytest.mark.parametrize("existing", [False, True])
def test_wrong_definition_blocks_publication_before_staging(release, tmp_path, existing):
    class WrongDefinitionAzure(FakeAzure):
        def put(self, resource_id, body):
            super().put(resource_id, body)
            self.resources[resource_id]["properties"]["supportedOSType"] = "Linux"

        def stage(self, *args):
            pytest.fail("Conflicting definition must be rejected before staging")

    app, record = release
    azure = WrongDefinitionAzure()
    if existing:
        azure.put(f"{GALLERY}/applications/GoogleChrome", {
            "properties": {"supportedOSType": "Windows"},
            "tags": {"managed-by": "github", "source-repository": record["repository"], "application-id": app["id"]},
        })
    with pytest.raises(CatalogError, match="definition conflicts with approved identity"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_azure_publication_failure(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    azure.fail_put = True
    with pytest.raises(AzureError, match="mock Azure publication failure"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_ssms_layout_must_reach_pinned_blob_before_gallery_version(release, tmp_path):
    class WrongLayoutStore:
        def stage(self, name, path, digest, repository):
            assert name == f"{app['azure']['applicationName']}/{app['version']}/{digest}.zip"
            assert path.name == "wrapper.layout.zip"
            return "https://wrong.blob.core.windows.net/layouts/other.zip"

    app, record = release
    app["installer"]["type"] = "ssms-layout"
    record["externalLayout"] = {
        "sha256": "e" * 64, "url": "https://expected.blob.core.windows.net/layouts/layout.zip",
    }
    azure = FakeAzure()
    with pytest.raises(CatalogError, match="Staged layout URL differs"):
        publish(azure, app, record, tmp_path / "wrapper.zip", GALLERY, "switzerlandnorth",
                layout_store=WrongLayoutStore())
    assert not any("/versions/" in resource_id for resource_id in azure.puts)
    assert not azure.records


def test_version_creation_failure_preserves_intent_not_receipt(release, tmp_path):
    class FailVersionAzure(FakeAzure):
        def put(self, resource_id, body):
            if "/versions/" in resource_id:
                raise AzureError("mock version creation failure")
            return super().put(resource_id, body)
    app, record = release
    azure = FailVersionAzure()
    with pytest.raises(AzureError, match="version creation"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    assert f"records/GoogleChrome/{app['version']}.json" in azure.records
    assert not any(name.startswith("receipts/") for name in azure.records)


def test_partial_creating_response_is_polled_until_complete(release, monkeypatch):
    app, record = release
    azure = FakeAzure()
    expected = version_body(app, record, "https://test.blob.core.windows.net/a.zip", "switzerlandnorth")
    azure.put("/versions/test", expected)
    completed = azure.get("/versions/test")
    responses = iter([{"properties": {"provisioningState": "Creating"}}, completed])
    monkeypatch.setattr(azure, "get", lambda *a, **k: next(responses))
    result = wait_version(azure, "/versions/test", expected, timeout=1, interval=0)
    assert result["properties"]["provisioningState"] == "Succeeded"


def test_conflicting_existing_content(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    record["packageSha256"] = "e" * 64
    with pytest.raises(CatalogError, match="conflicts"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_existing_resource_without_record_not_adopted(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    azure.records.clear()
    with pytest.raises(CatalogError, match="no trusted publication record"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_changed_resource_commands_fail_even_if_tags_match(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    result = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    azure.resources[result["resourceId"]]["properties"]["publishingProfile"]["manageActions"]["install"] = "tamper"
    with pytest.raises(CatalogError, match="manageActions"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_explicit_shallow_replication_is_rejected(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    result = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    azure.resources[result["resourceId"]]["properties"]["publishingProfile"]["replicationMode"] = "Shallow"
    with pytest.raises(CatalogError, match="replicationMode"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


@pytest.mark.parametrize("state", ["Replicating", "Unknown", None])
def test_incomplete_replication_not_success(state):
    resource = {"properties": {"provisioningState": "Succeeded",
                              "replicationStatus": {"aggregatedState": state, "summary": []}}}
    assert not replication_complete(resource, ["switzerlandnorth"])


def test_missing_region_not_success():
    resource = {"properties": {"provisioningState": "Succeeded",
                              "replicationStatus": {"aggregatedState": "Completed",
                                                    "summary": [{"region": "switzerlandnorth", "state": "Completed"}]}}}
    assert not replication_complete(resource, ["switzerlandnorth", "westeurope"])


def test_failed_replication(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    azure.replication = "Failed"
    with pytest.raises(AzureError, match="replication failed"):
        publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")


def test_replication_timeout(release):
    app, record = release
    azure = FakeAzure()
    expected = version_body(app, record, "https://test.blob.core.windows.net/a.zip", "switzerlandnorth")
    azure.replication = "Replicating"
    azure.put("/version", expected)
    # The fake path doesn't auto-add replication properties; absence must also time out.
    with pytest.raises(AzureError, match="Timed out"):
        wait_version(azure, "/version", expected, timeout=0, interval=0)


def test_resume_after_uncertain_create(release, tmp_path):
    app, record = release
    azure = FakeAzure()
    first = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    azure.records.pop(f"receipts/GoogleChrome/{app['version']}.json")
    before = len(azure.puts)
    result = publish(azure, app, record, tmp_path / "unused.zip", GALLERY, "switzerlandnorth")
    assert result["resourceId"] == first["resourceId"]
    assert len(azure.puts) == before
