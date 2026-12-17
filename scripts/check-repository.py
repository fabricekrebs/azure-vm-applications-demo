"""Unprivileged PR hygiene checks over Git files, never generated downloads."""
from pathlib import PurePosixPath
import re
import sys

from catalog import git


def main():
    problems = []
    files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    for name in filter(None, files):
        path = PurePosixPath(name)
        if path.suffix.lower() in (".exe", ".msi", ".zip", ".pfx", ".pem", ".key", ".tfstate", ".tfplan"):
            problems.append(f"Forbidden binary/state/key file: {name}")
            continue
        from catalog import ROOT
        source = ROOT / name
        if not source.is_file() or source.stat().st_size > 2 * 1024**2:
            problems.append(f"Missing, linked or oversized source file: {name}")
            continue
        if source.is_symlink():
            problems.append(f"Symlink is not allowed in source: {name}")
        content = source.read_text(encoding="utf-8")
        if re.search(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|AccountKey=[A-Za-z0-9+/]{40,}", content):
            problems.append(f"Possible credential material: {name}")
    if problems:
        raise SystemExit("\n".join(problems))
    print("Repository hygiene passed: no installer binaries, state, keys or recognized token patterns")


if __name__ == "__main__":
    main()
