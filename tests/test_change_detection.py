import json

from conftest import load_script
from catalog import applications

detect = load_script("detect-changes").detect


def test_unchanged_application(git_repo):
    root, git = git_repo
    assert detect(git("rev-parse", "HEAD"), root=root) == []


def test_documentation_does_not_publish(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    (root / "README.md").write_text("documentation")
    git("add", ".")
    git("commit", "-qm", "Docs")
    assert detect(base, root=root) == []


def test_only_changed_application(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    (root / "applications/chrome/install.ps1").write_text("changed")
    git("add", ".")
    git("commit", "-qm", "Change Chrome")
    assert detect(base, root=root) == ["chrome"]


def test_shared_change_affects_every_application(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    (root / "scripts/guest-common.ps1").write_text("changed")
    git("add", ".")
    git("commit", "-qm", "Shared change")
    assert detect(base, root=root) == applications(root)


def test_source_policy_change_selects_only_affected_application(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    path = root / "scripts/source-policy.json"
    policy = json.loads(path.read_text())
    policy["winscp"]["signer"] = "Changed signer"
    path.write_text(json.dumps(policy))
    git("add", ".")
    git("commit", "-qm", "WinSCP source policy change")
    assert detect(base, root=root) == ["winscp"]


def test_push_with_multiple_commits(git_repo):
    root, git = git_repo
    base = git("rev-parse", "HEAD")
    for app in ("chrome", "ssms"):
        (root / f"applications/{app}/install.ps1").write_text("changed")
        git("add", ".")
        git("commit", "-qm", f"Change {app}")
    assert detect(base, root=root) == ["chrome", "ssms"]


def test_first_push(git_repo):
    root, _ = git_repo
    assert detect("0" * 40, root=root) == applications(root)
