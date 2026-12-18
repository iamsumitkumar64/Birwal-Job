import asyncio
import logging
import re
import urllib.parse
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from infrastructure.service.crawler_client.email_extractor import EmailExtractor

logger = logging.getLogger("crawler")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Slug mappings for Indian career portals (Internshala, etc.)
ROLE_SLUGS = {
    "full stack developer": "full-stack-developer",
    "full stack": "full-stack-developer",
    "node.js developer": "node-js-development",
    "node.js": "node-js-development",
    "node": "node-js-development",
    "mern developer": "mern-stack-development",
    "mern": "mern-stack-development",
}

CITY_SLUGS = {
    "noida": "noida",
    "gurugram": "gurgaon",
    "gurgaon": "gurgaon",
    "bengaluru": "bangalore",
    "bangalore": "bangalore",
    "delhi": "delhi",
    "ahmedabad": "ahmedabad",
    "chandigarh": "chandigarh",
}

class PlaywrightCrawler:
    def __init__(self, headless: bool = True):
        self.headless = headless
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None

    async def start(self):
        if not self._playwright:
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=self.headless,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
            self._context = await self._browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1280, "height": 800},
                java_script_enabled=True,
                extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            )

    async def close(self):
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._playwright = None
        self._browser = None
        self._context = None

    async def fetch_page(self, url: str, timeout_ms: int = 8000) -> tuple[int, str, str]:
        """
        Fetch rendered page content.
        Blocks images, media, and fonts to ensure fast and low-resource browsing.
        Returns: (http_status, page_title, page_html)
        """
        if not self._context:
            await self.start()

        page: Page = await self._context.new_page()

        async def route_interceptor(route):
            if route.request.resource_type in ["image", "media", "font"]:
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", route_interceptor)

        try:
            response = await page.goto(url, wait_until="commit", timeout=timeout_ms)
            status = response.status if response else 200
            await page.wait_for_timeout(800)
            title = await page.title()
            html = await page.content()
            return status, title, html
        except Exception as e:
            logger.debug(f"Error fetching {url}: {e}")
            return 500, "", ""
        finally:
            await page.close()

    async def search_internshala_jobs(self, role: str, city: str, page_num: int = 1) -> list[dict]:
        """
        Scrape active developer job listings directly from Indian Startup portal Internshala.
        Supports pagination for deep lead harvesting.
        """
        if not self._context:
            await self.start()

        r_slug = ROLE_SLUGS.get(role.strip().lower(), "full-stack-developer")
        c_slug = CITY_SLUGS.get(city.strip().lower(), city.strip().lower())
        if page_num <= 1:
            url = f"https://internshala.com/jobs/{r_slug}-jobs-in-{c_slug}/"
        else:
            url = f"https://internshala.com/jobs/{r_slug}-jobs-in-{c_slug}/page-{page_num}/"

        page: Page = await self._context.new_page()
        jobs = []

        try:
            await page.goto(url, wait_until="commit", timeout=12000)
            try:
                await page.wait_for_selector(".individual_internship", timeout=5000)
            except Exception:
                pass
            await page.wait_for_timeout(1000)

            cards = await page.query_selector_all(".individual_internship")
            for c in cards:
                title_el = await c.query_selector(".job-internship-name, .heading_4_5")
                comp_el = await c.query_selector(".company-name, .heading_6")
                link_el = await c.query_selector("a.job-title-href, a.view_detail_button")

                if title_el and comp_el:
                    title = (await title_el.inner_text()).strip()
                    comp = (await comp_el.inner_text()).strip()
                    link = (await link_el.get_attribute("href")) if link_el else ""
                    if link and not link.startswith("http"):
                        link = f"https://internshala.com{link}"

                    if comp and len(comp) > 1:
                        jobs.append({
                            "title": title,
                            "company": comp,
                            "city": city,
                            "url": link or url,
                            "source": "internshala_portal",
                        })
        except Exception as e:
            logger.warning(f"Error scraping Internshala for {role} in {city} (page={page_num}): {e}")
        finally:
            await page.close()

        return jobs

    async def search_linkedin_jobs(
        self, role: str, city: str, days_old: int = 7, start: int = 0
    ) -> list[dict]:
        """
        Scrape active job postings directly from LinkedIn public jobs engine.
        Filters by role, city, postings from the last 7 days (f_TPR=r604800), and pagination offset (start).
        """
        if not self._context:
            await self.start()

        encoded_role = urllib.parse.quote(role)
        encoded_city = urllib.parse.quote(f"{city}, India")
        url = f"https://www.linkedin.com/jobs/search?keywords={encoded_role}&location={encoded_city}&f_TPR=r604800&start={start}"

        page: Page = await self._context.new_page()
        jobs = []

        try:
            await page.goto(url, wait_until="commit", timeout=12000)
            try:
                await page.wait_for_selector("ul.jobs-search__results-list", timeout=5000)
            except Exception:
                pass
            await page.wait_for_timeout(1000)

            cards = await page.query_selector_all("ul.jobs-search__results-list li, .base-card")
            for card in cards:
                title_el = await card.query_selector("h3.base-search-card__title, .job-search-card__title")
                comp_el = await card.query_selector("h4.base-search-card__subtitle, .job-search-card__subtitle")
                link_el = await card.query_selector("a.base-card__full-link, a")

                if title_el and comp_el:
                    title = (await title_el.inner_text()).strip()
                    comp = (await comp_el.inner_text()).strip()
                    link = (await link_el.get_attribute("href")) if link_el else ""

                    if comp and len(comp) > 1:
                        jobs.append({
                            "title": title,
                            "company": comp,
                            "city": city,
                            "url": link,
                            "source": "linkedin",
                        })
        except Exception as e:
            logger.warning(f"Error searching LinkedIn jobs for {role} in {city} (start={start}): {e}")
        finally:
            await page.close()

        return jobs

    async def search_indeed_jobs(
        self, role: str, city: str, days_old: int = 7, start: int = 0
    ) -> list[dict]:
        """
        Scrape active job postings from Indeed India.
        fromage=7 limits results to listings posted within the last 7 days.
        """
        if not self._context:
            await self.start()

        encoded_role = urllib.parse.quote(role)
        encoded_city = urllib.parse.quote(city)
        url = f"https://in.indeed.com/jobs?q={encoded_role}&l={encoded_city}&fromage={days_old}&start={start}"

        page: Page = await self._context.new_page()
        jobs = []

        try:
            await page.goto(url, wait_until="commit", timeout=10000)
            await page.wait_for_timeout(1000)

            beacons = await page.query_selector_all(".job_seen_beacon")
            for b in beacons:
                text = await b.inner_text()
                lines = [line.strip() for line in text.split("\n") if line.strip()]

                # Find individual job link or jk attribute
                link_el = await b.query_selector("a.jcs-JobTitle, a[data-jk], h2.jobTitle a")
                job_href = ""
                if link_el:
                    jk = await link_el.get_attribute("data-jk")
                    if jk:
                        job_href = f"https://in.indeed.com/viewjob?jk={jk}"
                    else:
                        raw_href = await link_el.get_attribute("href")
                        if raw_href:
                            job_href = raw_href if raw_href.startswith("http") else f"https://in.indeed.com{raw_href}"

                if len(lines) >= 3:
                    title = lines[0]
                    comp = lines[1] if lines[1] != "Easily apply" else (lines[2] if len(lines) > 2 else "")
                    if comp and len(comp) > 1:
                        jobs.append({
                            "title": title,
                            "company": comp,
                            "city": city,
                            "url": job_href or f"{url}&job={comp.lower().replace(' ', '_')}",
                            "source": "indeed",
                        })
        except Exception as e:
            logger.warning(f"Error searching Indeed jobs for {role} in {city} (start={start}): {e}")
        finally:
            await page.close()

        return jobs
