"""Utility helpers for URL canonicalization, HTML stripping, and IST dates."""
import calendar
import hashlib
import html
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

from django.utils import timezone as dj_timezone

IST = ZoneInfo("Asia/Kolkata")

_TRACKING_QUERY_PREFIXES = ("utm_",)
_TRACKING_QUERY_KEYS = {
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "ref_src",
    "si",
}


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags while ignoring embedded script/style blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style"}:
            self._skip_depth += 1
        elif tag.lower() in {"p", "br", "div", "li", "tr"}:
            self._chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag.lower() in {"p", "br", "div", "li", "tr"}:
            self._chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        return " ".join(self._chunks)


def strip_html_and_truncate(raw_html: str, max_length: int = 400) -> str:
    """Strip HTML tags/entities and truncate cleanly near word boundary."""
    if not raw_html:
        return ""
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    text = html.unescape(parser.get_text())
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_length:
        return text
    clipped = text[: max_length - 1].rsplit(" ", 1)[0].strip()
    if not clipped:
        clipped = text[: max_length - 1].strip()
    return f"{clipped}…"


def canonicalize_url(raw_url: str) -> str:
    """Normalize URL and remove common tracking parameters."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_QUERY_PREFIXES)
        and k.lower() not in _TRACKING_QUERY_KEYS
    ]
    query = urlencode(query_pairs)
    return urlunparse((scheme, netloc, path, parsed.params, query, ""))


def compute_url_hash(url: str) -> str:
    """Compute SHA-256 hex digest of a canonicalized URL."""
    canonical = canonicalize_url(url) or (url or "").strip()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def to_ist_date(dt: datetime) -> date:
    """Convert a datetime to its calendar date in Asia/Kolkata."""
    if dj_timezone.is_naive(dt):
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).date()


def parse_feed_datetime(entry) -> datetime:
    """Extract aware UTC datetime from a feedparser entry."""
    struct_time = entry.get("published_parsed") or entry.get("updated_parsed")
    if struct_time:
        try:
            timestamp = calendar.timegm(struct_time)
            return datetime.fromtimestamp(timestamp, tz=timezone.utc)
        except (OverflowError, TypeError, ValueError):
            pass
    return dj_timezone.now()
