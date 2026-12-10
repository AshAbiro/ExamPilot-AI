"""Public metadata API adapters: GitHub repositories and Hugging Face datasets.

Unauthenticated requests only: no tokens are sent, so rate limits are low and
are respected (HTTP 403/429 stops the method). Gated or private datasets are
never accessed; a gated dataset's public card is recorded with an access note.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import ClassVar
from urllib.parse import quote

from data_pipeline.discovery.adapters.base import AdapterContext, is_recoverable
from data_pipeline.discovery.config import GithubRepositoryConfig, HuggingFaceDatasetConfig
from data_pipeline.discovery.http import FetchError, FetchResult
from data_pipeline.discovery.models import DiscoveredItem, HttpMetadata, MethodName
from data_pipeline.discovery.parsers.api import (
    ApiParseError,
    ApiResourceMetadata,
    parse_github_repository,
    parse_huggingface_dataset,
)

GITHUB_API = "api.github.com"
HUGGINGFACE_HOST = "huggingface.co"


def _json(result: FetchResult) -> object:
    try:
        return json.loads(result.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiParseError("response is not valid JSON") from exc


def _emit(
    ctx: AdapterContext, meta: ApiResourceMetadata, method: MethodName, result: FetchResult
) -> None:
    canonical = ctx.canonical(meta.url)
    if canonical is None:
        ctx.note(method, meta.url, "outside_approved_domains")
        return
    ctx.emit(
        DiscoveredItem(
            url=meta.url,
            canonical_url=canonical,
            source_slug=ctx.spec.slug,
            method=method,
            discovered_at=ctx.now(),
            title=meta.title,
            description=meta.description,
            resource_type_hint="dataset" if method == "huggingface_dataset" else None,
            language_hint=",".join(meta.language_codes) or None,
            publication_date=None,  # APIs report update times, not publication dates
            http=HttpMetadata(
                status=result.status,
                final_url=None,
                etag=result.headers.get("etag"),
                last_modified=result.headers.get("last-modified"),
                content_type=result.content_type,
            ),
            external_id=meta.external_id,
            declared_license=meta.declared_license,
            keywords=meta.keywords,
            access_note=meta.access_note,
        )
    )


def _discover_each(
    ctx: AdapterContext,
    method: MethodName,
    *,
    api_host: str,
    identifiers: list[str],
    url_for: Callable[[str], str],
    parse: Callable[[object, str], ApiResourceMetadata],
) -> bool:
    """Fetch each listed identifier; one missing or malformed entry does not
    stop the others. Budget, cancellation and limit errors still propagate."""
    domains = (*ctx.domains, api_host)
    complete = True
    for identifier in identifiers:
        ctx.take_page()
        url = url_for(identifier)
        try:
            result = ctx.fetcher.fetch(url, domains=domains, kind="api")
            meta = parse(_json(result), identifier)
        except FetchError as exc:
            if not is_recoverable(exc) or exc.http_status == 403:
                raise  # rate limited or refused: stop calling this API for the run
            complete = False
            continue
        except ApiParseError as exc:
            ctx.note(method, url, "parse_error", str(exc))
            complete = False
            continue
        _emit(ctx, meta, method, result)
    return complete


class GithubRepositoryAdapter:
    method: ClassVar[MethodName] = "github_repository"
    api_domains: ClassVar[tuple[str, ...]] = (GITHUB_API,)

    def discover(self, ctx: AdapterContext, config: GithubRepositoryConfig) -> bool:
        return _discover_each(
            ctx,
            self.method,
            api_host=GITHUB_API,
            identifiers=config.repos,
            url_for=lambda repo: f"https://{GITHUB_API}/repos/{quote(repo, safe='/')}",
            parse=lambda payload, _repo: parse_github_repository(payload),
        )


class HuggingFaceDatasetAdapter:
    method: ClassVar[MethodName] = "huggingface_dataset"
    api_domains: ClassVar[tuple[str, ...]] = (HUGGINGFACE_HOST,)

    def discover(self, ctx: AdapterContext, config: HuggingFaceDatasetConfig) -> bool:
        return _discover_each(
            ctx,
            self.method,
            api_host=HUGGINGFACE_HOST,
            identifiers=config.datasets,
            url_for=lambda dataset: (
                f"https://{HUGGINGFACE_HOST}/api/datasets/{quote(dataset, safe='/')}"
            ),
            parse=parse_huggingface_dataset,
        )
