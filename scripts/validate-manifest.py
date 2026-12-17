import argparse
import sys

from catalog import CatalogError, load_manifest, validate_catalog


def main():
    parser = argparse.ArgumentParser(description="Validate all catalog identities and release contracts")
    parser.add_argument("--base")
    parser.add_argument("--application", help="Strictly validate only this affected application; still check all identities")
    parser.add_argument("--allow-placeholders", action="store_true", help="Scaffolding inspection ONLY, never publishing")
    args = parser.parse_args()
    try:
        manifests = validate_catalog(base=args.base, allow_placeholders=args.allow_placeholders,
                                     selected=[args.application] if args.application else None)
        if args.application:
            manifests = [load_manifest(args.application, allow_placeholders=args.allow_placeholders)]
    except (CatalogError, OSError, ValueError) as error:
        print(f"VALIDATION FAILED: {error}", file=sys.stderr)
        return 1
    for manifest in manifests:
        app = manifest["application"]
        print(f"{app['id']} {app['version']}: valid" + (" (placeholder inspection only)" if args.allow_placeholders else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
