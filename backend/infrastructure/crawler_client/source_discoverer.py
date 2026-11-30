import asyncio
import logging
import time
import urllib.parse
from bs4 import BeautifulSoup

from infrastructure.crawler_client.fast_http_client import FastHttpClient, validate_external_url
from infrastructure.database.config.config import settings

logger = logging.getLogger("source_discoverer")

NOISE_DOMAINS = {
    "youtube.com", "youtu.be", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "wikipedia.org", "pinterest.com", "reddit.com", "quora.com",
    "medium.com", "tiktok.com", "github.com", "stackoverflow.com",
    "duckduckgo.com", "google.com", "bing.com",
}

_SEARCH_CACHE: dict[tuple[str, str], tuple[float, list[dict]]] = {}
CACHE_TTL_SECONDS = 86400


def _extract_domain(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")


def _unwrap_ddg_url(href: str) -> str:
    if "duckduckgo.com/l/?" in href or href.startswith("/l/?"):
        parsed = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return urllib.parse.unquote(qs["uddg"][0])
    return href


def parse_duckduckgo_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict] = []
    seen_urls: set[str] = set()
    for a_tag in soup.select("a.result__a, a.result-link"):
        raw_href = str(a_tag.get("href", "")).strip()
        if not raw_href:
            continue
        url = _unwrap_ddg_url(raw_href)
        if not url.startswith("http"):
            continue
        ok, _ = validate_external_url(url)
        if not ok:
            continue
        domain = _extract_domain(url)
        if not domain or any(domain == nd or domain.endswith("." + nd) for nd in NOISE_DOMAINS):
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        results.append({"url": url, "domain": domain, "title": a_tag.get_text(" ", strip=True)})
    return results


DEFAULT_PORTALS = ["getclera.com", "wellfound.com", "naukri.com"]


def parse_portal_domains(raw_portals: str | list[str] | None) -> list[str]:
    if not raw_portals:
        return list(DEFAULT_PORTALS)
    items = raw_portals if isinstance(raw_portals, list) else raw_portals.split(",")
    cleaned: list[str] = []
    for item in items:
        s = item.strip().lower()
        if not s:
            continue
        if s.startswith("http://") or s.startswith("https://"):
            s = urllib.parse.urlparse(s).netloc.lower()
        s = s.removeprefix("www.").split("/")[0]
        if s and "." not in s:
            s = f"{s}.com"
        if s and s not in cleaned:
            cleaned.append(s)
    return cleaned or list(DEFAULT_PORTALS)


class SourceDiscoverer:
    @staticmethod
    def build_queries(role: str, city: str, preferred_portals: list[str] | None = None) -> list[str]:
        portals = preferred_portals or DEFAULT_PORTALS
        site_queries = [f'site:{p} "{role}" "{city}"' for p in portals[:4]]
        return [
            f'"{role}" "{city}" ("hr@" OR "careers@" OR "jobs@" OR "talent@")',
            f'"{role}" hiring "{city}" ("apply@" OR "founders@" OR "mailto:")',
            f'"{role}" "{city}" jobs apply email',
        ] + site_queries

    @staticmethod
    async def expand_queries_with_llm(role: str, city: str) -> list[str]:
        """Generate targeted ATS and career-page search queries via Gemini when configured."""
        from pydantic import BaseModel
        from infrastructure.ai import generate_structured, is_ai_configured

        if not is_ai_configured():
            return []

        class _QueryExpansion(BaseModel):
            queries: list[str] = []

        prompt = (
            f"Generate 2 concise web search queries to find public HR, recruiting, or careers email "
            f"addresses for '{role}' jobs in '{city}'. Focus on startup job boards, ATS boards, or "
            f"company career pages with mailto/contact emails. Return only search query strings."
        )
        res = await generate_structured(prompt, _QueryExpansion)
        if not res or not res.queries:
            return []
        return [q.strip() for q in res.queries if q.strip()][:2]

    @classmethod
    async def discover_hiring_urls(
        cls,
        role: str,
        city: str,
        fast_http: FastHttpClient,
        max_results: int = 20,
        preferred_portals: list[str] | None = None,
        use_ai: bool = True,
    ) -> list[dict]:
        portals = preferred_portals or DEFAULT_PORTALS
        cache_key = (role.strip().lower(), city.strip().lower(), ",".join(portals))
        cached = _SEARCH_CACHE.get(cache_key)
        if cached and (time.time() - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1][:max_results]

        queries = cls.build_queries(role, city, preferred_portals=portals)
        if use_ai:
            extra_queries = await cls.expand_queries_with_llm(role, city)
            queries = queries + [q for q in extra_queries if q not in queries]
        sem = asyncio.Semaphore(3)

        async def _run_query(q: str, idx: int) -> list[dict]:
            async with sem:
                if idx > 0:
                    await asyncio.sleep(0.25 * (idx % 3))
                if settings.SERPER_API_KEY:
                    return await cls._search_serper(q, fast_http)
                if settings.GOOGLE_CSE_KEY and settings.GOOGLE_CSE_CX:
                    return await cls._search_google_cse(q, fast_http)
                return await cls._search_duckduckgo(q, fast_http)

        async def _run_gemini_grounding() -> list[dict]:
            if not use_ai:
                return []
            from infrastructure.ai import is_ai_configured, search_with_grounding
            if not is_ai_configured():
                return []
            prompt = (
                f"Find 15 real tech companies and startup job pages currently hiring '{role}' in '{city}' "
                f"that list public HR, careers, jobs, or recruiting contact emails on their website."
            )
            grounded = await search_with_grounding(prompt)
            items: list[dict] = []
            for g in grounded:
                dom = g.get("domain") or ""
                if g.get("url"):
                    items.append({"url": g["url"], "domain": dom or urlparse(g["url"]).netloc.lower().removeprefix("www."), "source": "gemini_google_search"})
                if dom and "." in dom and not any(b in dom for b in ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.")):
                    items.append({"url": f"https://{dom}/careers", "domain": dom, "source": "gemini_company_probe"})
                    items.append({"url": f"https://{dom}/contact", "domain": dom, "source": "gemini_company_probe"})
            return items

        batches = await asyncio.gather(
            _run_gemini_grounding(),
            *(_run_query(q, i) for i, q in enumerate(queries)),
            return_exceptions=True,
        )

        discovered: list[dict] = []
        seen_urls: set[str] = set()
        for batch in batches:
            if not isinstance(batch, list):
                continue
            for item in batch:
                if item["url"] not in seen_urls:
                    seen_urls.add(item["url"])
                    discovered.append(item)
                if len(discovered) >= max_results:
                    break
            if len(discovered) >= max_results:
                break
        _SEARCH_CACHE[cache_key] = (time.time(), discovered)
        return discovered

    @staticmethod
    async def _search_duckduckgo(query: str, fast_http: FastHttpClient) -> list[dict]:
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
        st, _, html = await fast_http.fetch_page(url, timeout=6.0)
        return parse_duckduckgo_html(html) if (st == 200 and html) else []

    @staticmethod
    async def _search_serper(query: str, fast_http: FastHttpClient) -> list[dict]:
        try:
            client = await fast_http.get_client()
            res = await client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": settings.SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": query, "num": 10},
                timeout=6.0,
            )
            if res.status_code != 200:
                return []
            out = []
            for item in res.json().get("organic", []):
                u = item.get("link", "")
                ok, _ = validate_external_url(u)
                dom = _extract_domain(u)
                if ok and dom and not any(dom == nd or dom.endswith("." + nd) for nd in NOISE_DOMAINS):
                    out.append({"url": u, "domain": dom, "title": item.get("title", "")})
            return out
        except Exception:
            return []

    @staticmethod
    async def _search_google_cse(query: str, fast_http: FastHttpClient) -> list[dict]:
        try:
            client = await fast_http.get_client()
            res = await client.get(
                "https://www.googleapis.com/customsearch/v1",
                params={"key": settings.GOOGLE_CSE_KEY, "cx": settings.GOOGLE_CSE_CX, "q": query, "num": 10},
                timeout=6.0,
            )
            if res.status_code != 200:
                return []
            out = []
            for item in res.json().get("items", []):
                u = item.get("link", "")
                ok, _ = validate_external_url(u)
                dom = _extract_domain(u)
                if ok and dom and not any(dom == nd or dom.endswith("." + nd) for nd in NOISE_DOMAINS):
                    out.append({"url": u, "domain": dom, "title": item.get("title", "")})
            return out
        except Exception:
            return []
