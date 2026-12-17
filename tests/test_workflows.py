from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflows():
    return [(p, yaml.load(p.read_text(), Loader=yaml.BaseLoader))
            for p in (ROOT / ".github/workflows").glob("*.yml")]


def test_actions_are_full_sha_pinned():
    for path, workflow in workflows():
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                if "uses" in step:
                    assert re.fullmatch(r"[A-Za-z0-9_./-]+@[0-9a-f]{40}", step["uses"]), path


def test_pull_requests_never_get_cloud_credentials():
    for path, workflow in workflows():
        assert "pull_request_target" not in workflow["on"], path
        if "pull_request" in workflow["on"]:
            for job in workflow["jobs"].values():
                if job.get("permissions", {}).get("id-token") == "write":
                    assert "workflow_dispatch" in job.get("if", "") and "refs/heads/main" in job.get("if", ""), path


def test_no_automatic_terraform_apply():
    workflow = yaml.load((ROOT / ".github/workflows/terraform-apply.yml").read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert "inputs.confirmation == 'APPLY'" in workflow["jobs"]["apply"]["if"]
    assert workflow["jobs"]["apply"]["environment"] == "terraform-apply"


def test_publication_is_opt_in_and_main_only():
    workflow = yaml.load((ROOT / ".github/workflows/publish-applications.yml").read_text(), Loader=yaml.BaseLoader)
    condition = workflow["jobs"]["changes"]["if"]
    assert "PUBLICATION_ENABLED" in condition and "refs/heads/main" in condition
    assert workflow["jobs"]["publish"]["strategy"]["fail-fast"] == "false"
    assert workflow["jobs"]["publish"]["concurrency"]["cancel-in-progress"] == "false"
