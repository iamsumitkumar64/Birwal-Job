import asyncio
import logging
import time
import urllib.parse
from bs4 import BeautifulSoup

from infrastructure.service.crawler_client.fast_http_client import FastHttpClient, validate_external_url
from infrastructure.database.config.config import settings

logger = logging.getLogger("source_discoverer")

NOISE_DOMAINS = {
    "youtube.com", "youtu.be", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "wikipedia.org", "pinterest.com", "reddit.com", "quora.com",
    "medium.com", "tiktok.com", "github.com", "stackoverflow.com",
    "duckduckgo.com", "google.com", "bing.com",
    "merriam-webster.com", "dictionary.cambridge.org", "thefreedictionary.com",
    "shabdkosh.com", "linkedin.com", "indeed.com", "glassdoor.com", "glassdoor.co.in",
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
        site_queries = [f'site:{p} "{role}" "{city}"' for p in portals[:3]]
        ats_queries = [
            f'site:boards.greenhouse.io "{role}" "{city}"',
            f'site:jobs.lever.co "{role}" "{city}"',
            f'site:jobs.ashbyhq.com "{role}" "{city}"',
        ]
        return [
            f'"{role}" "{city}" ("hr@" OR "careers@" OR "jobs@" OR "talent@")',
            f'"{role}" hiring "{city}" ("apply@" OR "founders@" OR "recruiting@")',
            f'inurl:careers "{role}" "{city}" "@"',
        ] + ats_queries + site_queries

    @staticmethod
    async def expand_queries_with_llm(role: str, city: str) -> list[str]:
        """Generate targeted ATS and career-page search queries via Gemini when configured."""
        from pydantic import BaseModel
        from infrastructure.service.ai import generate_structured, is_ai_configured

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
        if use_ai and (settings.SERPER_API_KEY or (settings.GOOGLE_CSE_KEY and settings.GOOGLE_CSE_CX)):
            extra_queries = await cls.expand_queries_with_llm(role, city)
            queries = queries + [q for q in extra_queries if q not in queries]
        sem = asyncio.Semaphore(3)

        async def _run_query(q: str, idx: int) -> list[dict]:
            async with sem:
                if idx > 0:
                    await asyncio.sleep(0.2 * (idx % 3))
                if settings.SEARXNG_URL:
                    sx_res = await cls._search_searxng(q, fast_http)
                    if sx_res:
                        return sx_res
                if settings.SERPER_API_KEY:
                    return await cls._search_serper(q, fast_http)
                if settings.GOOGLE_CSE_KEY and settings.GOOGLE_CSE_CX:
                    return await cls._search_google_cse(q, fast_http)
                return await cls._search_duckduckgo(q, fast_http)

        batches = await asyncio.gather(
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

    @classmethod
    async def discover_city_with_gemini(
        cls,
        roles: list[str],
        city: str,
        fast_http: FastHttpClient,
        max_results: int = 35,
    ) -> list[dict]:
        """Run a single Gemini Google Search Grounding call per city covering all roles,
        then resolve vertexaisearch redirects to their real destination domains."""
        from infrastructure.service.ai import is_ai_configured, search_with_grounding

        if not is_ai_configured():
            return []

        roles_str = ", ".join(roles[:5])
        prompt = (
            f"Find 20 real tech companies, startups, and ATS job boards currently hiring {roles_str} "
            f"in {city} that publish public HR, careers, jobs, or recruiting email addresses "
            f"(like hr@, careers@, jobs@, talent@) on their career or contact pages."
        )
        grounded = await search_with_grounding(prompt)
        if not grounded:
            return []

        resolve_sem = asyncio.Semaphore(8)

        async def _resolve_item(g: dict) -> dict | None:
            raw_url = g.get("url") or ""
            if not raw_url:
                return None
            async with resolve_sem:
                final_url = await fast_http.resolve_redirect_url(raw_url, timeout=4.0)
            dom = urllib.parse.urlparse(final_url).netloc.lower().removeprefix("www.") or g.get("domain") or ""
            if not dom or "vertexaisearch.cloud.google.com" in dom:
                dom = g.get("domain") or ""
            if not dom:
                return None
            return {"url": final_url, "domain": dom, "source": "gemini_google_search"}

        resolved = await asyncio.gather(*(_resolve_item(g) for g in grounded[:25]), return_exceptions=True)

        items: list[dict] = []
        seen_urls: set[str] = set()
        probed_domains: set[str] = set()
        for r in resolved:
            if not isinstance(r, dict):
                continue
            url = r["url"]
            dom = r["domain"]
            if url not in seen_urls:
                seen_urls.add(url)
                items.append(r)
            if (
                dom
                and "." in dom
                and dom not in probed_domains
                and not any(b in dom for b in ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.", "vertexaisearch."))
            ):
                probed_domains.add(dom)
                for path in ("/careers", "/jobs", "/contact"):
                    probe_u = f"https://{dom}{path}"
                    if probe_u not in seen_urls:
                        seen_urls.add(probe_u)
                        items.append({"url": probe_u, "domain": dom, "source": "gemini_company_probe"})
            if len(items) >= max_results:
                break
        return items[:max_results]

    @staticmethod
    async def _search_searxng(query: str, fast_http: FastHttpClient) -> list[dict]:
        base = (settings.SEARXNG_URL or "").strip().rstrip("/")
        if not base:
            return []
        try:
            client = await fast_http.get_client()
            res = await client.get(
                f"{base}/search",
                params={"q": query, "format": "json", "language": "en"},
                timeout=8.0,
            )
            if res.status_code != 200:
                return []
            out = []
            for item in res.json().get("results", []):
                u = item.get("url", "")
                ok, _ = validate_external_url(u)
                dom = _extract_domain(u)
                if ok and dom and not any(dom == nd or dom.endswith("." + nd) for nd in NOISE_DOMAINS):
                    out.append({"url": u, "domain": dom, "source": "searxng"})
            return out
        except Exception:
            return []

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
