"""Helpers for database tests of discovery: fake web, configured sources, factories."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.enums import CrawlPolicy
from app.models.resource import Source
from data_pipeline.discovery.engine import DiscoveryEngine
from data_pipeline.tests.discovery_fakes import FakeWeb, make_engine

IELTS = "https://www.ielts.org"


def sitemap(*paths: str, root: str = IELTS) -> str:
    urls = "".join(f"<url><loc>{root}{p}</loc></url>" for p in paths)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'


def session_factory_for(session: Session) -> sessionmaker[Session]:
    """Sessions on the test's connection: their commits are savepoints, rolled back later."""
    return sessionmaker(
        bind=session.connection(), join_transaction_mode="create_savepoint", expire_on_commit=False
    )


def configure_source(
    session: Session,
    slug: str = "ielts-official",
    *,
    methods: list[dict[str, object]] | None = None,
    policy: CrawlPolicy = CrawlPolicy.FEEDS_AND_SITEMAPS,
    domains: tuple[str, ...] = ("ielts.org",),
) -> Source:
    source = session.scalars(select(Source).where(Source.slug == slug)).one()
    source.crawl_policy = policy
    source.approved_domains = list(domains)
    configured = (
        methods if methods is not None else [{"type": "sitemap", "urls": [f"{IELTS}/sitemap.xml"]}]
    )
    source.discovery_config = {"methods": configured}
    source.discovery_methods = [str(m["type"]) for m in configured]
    session.flush()
    return source


class Clock:
    """Mutable 'now' for services under test."""

    def __init__(self, start: datetime | None = None) -> None:
        self.value = start or datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value


def engine_factory(web: FakeWeb) -> Callable[[], DiscoveryEngine]:
    return lambda: make_engine(web)
