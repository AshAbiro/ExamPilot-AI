"""Source registry CLI.

    python -m data_pipeline.source_registry validate [--file PATH]
    python -m data_pipeline.source_registry check-links [--file PATH] [--output report.json]

``check-links`` makes one polite request per source (see link_check.py).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from data_pipeline.acquisition.policy import AcquisitionPolicy
from data_pipeline.source_registry.link_check import LinkChecker, build_client
from data_pipeline.source_registry.loader import (
    DEFAULT_REGISTRY_PATH,
    RegistryValidationError,
    load_registry,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m data_pipeline.source_registry")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "check-links"):
        p = sub.add_parser(name)
        p.add_argument("--file", type=Path, default=DEFAULT_REGISTRY_PATH)
        if name == "check-links":
            p.add_argument("--output", type=Path, help="write a JSON report here")
    args = parser.parse_args(argv)

    try:
        registry = load_registry(args.file)
    except RegistryValidationError as exc:
        print(exc)
        return 1

    if args.command == "validate":
        categories = Counter(s.category for s in registry.sources)
        configured = [s for s in registry.sources if s.crawl_policy != "none"]
        print(f"OK: {len(registry.sources)} sources (schema_version {registry.schema_version})")
        for category, count in sorted(categories.items()):
            print(f"  {category}: {count}")
        print(f"  with a discovery configuration: {len(configured)} (none is enabled by import)")
        return 0

    policy = AcquisitionPolicy()
    with build_client(policy) as client:
        results = LinkChecker(client, policy).check_all(
            [(s.slug, s.base_url) for s in registry.sources]
        )
    for r in results:
        print(f"{r.status:<18} {r.http_status or '-':<4} {r.slug:<28} {r.final_url or r.url}")
    summary = Counter(r.status for r in results)
    print("summary:", dict(summary))
    if args.output:
        args.output.write_text(json.dumps([asdict(r) for r in results], indent=2), encoding="utf-8")
        print(f"report written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
