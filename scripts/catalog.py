"""Shared validation and content identity. No Azure credentials needed."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASE_INPUTS = (
    "scripts/catalog.py", "scripts/build-package.py", "scripts/prepare-layout.py",
    "scripts/package.py", "scripts/guest-common.ps1", "scripts/azure_publication.py",
    "scripts/verify-installer.ps1", "scripts/source-policy.json", "schemas/application.schema.json",
    "requirements.txt",
)
VERSION_INPUTS = tuple(name for name in RELEASE_INPUTS if name not in (
    "scripts/catalog.py", "scripts/source-policy.json", "schemas/application.schema.json",
))


class CatalogError(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise CatalogError(f"Duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_path(name: str) -> str:
    path = PurePosixPath(name)
    if (not name or "\\" in name or ":" in name or path.is_absolute()
            or any(p in ("", ".", "..") for p in name.split("/"))
            or any(ord(c) < 32 for c in name)
            or any(p.endswith((" ", ".")) for p in path.parts)
            or any(re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?", p) for p in path.parts)):
        raise CatalogError(f"Unsafe package path: {name!r}")
    return name


def approved_url(application: str, url: str, root: Path = ROOT, *, redirected_from: str | None = None) -> None:
    policies = json.loads((root / "scripts/source-policy.json").read_text())
    if application not in policies:
        raise CatalogError(f"No reviewed source policy for {application}")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443)
            or parts.fragment or unquote(parts.path) != parts.path
            or ".." in parts.path.split("/")):
        raise CatalogError("Installer URL must be a plain, approved HTTPS URL")
    policy = policies[application]
    if not parts.query and any(parts.hostname == s["host"] and parts.path.startswith(s["pathPrefix"])
                               for s in policy["sources"]):
        return
    # A reviewed mirror may use ephemeral query parameters, but cannot change the approved file path.
    suffix = policy.get("mirrorSuffix")
    if (redirected_from and suffix and parts.hostname and parts.hostname.endswith(suffix)
            and re.fullmatch(r"[a-z0-9-]+", parts.hostname.removesuffix(suffix))
            and parts.path == urlsplit(redirected_from).path):
        return
    raise CatalogError(f"Unapproved installer source: {parts.hostname}{parts.path}")


def load_manifest(application: str, root: Path = ROOT, *, allow_placeholders=False) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9-]*", application):
        raise CatalogError("Use an application folder name, not a path")
    folder = root / "applications" / application
    manifest = yaml.load((folder / "application.yaml").read_text(encoding="utf-8"), Loader=UniqueLoader)
    schema = json.loads((root / "schemas/application.schema.json").read_text())
    errors = sorted(jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
                    .iter_errors(manifest), key=lambda e: str(e.path))
    if errors:
        raise CatalogError("; ".join(f"{list(e.path)}: {e.message}" for e in errors))
    app = manifest["application"]
    if any(int(v) > 2147483647 for v in app["version"].split(".")):
        raise CatalogError("Gallery version components must not exceed 2147483647")
    approved_url(application, app["installer"]["sourceUrl"], root)
    policy = json.loads((root / "scripts/source-policy.json").read_text())[application]
    if app["installer"]["type"] not in policy["installerTypes"]:
        raise CatalogError("Installer type is not approved by source policy")
    for command in app["commands"].values():
        target = folder / safe_path(command)
        if target.is_symlink() or not target.is_file():
            raise CatalogError(f"Missing/unsafe PowerShell script: {target}")
    if not allow_placeholders and "REPLACE_" in json.dumps(manifest):
        raise CatalogError(f"{application}: unresolved configuration placeholder; publication is blocked")
    return manifest


def applications(root: Path = ROOT) -> list[str]:
    return sorted(p.parent.name for p in (root / "applications").glob("*/application.yaml"))


def git(*args: str, root: Path = ROOT) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root)


def release_fingerprint(application: str, root: Path = ROOT, ref: str | None = None,
                        *, version_check: bool = False) -> str:
    # Provenance still records the full build inputs. Version approval scopes validator/policy
    # edits so an unrelated catalog entry does not require republishing existing packages.
    inputs = VERSION_INPUTS if version_check else RELEASE_INPUTS
    if ref:
        names = git("ls-tree", "-r", "--name-only", ref, "--",
                    f"applications/{application}", *inputs, root=root).decode().splitlines()
        data = {n: hashlib.sha256(git("show", f"{ref}:{n}", root=root).replace(b"\r\n", b"\n")).hexdigest()
                for n in names}
    else:
        paths = list((root / "applications" / application).rglob("*"))
        paths += [root / n for n in inputs if (root / n).exists()]
        data = {}
        for p in sorted(paths):
            if p.is_symlink():
                raise CatalogError(f"Symlinks are not release inputs: {p}")
            if p.is_file():
                if p.suffix.lower() not in (".ps1", ".yaml", ".json", ".py", ".txt"):
                    raise CatalogError(f"Unexpected release input: {p}")
                # Hash Git's LF-normalized representation on every platform.
                data[p.relative_to(root).as_posix()] = hashlib.sha256(
                    p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if version_check:
        policy_path = "scripts/source-policy.json"
        policy = json.loads(git("show", f"{ref}:{policy_path}", root=root) if ref
                            else (root / policy_path).read_bytes())
        data[policy_path] = hashlib.sha256(canonical(policy[application])).hexdigest()
    return hashlib.sha256(canonical(data)).hexdigest()


def validate_catalog(root: Path = ROOT, *, base: str | None = None,
                     allow_placeholders=False, selected: list[str] | None = None) -> list[dict]:
    if selected is not None and not set(selected).issubset(applications(root)):
        raise CatalogError("Selected application does not exist in this catalog")
    manifests = [load_manifest(n, root, allow_placeholders=allow_placeholders or
                              (selected is not None and n not in selected)) for n in applications(root)]
    seen_ids, seen_names = set(), set()
    for manifest in manifests:
        app = manifest["application"]
        if app["id"].lower() in seen_ids or app["azure"]["applicationName"].lower() in seen_names:
            raise CatalogError("Duplicate application identity/gallery name (including duplicate version)")
        seen_ids.add(app["id"].lower())
        seen_names.add(app["azure"]["applicationName"].lower())
    if base:
        previous_names = git("ls-tree", "-r", "--name-only", base, "--", "applications", root=root).decode().splitlines()
        old_folders = {n.split("/")[1] for n in previous_names if n.endswith("/application.yaml")}
        for name in old_folders:
            if name not in applications(root):
                raise CatalogError("Removing an application requires an explicit retirement design; cleanup is separate")
            if selected is not None and name not in selected:
                continue
            old = yaml.load(git("show", f"{base}:applications/{name}/application.yaml", root=root), Loader=UniqueLoader)["application"]
            new = load_manifest(name, root, allow_placeholders=allow_placeholders)["application"]
            if (old["id"], old["azure"]["applicationName"]) != (new["id"], new["azure"]["applicationName"]):
                raise CatalogError("Application identities cannot change in place")
            fingerprint = release_fingerprint(name, root, version_check=True)
            changed = release_fingerprint(name, root, base, version_check=True) != fingerprint
            # One-time WinSCP upgrade-demo backfill; remove with the 6.7.2 release.
            approved_backfill = (
                (name, new["id"], new["azure"]["applicationName"], old["version"], new["version"])
                == ("winscp", "winscp", "WinSCP", "6.7.1001", "6.5.7")
                and fingerprint == "3a2441357356faea6442a961132116fea366155781e99f99b4a43b589ae4182b"
            )
            if (changed and not approved_backfill
                    and tuple(map(int, new["version"].split("."))) <= tuple(map(int, old["version"].split(".")))):
                raise CatalogError(f"{name}: changed release content requires an increasing gallery version")
    return manifests
