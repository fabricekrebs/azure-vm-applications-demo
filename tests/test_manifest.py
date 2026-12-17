import json

import pytest

from catalog import CatalogError, UniqueLoader, approved_url, load_manifest, validate_catalog
from conftest import update_manifest
import yaml


def test_valid_chrome(repo):
    assert load_manifest("chrome", repo)["application"]["installer"]["type"] == "msi"


def test_valid_ssms_with_approved_layout(repo):
    # Synthetic digest: exercises validation only, not a claim about a real SSMS layout.
    update_manifest(repo, "ssms", lambda a: a["installer"].update(layoutSha256="a" * 64))
    assert load_manifest("ssms", repo)["application"]["installer"]["type"] == "ssms-layout"


def test_unapproved_layout_fails_closed(repo):
    update_manifest(repo, "ssms", lambda a: a["installer"].update(
        layoutSha256="REPLACE_WITH_APPROVED_LAYOUT_SHA256"))
    with pytest.raises(CatalogError, match="placeholder"):
        load_manifest("ssms", repo)


@pytest.mark.parametrize("field", ["id", "version", "installer", "commands", "architecture"])
def test_missing_fields(repo, field):
    update_manifest(repo, "chrome", lambda a: a.pop(field))
    with pytest.raises(CatalogError):
        load_manifest("chrome", repo)


@pytest.mark.parametrize("mutate", [
    lambda a: a.update(version="1.2.3.4"),
    lambda a: a.update(version="01.2.3"),
    lambda a: a.update(version="2147483648.0.0"),
    lambda a: a.update(osType="Linux"),
    lambda a: a.update(architecture="arm64"),
    lambda a: a["installer"].update(sha256="not-a-hash"),
    lambda a: a["installer"].pop("sha256"),
    lambda a: a["commands"].update(install="../install.ps1"),
    lambda a: a["installer"].update(sourceUrl="https://dl.google.com.attacker.invalid/dl/chrome/install/a.msi"),
    lambda a: a["installer"].update(sourceUrl="http://dl.google.com/dl/chrome/install/a.msi"),
    lambda a: a["installer"].update(sourceUrl="https://user:pass@dl.google.com/dl/chrome/install/a.msi"),
    lambda a: a["installer"].update(sourceUrl="https://dl.google.com/dl/chrome/install/%2e%2e/a.msi"),
    lambda a: a["installer"].update(sourceUrl="https://dl.google.com/dl/chrome/install/a.msi?redirect=evil"),
])
def test_invalid_manifest(repo, mutate):
    update_manifest(repo, "chrome", mutate)
    with pytest.raises(CatalogError):
        load_manifest("chrome", repo)


def test_missing_script(repo):
    (repo / "applications/chrome/detect.ps1").unlink()
    with pytest.raises(CatalogError, match="script"):
        load_manifest("chrome", repo)


def test_duplicate_application_version(repo):
    chrome = load_manifest("chrome", repo)["application"]
    update_manifest(repo, "ssms", lambda a: a.update(id=chrome["id"], version=chrome["version"]))
    with pytest.raises(CatalogError, match="Duplicate"):
        validate_catalog(repo, allow_placeholders=True)


def test_duplicate_yaml_keys():
    with pytest.raises(CatalogError, match="Duplicate YAML"):
        yaml.load("application: {}\napplication: {}\n", Loader=UniqueLoader)


def test_adding_source_requires_policy(repo):
    with pytest.raises(CatalogError, match="No reviewed source policy"):
        approved_url("new-app", "https://example.com/a.msi", repo)


def test_selected_chrome_not_blocked_by_unrelated_ssms_draft(repo):
    update_manifest(repo, "ssms", lambda a: a["installer"].update(
        layoutSha256="REPLACE_WITH_APPROVED_LAYOUT_SHA256"))
    assert len(validate_catalog(repo, selected=["chrome"])) == 2
