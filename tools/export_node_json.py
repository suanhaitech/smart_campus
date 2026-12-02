"""Generate or check the individual CGraph manifests for campus traffic."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE_DIR = ROOT / "nodes/campus_traffic"
NAMESPACE = "campus_traffic."


def stale_exports(expected):
    for path in sorted(NODE_DIR.glob("*.json")):
        if path in expected:
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if (isinstance(document, dict) and document.get("id") == NAMESPACE + path.stem
                and {"factory", "kind", "meta", "version"}.issubset(document)):
            yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--clean", action="store_true", help="regenerate manifests and remove stale exports")
    action.add_argument("--check", action="store_true", help="verify the generated manifests without writing")
    args = parser.parse_args()

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    from nodes.campus_traffic import catalog

    expected = {
        NODE_DIR / f"{manifest['id'].removeprefix(NAMESPACE)}.json":
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        for manifest in catalog.export_all()
        if manifest["id"].startswith(NAMESPACE)
    }
    if not expected:
        print("No campus traffic nodes found in the catalog.", file=sys.stderr)
        return 1
    stale = list(stale_exports(expected))
    if args.clean:
        for path, content in sorted(expected.items()):
            path.write_text(content, encoding="utf-8")
        for path in stale:
            path.unlink()
        return 0

    invalid = []
    for path, content in sorted(expected.items()):
        try:
            matches = path.read_text(encoding="utf-8") == content
        except (ValueError, OSError):
            matches = False
        if not matches:
            invalid.append(path)
    for path in invalid + stale:
        print(f"{path.relative_to(ROOT)} is missing or out of date. Run with --clean.", file=sys.stderr)
    return int(bool(invalid or stale))


if __name__ == "__main__":
    raise SystemExit(main())
