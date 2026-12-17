#!/usr/bin/env python3
"""Explicitly migrate older custom voice metadata to the new manifest schema.

This operator utility is not part of runtime voice navigation. It produces a
separate YAML file and never modifies or overwrites either existing file.
Other configuration values remain unchanged; YAML comments are not copied.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path

import yaml


def migrate(data: dict) -> tuple[dict, int]:
    """Return a migrated copy; reject ambiguity instead of choosing a key."""
    result = deepcopy(data)
    count = 0
    for domain in (result.get("domains") or {}).values():
        if not isinstance(domain, dict):
            continue
        for entry in domain.get("tools") or []:
            meta = entry.get("voice_quick_read")
            if not isinstance(meta, dict) or "label_field" not in meta:
                continue
            if "display_key" in meta:
                raise ValueError(
                    "Mixed legacy and new voice display keys; review manually"
                )
            meta["display_key"] = meta.pop("label_field")
            count += 1
    return result, count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.destination.resolve():
        parser.error("Select a new destination; the source will not be modified")
    try:
        data = yaml.safe_load(args.source.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected a manifest mapping")
        migrated, count = migrate(data)
        with args.destination.open("x", encoding="utf-8") as out:
            yaml.safe_dump(migrated, out, sort_keys=False, allow_unicode=True)
    except FileExistsError:
        parser.error("Destination already exists")
    except (ValueError, OSError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    print(
        f"Migrated {count} voice display declarations. Review before configuring the new file."
    )


if __name__ == "__main__":
    main()
