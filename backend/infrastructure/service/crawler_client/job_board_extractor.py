import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

from infrastructure.service.crawler_client.email_extractor import EmailExtractor
from infrastructure.service.crawler_client.fast_http_client import validate_external_url

JOB_LINK_PATH_TOKENS = ("/job", "/jobs/", "/career", "/careers", "/opening", "/position", "/vacancy", "/hiring")
EMAIL_IN_TEXT_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", re.IGNORECASE)


def _is_not_expired(valid_through: str | None) -> bool:
    if not valid_through:
        return True
    try:
        dt = datetime.fromisoformat(valid_through.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt >= datetime.now(timezone.utc)
    except Exception:
        return True


def _iter_job_postings(obj) -> list[dict]:
    found: list[dict] = []
    if isinstance(obj, list):
        for item in obj:
            found.extend(_iter_job_postings(item))
    elif isinstance(obj, dict):
        t = obj.get("@type")
        types = t if isinstance(t, list) else [t]
        if any(str(x).lower() == "jobposting" for x in types if x):
            found.append(obj)
        if "@graph" in obj and isinstance(obj["@graph"], list):
            found.extend(_iter_job_postings(obj["@graph"]))
    return found


class JobBoardExtractor:
    @staticmethod
    def extract_structured_postings(html: str, page_url: str) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        postings: list[dict] = []
        for script in soup.find_all("script", type=lambda t: t and "ld+json" in t.lower()):
            raw = (script.string or script.get_text() or "").strip()
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except Exception:
                continue
            for jp in _iter_job_postings(data):
                if not _is_not_expired(jp.get("validThrough")):
                    continue
                org = jp.get("hiringOrganization") or {}
                if isinstance(org, list) and org:
                    org = org[0]
                comp_name = (org.get("name") if isinstance(org, dict) else str(org)).strip()
                comp_url = (org.get("sameAs") or org.get("url") or "") if isinstance(org, dict) else ""
                title = str(jp.get("title") or "").strip()
                raw_text = " ".join([
                    str(org.get("email", "")) if isinstance(org, dict) else "",
                    str(jp.get("applicationContact", "")),
                    str(jp.get("description", "")),
                ])
                emails = EmailExtractor.extract_emails(raw_text) or [m.lower() for m in EMAIL_IN_TEXT_RE.findall(raw_text)]
                postings.append({
                    "title": title or "Full Stack Developer",
                    "company": comp_name,
                    "company_url": comp_url,
                    "source_url": jp.get("url") or page_url,
                    "emails": emails,
                    "from_schema": True,
                })
        return postings

    @staticmethod
    def extract_job_detail_links(html: str, base_url: str, limit: int = 8) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        base_dom = urlparse(base_url).netloc.lower().removeprefix("www.")
        links: list[str] = []
        seen: set[str] = set()
        for a_tag in soup.find_all("a", href=True):
            href = str(a_tag["href"]).strip()
            if not href or href.startswith(("#", "mailto:", "javascript:")):
                continue
            abs_url = urljoin(base_url, href)
            parsed = urlparse(abs_url)
            if parsed.netloc.lower().removeprefix("www.") != base_dom:
                continue
            if not any(tok in parsed.path.lower() for tok in JOB_LINK_PATH_TOKENS):
                continue
            ok, _ = validate_external_url(abs_url)
            if ok and abs_url not in seen:
                seen.add(abs_url)
                links.append(abs_url)
            if len(links) >= limit:
                break
        return links

    @staticmethod
    def extract_hr_emails_from_posting_page(
        html: str,
        board_domain: str,
        from_schema_emails: list[str] | None = None,
    ) -> list[tuple[str, int]]:
        candidates = set(from_schema_emails or [])
        candidates.update(EmailExtractor.extract_emails(html))
        clean_board_dom = board_domain.lower().removeprefix("www.")
        filtered: list[str] = []
        for em in candidates:
            em_dom = em.rsplit("@", 1)[-1].lower()
            if em_dom == clean_board_dom and em not in (from_schema_emails or []):
                if em.split("@", 1)[0].lower() not in {"hr", "careers", "talent", "recruiting", "recruitment", "jobs", "hiring"}:
                    continue
            filtered.append(em)
        return EmailExtractor.filter_and_rank_hr_emails(filtered, page_is_hiring=True)

    @staticmethod
    async def resolve_ats_company_domain(page_url: str, fast_http) -> str:
        """If page_url is a public ATS board (Greenhouse/Lever/Ashby), query its public API
        or HTML metadata to discover the company's real website domain."""
        parsed = urlparse(page_url)
        host = parsed.netloc.lower().removeprefix("www.")
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return ""
        slug = parts[0]
        try:
            client = await fast_http.get_client()
            if "greenhouse.io" in host:
                res = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}", timeout=4.0)
                if res.status_code == 200:
                    comp_url = res.json().get("company_url") or ""
                    if comp_url:
                        return urlparse(comp_url).netloc.lower().removeprefix("www.")
            elif "lever.co" in host:
                res = await client.get(f"https://api.lever.co/v0/postings/{slug}?limit=1", timeout=4.0)
                if res.status_code == 200 and isinstance(res.json(), list) and res.json():
                    comp_url = res.json()[0].get("hostedUrl") or ""
                    # Lever doesn't always return company domain in postings, fallback to slug guess? No, never guess!
                    return ""
            elif "ashbyhq.com" in host:
                res = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=4.0)
                if res.status_code == 200:
                    comp_url = res.json().get("organization", {}).get("websiteUrl") or ""
                    if comp_url:
                        return urlparse(comp_url).netloc.lower().removeprefix("www.")
        except Exception:
            pass
        return ""
