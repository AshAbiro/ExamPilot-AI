"""Offline benchmark of the discovery pipeline (no network, no database).

Measures, on synthetic but realistic inputs:

* sitemap parsing + filtering through the real engine (fake HTTP transport),
* rule-based classification throughput,
* metadata fingerprinting (deduplication) throughput,
* CSV export with formula neutralisation.

Politeness delays are part of real runs; here the clock is faked so the numbers
show the CPU cost of the pipeline itself. Results vary by machine: report them
with the machine description, never as fixed facts.

    python scripts/benchmark_discovery.py [--urls 20000] [--repeat 3] [--json out.json]
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import statistics
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_pipeline.classification import ClassificationInput, RuleBasedClassifier  # noqa: E402
from data_pipeline.deduplication.fingerprints import (  # noqa: E402
    metadata_fingerprint,
    title_fingerprint,
)
from data_pipeline.discovery.models import DiscoveredItem  # noqa: E402
from data_pipeline.export import write_csv  # noqa: E402
from data_pipeline.tests.discovery_fakes import FakeWeb, make_engine, make_spec  # noqa: E402

SITE = "https://example.org"
_TITLES = (
    "IELTS Academic Reading sample questions",
    "BRAC University undergraduate admission circular 2027",
    "ভর্তি পরীক্ষার সিলেবাস ২০২৭",
    "=cmd|' /C calc'!A0 suspicious title",
    "Exam notice: changes to the speaking test",
)


def _sitemap(count: int) -> str:
    urls = "".join(
        f"<url><loc>{SITE}/{'notices' if i % 3 else 'news'}/item-{i}</loc>"
        f"<lastmod>2026-11-{1 + i % 28:02d}</lastmod></url>"
        for i in range(count)
    )
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'


def _items(count: int) -> list[DiscoveredItem]:
    now = datetime(2026, 12, 10, tzinfo=UTC)
    return [
        DiscoveredItem(
            url=f"{SITE}/r/{i}",
            canonical_url=f"{SITE}/r/{i}",
            source_slug="bench",
            method="sitemap",
            discovered_at=now,
            title=f"{_TITLES[i % len(_TITLES)]} #{i}",
            description="Official information for candidates." if i % 2 else None,
        )
        for i in range(count)
    ]


def _time(fn: Callable[[], object], repeat: int) -> tuple[float, object]:
    samples: list[float] = []
    result: object = None
    for _ in range(repeat):
        start = time.perf_counter()
        result = fn()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples), result


def run(urls: int, repeat: int) -> dict[str, object]:
    web = FakeWeb()
    web.xml(f"{SITE}/sitemap.xml", _sitemap(urls))
    spec = make_spec(
        [
            {
                "type": "sitemap",
                "urls": [f"{SITE}/sitemap.xml"],
                "include_paths": ["/notices/*"],
                "max_urls": 5000,  # the configuration maximum
            }
        ],
        policy="feeds_and_sitemaps",
    )

    def discover() -> int:
        return len(make_engine(web, max_items_per_run=20_000).run(spec).items)

    discover_s, emitted = _time(discover, repeat)

    items = _items(urls)
    classifier = RuleBasedClassifier()
    inputs = [
        ClassificationInput.from_item(i, source_category="english_proficiency") for i in items
    ]
    classify_s, _ = _time(lambda: [classifier.classify(x) for x in inputs], repeat)

    def fingerprint() -> int:
        return len(
            {
                metadata_fingerprint({"title": i.title, "description": i.description})
                for i in items
                if title_fingerprint(i.title)
            }
        )

    fingerprint_s, unique = _time(fingerprint, repeat)

    rows = [
        {"resource_id": str(n), "title": i.title, "resource_url": i.url}
        for n, i in enumerate(items)
    ]
    export_s, _ = _time(lambda: write_csv(rows, io.StringIO()), repeat)

    def rate(seconds: float, n: int) -> float:
        return round(n / seconds) if seconds else 0.0

    return {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor() or "unknown",
        },
        "inputs": {"sitemap_urls": urls, "repeat": repeat, "statistic": "median"},
        "sitemap_discovery": {
            "seconds": round(discover_s, 4),
            "urls_listed": urls,
            "items_emitted_after_filters": emitted,
            "urls_per_second": rate(discover_s, urls),
        },
        "classification": {
            "seconds": round(classify_s, 4),
            "items_per_second": rate(classify_s, urls),
        },
        "fingerprinting": {
            "seconds": round(fingerprint_s, 4),
            "items_per_second": rate(fingerprint_s, urls),
            "unique_fingerprints": unique,
        },
        "csv_export": {"seconds": round(export_s, 4), "rows_per_second": rate(export_s, urls)},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--urls", type=int, default=20_000)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if not 1 <= args.urls <= 50_000:
        parser.error("--urls must be between 1 and 50000 (the sitemap protocol limit)")
    result = run(args.urls, max(1, args.repeat))
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
