import json

import pytest

from catalog import CatalogError, validate_catalog
from conftest import update_manifest


def test_unchanged_release(git_repo):
    root, git = git_repo
    validate_catalog(root, base=git("rev-parse", "HEAD"), allow_placeholders=True)


@pytest.mark.parametrize("change", ["script", "installer", "shared", "policy"])
def test_changed_package_requires_new_version(git_repo, change):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    if change == "script":
        path = root / "applications/chrome/install.ps1"
        path.write_text(path.read_text() + "\nWrite-Output 'changed'\n")
    elif change == "installer":
        update_manifest(root, "chrome", lambda a: a["installer"].update(sha256="a" * 64))
    elif change == "policy":
        path = root / "scripts/source-policy.json"
        policy = json.loads(path.read_text())
        policy["chrome"]["signer"] = "Changed signer"
        path.write_text(json.dumps(policy))
    else:
        path = root / "scripts/guest-common.ps1"
        path.write_text(path.read_text() + "\n")
    with pytest.raises(CatalogError, match="increasing gallery version"):
        validate_catalog(root, base=base, allow_placeholders=True)


def test_unrelated_policy_and_validator_edits_need_no_version_bump(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    path = root / "scripts/source-policy.json"
    policy = json.loads(path.read_text())
    policy["new-demo"] = policy["putty"]
    path.write_text(json.dumps(policy))
    for name in ("scripts/catalog.py", "schemas/application.schema.json"):
        path = root / name
        path.write_text(path.read_text() + "\n")
    validate_catalog(root, base=base)


def test_new_version_is_accepted(git_repo):
    root, git = git_repo
    update_manifest(root, "chrome", lambda a: a.update(version="160.0.0"))
    validate_catalog(root, base=git("rev-parse", "HEAD"), allow_placeholders=True)


def test_downgrade_rejected(git_repo):
    root, git = git_repo
    update_manifest(root, "chrome", lambda a: a.update(version="1.0.0"))
    with pytest.raises(CatalogError, match="increasing"):
        validate_catalog(root, base=git("rev-parse", "HEAD"), allow_placeholders=True)


def test_winscp_backfill_requires_the_approved_release(git_repo):
    root, git = git_repo
    manifest = root / "applications/winscp/application.yaml"
    approved = manifest.read_bytes()
    update_manifest(root, "winscp", lambda a: a.update(version="6.7.1001"))
    git("commit", "-qam", "WinSCP version before the backfill")
    base = git("rev-parse", "HEAD")

    manifest.write_bytes(approved)
    validate_catalog(root, base=base)

    update_manifest(root, "winscp", lambda a: a["azure"].update(excludeFromLatest=False))
    with pytest.raises(CatalogError, match="increasing gallery version"):
        validate_catalog(root, base=base)


def test_retirement_not_implicit(git_repo):
    root, git = git_repo
    (root / "applications/chrome/application.yaml").unlink()
    with pytest.raises(CatalogError, match="retirement"):
        validate_catalog(root, base=git("rev-parse", "HEAD"), allow_placeholders=True)
