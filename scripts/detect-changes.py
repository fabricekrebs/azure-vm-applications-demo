import argparse
import json
import os

from catalog import ROOT, VERSION_INPUTS, applications, git, release_fingerprint


def detect(base, head="HEAD", root=ROOT):
    all_apps = applications(root)
    if not base or set(base) == {"0"}:
        return all_apps
    paths = git("diff", "--name-only", "--no-renames", base, head, "--", root=root).decode().splitlines()
    if set(paths).intersection(VERSION_INPUTS):
        return all_apps
    changed = {p.split("/")[1] for p in paths if p.startswith("applications/") and len(p.split("/")) > 2}
    if "scripts/source-policy.json" in paths:
        changed.update(
            name for name in all_apps if name not in changed
            and release_fingerprint(name, root, base, version_check=True)
            != release_fingerprint(name, root, head, version_check=True)
        )
    return sorted(changed & set(all_apps))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    names = detect(args.base, args.head)
    matrix = {"include": [{"application": n} for n in names]}
    print(json.dumps(matrix))
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write(f"matrix={json.dumps(matrix)}\n")
            stream.write(f"has_changes={'true' if names else 'false'}\n")


if __name__ == "__main__":
    main()
