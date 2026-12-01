import hashlib
import urllib.parse
from urllib.parse import urlparse, urlunparse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.models import VisitedUrl

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "ref_id", "source", "trk", "trkinfo", "original_referer",
    "f_tpr", "position", "sessionid", "trackingid", "li_theme"
}

def normalize_url(url: str) -> str:
    """
    Canonicalize URL to ensure identical pages with tracking tags,
    schemes, or www prefixes map to the exact same hash:
    - Strips 'http://' or 'https://'
    - Strips 'www.' prefix
    - Strips tracking tags (utm_*, ref, trk, etc.)
    - Preserves vital search/job query parameters (q, keywords, location, start, page, jk, id)
    - Strips URL fragments (#section)
    - Strips trailing slashes
    """
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        netloc = parsed.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]

        path = parsed.path.rstrip("/")

        # Keep functional non-tracking query parameters sorted
        query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        clean_pairs = [
            (k, v) for k, v in query_pairs
            if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
        ]
        clean_pairs.sort(key=lambda x: x[0])
        clean_query = urllib.parse.urlencode(clean_pairs)

        if clean_query:
            return f"{netloc}{path}?{clean_query}".lower()
        return f"{netloc}{path}".lower()
    except Exception:
        return url.strip().lower().rstrip("/")

def compute_url_hash(url: str) -> str:
    """Compute SHA-256 hash of the canonical URL."""
    canonical = normalize_url(url)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

class VisitedUrlRepository:
    # In-memory fast cache to minimize DB roundtrips during an active crawl run
    _in_memory_seen_hashes: set[str] = set()

    @classmethod
    def mark_in_memory(cls, url: str):
        cls._in_memory_seen_hashes.add(compute_url_hash(url))

    @classmethod
    def is_seen_in_memory(cls, url: str) -> bool:
        return compute_url_hash(url) in cls._in_memory_seen_hashes

    @staticmethod
    async def is_visited(session: AsyncSession, url: str) -> bool:
        """Check if URL has already been visited (checks memory cache first, then PostgreSQL)."""
        url_hash = compute_url_hash(url)
        if url_hash in VisitedUrlRepository._in_memory_seen_hashes:
            return True

        stmt = select(VisitedUrl.id).where(VisitedUrl.url_hash == url_hash)
        result = await session.execute(stmt)
        visited = result.scalar_one_or_none() is not None

        if visited:
            VisitedUrlRepository._in_memory_seen_hashes.add(url_hash)
        return visited

    @staticmethod
    async def filter_unvisited(session: AsyncSession, urls: list[str]) -> list[str]:
        """Batch-check a list of URLs against in-memory cache and PostgreSQL in 1 query."""
        if not urls:
            return []
        candidates: list[tuple[str, str]] = []
        for u in urls:
            h = compute_url_hash(u)
            if h not in VisitedUrlRepository._in_memory_seen_hashes:
                candidates.append((u, h))
        if not candidates:
            return []
        hashes = [h for _, h in candidates]
        stmt = select(VisitedUrl.url_hash).where(VisitedUrl.url_hash.in_(hashes))
        existing_hashes = set((await session.execute(stmt)).scalars().all())
        VisitedUrlRepository._in_memory_seen_hashes.update(existing_hashes)
        return [u for u, h in candidates if h not in existing_hashes]

    @staticmethod
    async def is_domain_visited(session: AsyncSession, domain: str) -> bool:
        """Check if any URL belonging to this domain has already been explored."""
        clean_domain = domain.lower().replace("www.", "")
        stmt = select(VisitedUrl.id).where(VisitedUrl.domain == clean_domain).limit(1)
        result = await session.execute(stmt)
        return result.scalar_one_or_none() is not None

    @staticmethod
    async def mark_visited(
        session: AsyncSession,
        url: str,
        domain: str,
        page_type: str = "career_page",
        http_status: int = 200,
    ) -> VisitedUrl:
        """Record URL visit in PostgreSQL and local cache."""
        url_hash = compute_url_hash(url)
        clean_domain = domain.lower().replace("www.", "")

        VisitedUrlRepository._in_memory_seen_hashes.add(url_hash)

        stmt = select(VisitedUrl).where(VisitedUrl.url_hash == url_hash)
        result = await session.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing:
            return existing

        visited = VisitedUrl(
            url_hash=url_hash,
            full_url=url,
            domain=clean_domain,
            page_type=page_type,
            http_status=http_status,
        )
        session.add(visited)
        await session.commit()
        await session.refresh(visited)
        return visited
