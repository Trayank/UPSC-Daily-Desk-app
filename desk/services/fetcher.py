"""RSS feed fetching and ingestion service."""
import logging
from dataclasses import dataclass, field

import feedparser
import requests
from django.db import IntegrityError
from django.utils import timezone

from desk.models import Article, FeedSource
from desk.upsc_tags import auto_tag_text
from desk.utils import (
    canonicalize_url,
    compute_url_hash,
    parse_feed_datetime,
    strip_html_and_truncate,
    to_ist_date,
)

logger = logging.getLogger(__name__)

FETCH_USER_AGENT = "UPSCDailyDesk/1.0 (+https://github.com/upsc-daily-desk; private-study-aggregator)"
FETCH_TIMEOUT_SECONDS = 15


@dataclass
class FetchStats:
    fetched: int = 0
    added: int = 0
    skipped: int = 0
    errors: int = 0
    details: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "fetched": self.fetched,
            "added": self.added,
            "skipped": self.skipped,
            "errors": self.errors,
        }


def fetch_single_feed(source: FeedSource, stats: FetchStats, session: requests.Session | None = None) -> None:
    """Fetch and ingest entries from one FeedSource without raising on network/XML issues."""
    client = session or requests
    headers = {"User-Agent": FETCH_USER_AGENT}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified

    try:
        response = client.get(source.rss_url, headers=headers, timeout=FETCH_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        stats.errors += 1
        stats.details.append({"source": source.slug, "status": "error", "reason": str(exc)})
        logger.warning("Failed to fetch feed %s: %s", source.rss_url, exc)
        return

    now = timezone.now()

    if response.status_code == 304:
        source.last_fetched_at = now
        source.save(update_fields=["last_fetched_at"])
        stats.fetched += 1
        stats.details.append({"source": source.slug, "status": "not_modified"})
        return

    if response.status_code >= 400:
        stats.errors += 1
        stats.details.append(
            {"source": source.slug, "status": "http_error", "code": response.status_code}
        )
        logger.warning("HTTP %s fetching feed %s", response.status_code, source.rss_url)
        return

    parsed = feedparser.parse(response.content)
    entries = getattr(parsed, "entries", []) or []
    if getattr(parsed, "bozo", False) and not entries:
        stats.errors += 1
        stats.details.append(
            {
                "source": source.slug,
                "status": "malformed_xml",
                "reason": str(getattr(parsed, "bozo_exception", "Unknown XML error")),
            }
        )
        logger.warning("Malformed XML from %s: %s", source.rss_url, getattr(parsed, "bozo_exception", ""))
        return

    stats.fetched += 1
    source.etag = response.headers.get("ETag", source.etag) or ""
    source.last_modified = response.headers.get("Last-Modified", source.last_modified) or ""
    source.last_fetched_at = now
    source.save(update_fields=["etag", "last_modified", "last_fetched_at"])

    # Collect existing hashes in batch to minimize per-entry DB queries.
    candidate_entries = []
    candidate_hashes = []
    for entry in entries:
        raw_link = (entry.get("link") or "").strip()
        if not raw_link:
            stats.skipped += 1
            continue
        canonical_url = canonicalize_url(raw_link)
        if not canonical_url:
            stats.skipped += 1
            continue
        url_hash = compute_url_hash(canonical_url)
        candidate_entries.append((entry, canonical_url, url_hash))
        candidate_hashes.append(url_hash)

    existing_hashes = set(
        Article.objects.filter(url_hash__in=candidate_hashes).values_list("url_hash", flat=True)
    )
    seen_in_run: set[str] = set()
    feed_added = 0

    for entry, canonical_url, url_hash in candidate_entries:
        if url_hash in existing_hashes or url_hash in seen_in_run:
            stats.skipped += 1
            continue
        seen_in_run.add(url_hash)

        title = strip_html_and_truncate(entry.get("title") or "Untitled Article", max_length=480)
        raw_summary = entry.get("summary") or entry.get("description") or ""
        if not raw_summary and entry.get("content"):
            content_list = entry.get("content")
            if isinstance(content_list, list) and content_list:
                raw_summary = content_list[0].get("value", "")
        summary = strip_html_and_truncate(raw_summary, max_length=400)

        published_at = parse_feed_datetime(entry)
        digest_date = to_ist_date(published_at)
        tags = auto_tag_text(title, summary)

        try:
            Article.objects.create(
                source=source,
                title=title,
                url=canonical_url,
                url_hash=url_hash,
                summary=summary,
                published_at=published_at,
                digest_date=digest_date,
                gs_tags=tags,
                is_manual=False,
            )
            stats.added += 1
            feed_added += 1
        except IntegrityError:
            stats.skipped += 1

    stats.details.append({"source": source.slug, "status": "ok", "added": feed_added})


def fetch_all_feeds() -> FetchStats:
    """Fetch all active FeedSources and return aggregated FetchStats."""
    stats = FetchStats()
    sources = FeedSource.objects.filter(is_active=True).order_by("id")
    with requests.Session() as session:
        for source in sources:
            fetch_single_feed(source, stats, session=session)
    return stats
