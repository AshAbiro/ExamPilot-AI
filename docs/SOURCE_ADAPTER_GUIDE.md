# Adding a source or a discovery adapter

## New examination source
1. Add an entry to `data_pipeline/source_registry/sources.yaml` (schema v2). Required: slug, name,
   organization, base_url, category, authority. Leave unknown facts empty; never guess URLs.
2. Discovery is optional: set `crawl_policy`, `approved_domains` and a `discovery.methods` list only
   for publicly accessible pages whose robots.txt permits it. Commercial platforms must stay `none`.
3. `python -m data_pipeline.source_registry validate`, then `python -m app.cli import-sources`.
4. Try it without writing: `python -m app.cli discover SLUG --dry-run --max-pages 5 --actor you`.
5. Enabling scheduled discovery is a separate operator decision (`sources enable SLUG --actor you`).

## New adapter
1. Add a config model in `data_pipeline/discovery/config.py` with a `minimum_policy`.
2. Implement the `DiscoveryAdapter` protocol (`adapters/base.py`): fetch only through
   `ctx.fetcher` (never httpx directly), call `ctx.take_page()` per page, emit items with
   `ctx.emit`, isolate per-URL errors with `is_recoverable`, stop on 403/429.
3. Register it in `DEFAULT_ADAPTERS`, add the method to `MethodName` and the backend
   `DiscoveryMethod` enum (+ migration); `test_enum_consistency.py` checks they agree.
4. Tests with `data_pipeline/tests/discovery_fakes.FakeWeb` — never real websites in CI.
