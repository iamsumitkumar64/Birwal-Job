import asyncio
import ipaddress
import logging
import socket
import urllib.parse
import certifi
import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger("fast_http_crawler")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

ROLE_SLUGS = {
    "full stack developer": "full-stack-developer",
    "full stack": "full-stack-developer",
    "full stack engineer": "full-stack-developer",
    "node.js developer": "node-js-development",
    "node.js": "node-js-development",
    "node": "node-js-development",
    "mern developer": "mern-stack-development",
    "mern": "mern-stack-development",
    "backend developer": "backend-development",
    "backend": "backend-development",
    "react node developer": "full-stack-developer",
    "software engineer": "software-development",
    "web developer": "web-development",
}

CITY_SLUGS = {
    "noida": "noida", "gurugram": "gurgaon", "gurgaon": "gurgaon",
    "bengaluru": "bangalore", "bangalore": "bangalore", "delhi": "delhi",
    "pune": "pune", "hyderabad": "hyderabad", "remote": "work-from-home",
    "work from home": "work-from-home", "mumbai": "mumbai",
    "ahmedabad": "ahmedabad", "chandigarh": "chandigarh", "jaipur": "jaipur", "indore": "indore",
}


def validate_external_url(url: str) -> tuple[bool, str | None]:
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except Exception:
        return False, "Malformed URL"
    if parsed.scheme not in {"http", "https"}:
        return False, f"Disallowed URL scheme '{parsed.scheme}'"
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in {"localhost", "localhost.localdomain"}:
        return False, "Disallowed local hostname"
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
            return False, f"Disallowed non-public IP '{hostname}'"
        return True, None
    except ValueError:
        pass
    try:
        for info in socket.getaddrinfo(hostname, None):
            ip_obj = ipaddress.ip_address(info[4][0])
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
                return False, f"Hostname '{hostname}' resolves to non-public IP"
    except OSError:
        return False, f"Could not resolve hostname '{hostname}'"
    return True, None


class FastHttpClient:
    def __init__(self):
        self._client: httpx.AsyncClient | None = None

    async def get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                follow_redirects=True,
                timeout=httpx.Timeout(connect=3.0, read=4.0, write=3.0, pool=5.0),
                verify=certifi.where(),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def is_domain_alive(self, domain: str) -> bool:
        client = await self.get_client()
        for scheme in ("https", "http"):
            for prefix in ("", "www."):
                target = f"{scheme}://{prefix}{domain}"
                ok, _ = validate_external_url(target)
                if not ok:
                    continue
                try:
                    res = await client.head(target, timeout=2.5)
                    if res.status_code < 500:
                        return True
                except Exception:
                    pass
        return False

    async def fetch_page_final(self, url: str, timeout: float = 4.0) -> tuple[int, str, str, str]:
        """Fetch a page and return (status, title, html, final_resolved_url)."""
        ok, reason = validate_external_url(url)
        if not ok:
            logger.warning(f"Blocked unsafe URL '{url}': {reason}")
            return 403, "", "", url
        client = await self.get_client()
        try:
            res = await client.get(url, timeout=timeout)
            final_url = str(res.url)
            ok_final, _ = validate_external_url(final_url)
            if not ok_final:
                return 403, "", "", final_url
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, "html.parser")
                title = soup.title.string.strip() if soup.title and soup.title.string else ""
                return 200, title, res.text, final_url
            return res.status_code, "", "", final_url
        except Exception:
            return 500, "", "", url

    async def resolve_redirect_url(self, url: str, timeout: float = 4.0) -> str:
        """Resolve a redirect URL (e.g., vertexaisearch) to its real destination URL."""
        ok, _ = validate_external_url(url)
        if not ok:
            return url
        client = await self.get_client()
        try:
            res = await client.head(url, timeout=timeout)
            final_url = str(res.url)
            if final_url and "vertexaisearch.cloud.google.com" not in final_url:
                ok_final, _ = validate_external_url(final_url)
                return final_url if ok_final else url
            res_get = await client.get(url, timeout=timeout)
            final_get = str(res_get.url)
            ok_final, _ = validate_external_url(final_get)
            return final_get if ok_final else url
        except Exception:
            return url

    async def fetch_page(self, url: str, timeout: float = 4.0) -> tuple[int, str, str]:
        status_code, title, html, _ = await self.fetch_page_final(url, timeout=timeout)
        return status_code, title, html

    async def search_linkedin_jobs(self, role: str, city: str, start: int = 0, days_old: int = 7) -> list[dict]:
        client = await self.get_client()
        seconds = max(1, days_old) * 86400
        url = (
            f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={urllib.parse.quote(role)}&location={urllib.parse.quote(city + ', India')}&f_TPR=r{seconds}&start={start}"
        )
        jobs = []
        try:
            res = await client.get(url, timeout=6.0)
            if res.status_code == 200 and res.text:
                soup = BeautifulSoup(res.text, "html.parser")
                for card in soup.find_all("li"):
                    t = card.find(class_=lambda c: c and "base-search-card__title" in c)
                    c = card.find(class_=lambda c: c and "base-search-card__subtitle" in c)
                    l = card.find("a", class_=lambda c: c and "base-card__full-link" in c)
                    if t and c:
                        comp = c.get_text(strip=True)
                        comp_link = c.find("a")
                        jobs.append({
                            "title": t.get_text(strip=True),
                            "company": comp,
                            "city": city,
                            "url": l.get("href", "") if l else "",
                            "company_url": comp_link.get("href", "") if comp_link else "",
                            "source": "linkedin_public",
                        })
        except Exception as e:
            logger.warning(f"LinkedIn search error: {e}")
        return jobs

    async def search_internshala_jobs(self, role: str, city: str, page: int = 1) -> list[dict]:
        client = await self.get_client()
        r_slug = ROLE_SLUGS.get(role.strip().lower(), "full-stack-developer")
        c_slug = CITY_SLUGS.get(city.strip().lower(), city.strip().lower())
        url = f"https://internshala.com/jobs/{r_slug}-jobs-in-{c_slug}/" + (f"page-{page}/" if page > 1 else "")
        jobs = []
        try:
            res = await client.get(url, timeout=7.0)
            if res.status_code == 200 and res.text:
                soup = BeautifulSoup(res.text, "html.parser")
                for c in soup.find_all("div", class_=lambda x: x and "individual_internship" in x):
                    t = c.find(class_=lambda x: x and ("job-internship-name" in x or "heading_4_5" in x))
                    comp_tag = c.find(class_=lambda x: x and ("company-name" in x or "heading_6" in x))
                    l = c.find("a", class_=lambda x: x and ("job-title-href" in x or "view_detail_button" in x))
                    if t and comp_tag:
                        href = l.get("href", "") if l else ""
                        if href and not href.startswith("http"):
                            href = f"https://internshala.com{href}"
                        jobs.append({
                            "title": t.get_text(strip=True),
                            "company": comp_tag.get_text(strip=True),
                            "city": city,
                            "url": href or url,
                            "company_url": "",
                            "source": "internshala_portal",
                        })
        except Exception as e:
            logger.warning(f"Internshala search error: {e}")
        return jobs

    async def search_startup_jobs_feed(self, role: str) -> list[dict]:
        client = await self.get_client()
        tag = "nodejs" if "node" in role.lower() else ("fullstack" if ("mern" in role.lower() or "full" in role.lower()) else "dev")
        keywords = ("full stack", "fullstack", "node", "mern", "developer", "backend", "software", "engineer")

        async def _jobicy() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get(f"https://jobicy.com/api/v2/remote-jobs?count=50&tag={tag}", timeout=6.0)
                if res.status_code == 200:
                    for item in res.json().get("jobs", []):
                        if item.get("companyName"):
                            out.append({
                                "title": item.get("jobTitle", ""),
                                "company": item.get("companyName", ""),
                                "city": "Remote",
                                "url": item.get("url", ""),
                                "company_url": item.get("companyUrl", ""),
                                "description": item.get("jobDescription", ""),
                                "source": "jobicy_api",
                            })
            except Exception:
                pass
            return out

        async def _himalayas() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get("https://himalayas.app/jobs/api?limit=50", timeout=6.0)
                if res.status_code == 200:
                    for item in res.json().get("jobs", []):
                        title = item.get("title", "")
                        if item.get("company_name") and any(k in title.lower() for k in keywords):
                            out.append({
                                "title": title,
                                "company": item.get("company_name", ""),
                                "city": "Remote",
                                "url": item.get("application_url", ""),
                                "company_url": item.get("company_website", ""),
                                "description": item.get("description", ""),
                                "source": "himalayas_api",
                            })
            except Exception:
                pass
            return out

        async def _remotive() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get("https://remotive.com/api/remote-jobs?category=software-dev&limit=50", timeout=6.0)
                if res.status_code == 200:
                    for item in res.json().get("jobs", []):
                        title = item.get("title", "")
                        if item.get("company_name") and any(k in title.lower() for k in keywords):
                            out.append({
                                "title": title,
                                "company": item.get("company_name", ""),
                                "city": "Remote",
                                "url": item.get("url", ""),
                                "company_url": "",
                                "description": item.get("description", ""),
                                "source": "remotive_api",
                            })
            except Exception:
                pass
            return out

        async def _arbeitnow() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get("https://www.arbeitnow.com/api/job-board-api", timeout=6.0)
                if res.status_code == 200:
                    for item in res.json().get("data", [])[:60]:
                        title = item.get("title", "")
                        if item.get("company_name") and any(k in title.lower() for k in keywords):
                            out.append({
                                "title": title,
                                "company": item.get("company_name", ""),
                                "city": item.get("location", "Remote") or "Remote",
                                "url": item.get("url", ""),
                                "company_url": "",
                                "description": item.get("description", ""),
                                "source": "arbeitnow_api",
                            })
            except Exception:
                pass
            return out

        async def _remoteok() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get("https://remoteok.com/api", timeout=6.0)
                if res.status_code == 200:
                    data = res.json()
                    for item in (data[1:80] if isinstance(data, list) else []):
                        if not isinstance(item, dict):
                            continue
                        title = item.get("position", "")
                        if item.get("company") and any(k in title.lower() for k in keywords):
                            out.append({
                                "title": title,
                                "company": item.get("company", ""),
                                "city": item.get("location", "Remote") or "Remote",
                                "url": item.get("url", ""),
                                "company_url": item.get("apply_url", "") or "",
                                "description": item.get("description", ""),
                                "source": "remoteok_api",
                            })
            except Exception:
                pass
            return out

        async def _weworkremotely() -> list[dict]:
            out: list[dict] = []
            try:
                res = await client.get("https://weworkremotely.com/remote-jobs.rss", timeout=6.0)
                if res.status_code == 200 and res.text:
                    soup = BeautifulSoup(res.text, "xml")
                    for item in soup.find_all("item")[:80]:
                        title_el = item.find("title")
                        link_el = item.find("link")
                        desc_el = item.find("description")
                        title = title_el.get_text(strip=True) if title_el else ""
                        if title and any(k in title.lower() for k in keywords):
                            comp = title.split(":", 1)[0].strip() if ":" in title else "Remote Company"
                            out.append({
                                "title": title,
                                "company": comp,
                                "city": "Remote",
                                "url": link_el.get_text(strip=True) if link_el else "",
                                "company_url": "",
                                "description": desc_el.get_text(" ", strip=True) if desc_el else "",
                                "source": "weworkremotely_rss",
                            })
            except Exception:
                pass
            return out

        batches = await asyncio.gather(
            _jobicy(), _himalayas(), _remotive(), _arbeitnow(), _remoteok(), _weworkremotely()
        )
        return [job for batch in batches for job in batch]
