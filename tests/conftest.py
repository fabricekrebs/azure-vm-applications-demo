import copy
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    for folder in ("applications", "schemas", "scripts"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "requirements.txt", root)
    return root


def update_manifest(root, name, mutate):
    path = root / "applications" / name / "application.yaml"
    value = yaml.safe_load(path.read_text())
    mutate(value["application"])
    path.write_text(yaml.safe_dump(value, sort_keys=False))
    return value


@pytest.fixture
def chrome(repo):
    from catalog import load_manifest
    return copy.deepcopy(load_manifest("chrome", repo))


@pytest.fixture
def git_repo(repo):
    def run(*args):
        return subprocess.check_output(["git", *args], cwd=repo).decode().strip()
    run("init", "-q", "--initial-branch=main")
    run("config", "user.email", "test@example.invalid")
    run("config", "user.name", "Catalog Tests")
    run("config", "core.autocrlf", "false")
    run("add", ".")
    run("commit", "-qm", "Synthetic test baseline")
    return repo, run
