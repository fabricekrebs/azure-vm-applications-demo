import argparse
import os
from pathlib import Path
import sys

import requests

from catalog import ROOT, CatalogError, approved_url, load_manifest, sha256


def download(application, url, expected, destination, root=ROOT):
    approved_url(application, url, root)
    original = url
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".partial")
    try:
        # Validate EVERY redirect before sending a request to its destination.
        with requests.Session() as session:
            session.trust_env = False
            for _ in range(6):
                approved_url(application, url, root, redirected_from=original)
                response = session.get(url, stream=True, allow_redirects=False, timeout=(30, 180))
                if response.is_redirect:
                    from urllib.parse import urljoin
                    location = urljoin(url, response.headers["Location"])
                    response.close()
                    url = location
                    continue
                response.raise_for_status()
                with response, temporary.open("wb") as stream:
                    size = 0
                    for chunk in response.iter_content(1024 * 1024):
                        size += len(chunk)
                        if size > 2 * 1024**3:
                            raise CatalogError("Installer exceeds the reviewed 2 GiB bootstrapper/MSI limit")
                        stream.write(chunk)
                break
            else:
                raise CatalogError("Too many installer redirects")
        if sha256(temporary) != expected:
            raise CatalogError("SHA256 mismatch: installer is not the approved content")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--application", required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "downloads")
    args = parser.parse_args()
    installer = load_manifest(args.application, allow_placeholders=True)["application"]["installer"]
    print(download(args.application, installer["sourceUrl"], installer["sha256"],
                   args.output / args.application / installer["fileName"]))


if __name__ == "__main__":
    try:
        main()
    except (CatalogError, requests.RequestException, OSError) as error:
        print(f"DOWNLOAD FAILED: {error}", file=sys.stderr)
        sys.exit(1)
