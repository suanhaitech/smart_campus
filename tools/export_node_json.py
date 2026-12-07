#!/usr/bin/env python3
"""Synchronize colocated JSON manifests with Python node declarations.

The exporter recursively scans ``nodes/`` and writes one JSON manifest for
each node class. Manifest filenames are derived from class names rather than
Python module names, so a module may declare multiple nodes. For example:

  PointSource -> point_source.json
  ObjectSource -> object_source.json

Existing manifests are overwritten so Python declaration changes are reflected
in JSON. Use ``--clean`` to remove stale manifests whose paired Python file no
longer exists.
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parent
DEFAULT_NODE_ROOT = REPO_ROOT / "nodes"


def _prepend_sys_path(path: Path) -> None:
    if path.exists():
        path_text = str(path)
        if path_text not in sys.path:
            sys.path.insert(0, path_text)


def bootstrap_local_imports(extra_pythonpath: list[Path]) -> None:
    """Make the repository and sibling development checkouts importable."""
    candidates = [
        REPO_ROOT / "src",
        WORKSPACE_ROOT / "cgraph" / "src",
        WORKSPACE_ROOT / "fealpy",
        *extra_pythonpath,
    ]
    for path in reversed(candidates):
        _prepend_sys_path(path.resolve())


def safe_json_value(value: Any) -> Any:
    """Return a JSON-serializable copy of a manifest value."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(key): safe_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_json_value(item) for item in value]
    if isinstance(value, set):
        return [safe_json_value(item) for item in sorted(value, key=repr)]
    if isinstance(value, Path):
        return str(value)
    return repr(value)


def load_node_records(node_root: Path) -> list[dict[str, Any]]:
    """Load node types and retain the Python source file for each manifest."""
    from cgraph.library import NodeCatalog

    resolved_root = node_root.resolve()
    catalog = NodeCatalog(resolved_root)
    catalog.refresh()

    records: list[dict[str, Any]] = []
    for node_type in catalog.list_types():
        source_file = Path(inspect.getfile(node_type)).resolve()
        try:
            source_file.relative_to(resolved_root)
        except ValueError as exc:
            raise ValueError(
                f"node source is outside the node root: {source_file}"
            ) from exc
        if source_file.name.startswith("_"):
            raise ValueError(
                f"node declarations cannot use helper filenames: {source_file}"
            )
        records.append(
            {
                "class_name": node_type.__name__,
                "source_file": source_file,
                "manifest": safe_json_value(node_type.manifest_dict()),
            }
        )

    records.sort(
        key=lambda record: (
            str(record["source_file"].relative_to(resolved_root)),
            record["class_name"],
        )
    )
    return records


def render_json(payload: Any) -> str:
    return f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n"


def class_name_to_stem(class_name: str) -> str:
    """Convert a PascalCase node class name to a stable snake_case stem."""
    words = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", class_name)
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", words).lower()
    return re.sub(r"(?<=\d)_d(?=_|$)", "d", words)


def build_export_files(
    node_root: Path,
) -> tuple[list[dict[str, Any]], dict[Path, str]]:
    resolved_root = node_root.resolve()
    records = load_node_records(resolved_root)
    rendered: dict[Path, str] = {}

    for record in records:
        source_file: Path = record["source_file"]
        manifest: dict[str, Any] = record["manifest"]
        detail_file = source_file.with_name(
            f"{class_name_to_stem(record['class_name'])}.json"
        )
        if detail_file in rendered:
            raise ValueError(
                f"node classes map to the same manifest filename: {detail_file}"
            )
        rendered[detail_file] = render_json(manifest)

    return records, rendered


def check_files(rendered: dict[Path, str]) -> list[str]:
    problems: list[str] = []
    for path, expected in rendered.items():
        if not path.is_file():
            problems.append(f"missing: {path}")
            continue
        if path.read_text(encoding="utf-8") != expected:
            problems.append(f"changed: {path}")
    return problems


def write_files(rendered: dict[Path, str]) -> None:
    for path, text in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def find_stale_json_files(
    node_root: Path,
    rendered: dict[Path, str],
) -> list[Path]:
    """Return JSON files that are not part of the current export result."""
    resolved_root = node_root.resolve()
    keep_files = {path.resolve() for path in rendered}
    return sorted(
        path
        for path in resolved_root.rglob("*.json")
        if path.resolve() not in keep_files
    )


def remove_files(paths: list[Path]) -> None:
    for path in paths:
        path.unlink()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--node-root",
        type=Path,
        default=DEFAULT_NODE_ROOT,
        help="Directory containing Python node declarations.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files without writing them.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List files that would be written.",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove stale node JSON files not produced by the current scan.",
    )
    parser.add_argument(
        "--extra-pythonpath",
        type=Path,
        action="append",
        default=[],
        help="Additional import root; may be supplied multiple times.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check and args.dry_run:
        parser.error("--check cannot be combined with --dry-run")
    if args.check and args.clean:
        parser.error("--check cannot be combined with --clean")

    bootstrap_local_imports(args.extra_pythonpath)
    try:
        records, rendered = build_export_files(args.node_root)
    except Exception as exc:
        parser.exit(status=1, message=f"paired node export failed: {exc}\n")
    stale_files = find_stale_json_files(args.node_root, rendered)

    if args.check:
        problems = check_files(rendered)
        if problems:
            print(f"Node JSON is out of sync for {len(records)} nodes:")
            for problem in problems:
                print(problem)
            print("Run: python tools/export_node_json.py")
            return 1
        print(f"Node JSON is in sync for {len(records)} nodes.")
        return 0

    if args.dry_run:
        print(f"Would export {len(records)} node manifests:")
        for path in rendered:
            print(path)
        if args.clean:
            print(f"Would remove {len(stale_files)} stale JSON files:")
            for path in stale_files:
                print(path)
        return 0

    write_files(rendered)
    if args.clean:
        remove_files(stale_files)
    print(f"Exported {len(records)} node JSON files.")
    if args.clean:
        print(f"Removed {len(stale_files)} stale JSON files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
