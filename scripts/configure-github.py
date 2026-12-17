"""Apply the actual GitHub ruleset; dry run by default. No Azure operations."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def api(method, endpoint, body=None):
    command = ["gh", "api", "--method", method, endpoint]
    if body is not None:
        command.extend(["--input", "-"])
    result = subprocess.run(command, input=json.dumps(body) if body is not None else None,
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout) if result.stdout.strip() else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True, help="owner/repository")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    config = json.loads((ROOT / ".github/rulesets/main.json").read_text())
    print(json.dumps(config, indent=2))
    if not args.execute:
        print("DRY RUN: no GitHub settings changed")
        return
    endpoint = f"repos/{args.repository}/rulesets"
    rulesets = api("GET", endpoint + "?per_page=100")
    if len(rulesets) == 100:
        raise RuntimeError("Ruleset list may be paginated; inspect settings before applying")
    matching = [r for r in rulesets if r["name"] == config["name"]]
    if len(matching) > 1:
        raise RuntimeError("Multiple matching rulesets; refuse ambiguous update")
    result = api("PUT", f"{endpoint}/{matching[0]['id']}", config) if matching else api("POST", endpoint, config)
    confirmed = api("GET", f"{endpoint}/{result['id']}")
    # GitHub enriches rule parameters with server defaults. Verify every configured
    # invariant without mistaking additional documented defaults for failed writes.
    def contains(actual, expected):
        if isinstance(expected, dict):
            return isinstance(actual, dict) and all(k in actual and contains(actual[k], v) for k, v in expected.items())
        if isinstance(expected, list):
            return isinstance(actual, list) and len(actual) == len(expected) and all(
                contains(a, e) for a, e in zip(actual, expected))
        return actual == expected

    for key in ("enforcement", "bypass_actors", "conditions", "rules"):
        if not contains(confirmed[key], config[key]):
            raise RuntimeError(f"GitHub ruleset verification differs: {key}")
    print(f"Verified active ruleset {result['id']} in {args.repository}. No bypass actors.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        details = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
        print(f"GITHUB CONFIGURATION FAILED: {details}", file=sys.stderr)
        sys.exit(1)
