import argparse
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from catalog import ROOT, CatalogError, git, load_manifest, release_fingerprint, validate_catalog
from package import create_package, verify_installer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--application", required=True)
    parser.add_argument("--downloads", type=Path, default=ROOT / "downloads")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--layout", type=Path)
    parser.add_argument("--layout-container-url", default=os.getenv("AZURE_LAYOUT_CONTAINER_URL"))
    args = parser.parse_args()
    validate_catalog(selected=[args.application])
    manifest = load_manifest(args.application)
    commit = git("rev-parse", "HEAD").decode().strip()
    if release_fingerprint(args.application, ref=commit) != release_fingerprint(args.application):
        raise CatalogError("Release inputs differ from HEAD; commit the approved inputs before building")
    app = manifest["application"]
    installer = args.downloads / args.application / app["installer"]["fileName"]
    verify_installer(args.application, installer, manifest)
    with ExitStack() as temporary:
        layout = args.layout
        if app["installer"]["type"] == "ssms-layout" and layout is None:
            # Vendor layout tooling requires short paths; a checkout can already exceed 80 characters.
            layout = Path(temporary.enter_context(tempfile.TemporaryDirectory(
                prefix="ssms-", dir=os.getenv("RUNNER_TEMP"))))
            spec = importlib.util.spec_from_file_location("prepare_layout", ROOT / "scripts/prepare-layout.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.prepare(installer, layout, app)
        archive, record = create_package(args.application, installer, args.output, manifest, commit,
                                         os.getenv("GITHUB_RUN_ID", "local"),
                                         os.getenv("GITHUB_REPOSITORY", "local"), layout=layout,
                                         layout_container_url=args.layout_container_url)
    print(json.dumps({"package": str(archive), "provenance": str(record)}))


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, OSError, subprocess.SubprocessError) as error:
        print(f"BUILD FAILED: {error}", file=sys.stderr)
        sys.exit(1)
