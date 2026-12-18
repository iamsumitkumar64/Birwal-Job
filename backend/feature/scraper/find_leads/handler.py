import asyncio
import logging
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from feature.scraper.export_excel.handler import ExportExcelHandler
from feature.scraper.find_leads.dto import FindLeadsRequest, FindLeadsResponse
from infrastructure.service.crawler_client.email_extractor import EmailExtractor
from infrastructure.service.crawler_client.fast_http_client import FastHttpClient
from infrastructure.service.crawler_client.job_board_extractor import JobBoardExtractor
from infrastructure.service.crawler_client.playwright_crawler import PlaywrightCrawler
from infrastructure.service.crawler_client.source_discoverer import SourceDiscoverer, parse_portal_domains
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import User
from infrastructure.repository.company_repo import CompanyRepository
from infrastructure.repository.lead_repo import LeadRepository
from infrastructure.repository.source_repo import SourceRepository
from infrastructure.repository.suppression_repo import SuppressionRepository
from infrastructure.repository.visited_url_repo import VisitedUrlRepository

logger = logging.getLogger("scraper")

ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "keka.com", "darwinbox.in")


def clean_company_name(raw_name: str) -> str:
    name = re.split(r"[:\-|–—(]", raw_name)[0].strip()
    name = re.sub(
        r"(?i)\b(pvt|ltd|limited|inc|technologies|solutions|services|group|llp|india|private|corp|corporation)\b",
        "",
        name,
    ).strip()
    return name or raw_name.strip()


class CrawlerState:
    is_running: bool = False
    is_cancelled: bool = False
    started_at: datetime | None = None
    started_by_user_id: uuid.UUID | None = None
    current_action: str | None = None
    active_task: asyncio.Task | None = None
    lock: asyncio.Lock | None = None

    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        if cls.lock is None:
            cls.lock = asyncio.Lock()
        return cls.lock

    @classmethod
    def request_cancellation(cls) -> bool:
        if not cls.is_running:
            return False
        cls.is_cancelled = True
        cls.current_action = "Cancelling..."
        if cls.active_task and not cls.active_task.done():
            cls.active_task.cancel()
        return True

    @classmethod
    def reset(cls):
        cls.is_running = False
        cls.is_cancelled = False
        cls.started_at = None
        cls.started_by_user_id = None
        cls.current_action = None
        cls.active_task = None


class FindLeadsHandler:
    @staticmethod
    async def run_background_job(job_id: uuid.UUID, request: FindLeadsRequest, user_id: uuid.UUID | None = None):
        from infrastructure.database.config.config import AsyncSessionLocal
        from infrastructure.repository.crawler_repo import CrawlerRepository

        CrawlerState.active_task = asyncio.current_task()
        async with AsyncSessionLocal() as session:
            try:
                res = await FindLeadsHandler.execute(session, request, user_id=user_id)
                if CrawlerState.is_cancelled:
                    await CrawlerRepository.mark_stopped(session, job_id, "Cancelled by user")
                else:
                    await CrawlerRepository.mark_completed(session, job_id, res.scraped_new_leads)
            except (asyncio.CancelledError, GeneratorExit):
                await session.rollback()
                async with AsyncSessionLocal() as cleanup:
                    await CrawlerRepository.mark_stopped(cleanup, job_id, "Cancelled by user")
            except Exception as e:
                logger.error(f"Crawler job {job_id} failed: {e}", exc_info=True)
                await session.rollback()
                async with AsyncSessionLocal() as cleanup:
                    await CrawlerRepository.mark_failed(cleanup, job_id, str(e))
            finally:
                CrawlerState.reset()

    @staticmethod
    async def _save_verified_candidate(
        session: AsyncSession,
        email: str,
        score: int,
        company_name: str,
        city: str,
        role_title: str,
        source_url: str,
        context_label: str,
        user_id: uuid.UUID | None,
    ) -> bool:
        suppressed, _ = await SuppressionRepository.is_suppressed(session, email)
        if suppressed:
            return False

        ok, _, v_status = await EmailExtractor.validate_email_deliverability(email, check_smtp=True)
        if not ok:
            return False

        domain = email.rsplit("@", 1)[1].lower()
        comp_display = clean_company_name(company_name) if company_name else domain.split(".")[0].capitalize()
        company = await CompanyRepository.get_or_create(
            session=session,
            domain=domain,
            name=comp_display,
            career_page_url=source_url,
            city=city,
        )
        saved = await LeadRepository.save_lead(
            session=session,
            company_id=company.id,
            email=email,
            full_name=f"{comp_display} Talent Acquisition",
            role_title=(role_title or "Full Stack Developer")[:255],
            source_type="job_board",
            source_url=source_url,
            is_verified=True,
            user_id=user_id,
        )
        if saved:
            saved.verification_status = v_status
            saved.confidence_score = score
            saved.extraction_context = context_label
            await session.commit()
            await publish_event(
                session,
                user_id,
                "discovery:lead_added",
                {
                    "id": str(saved.id),
                    "company_name": comp_display,
                    "company_domain": domain,
                    "city": city,
                    "email": email,
                    "verification_status": v_status,
                    "confidence_score": score,
                    "role_title": saved.role_title,
                    "source_url": source_url,
                    "mail_status": "PENDING",
                    "mail_sent_at": None,
                },
            )
            return True
        return False

    @staticmethod
    def _looks_like_spa_or_empty(html: str) -> bool:
        if not html or len(html) < 200:
            return True
        if EmailExtractor.extract_emails(html):
            return False
        lower = html.lower()
        if any(marker in lower for marker in ("__next_data__", 'id="root"', 'id="app"', "data-reactroot")):
            return True
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        visible = " ".join(soup.get_text(" ", strip=True).split())
        return len(visible) < 400

    @staticmethod
    def _extract_company_url_from_description(description: str) -> str:
        if not description or "href=" not in description.lower():
            return ""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(description, "html.parser")
        skip_hosts = (
            "linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com",
            "youtube.com", "github.com", "remotive.com", "himalayas.app", "arbeitnow.com",
            "jobicy.com", "remoteok.com", "weworkremotely.com", *ATS_HOSTS,
        )
        for a_tag in soup.find_all("a", href=True):
            href = str(a_tag["href"]).strip()
            if not href.startswith(("http://", "https://")):
                continue
            dom = urlparse(href).netloc.lower().removeprefix("www.")
            if dom and not any(s in dom for s in skip_hosts):
                return f"https://{dom}"
        return ""

    @staticmethod
    async def _process_discovered_source(
        session: AsyncSession,
        source_url: str,
        board_domain: str,
        role: str,
        city: str,
        fast_http: FastHttpClient,
        crawler: PlaywrightCrawler | None,
        user_id: uuid.UUID | None,
        prefetched: tuple[int, str, str] | tuple[int, str, str, str] | None = None,
        use_ai: bool = True,
    ) -> int:
        if prefetched is not None:
            if len(prefetched) == 4:
                st, _, html, final_url = prefetched
                if final_url and "vertexaisearch.cloud.google.com" not in final_url:
                    source_url = final_url
                    resolved_dom = urlparse(final_url).netloc.lower().removeprefix("www.")
                    if resolved_dom:
                        board_domain = resolved_dom
            else:
                st, _, html = prefetched
        else:
            if "vertexaisearch.cloud.google.com" in source_url:
                st, _, html, final_url = await fast_http.fetch_page_final(source_url, timeout=5.0)
                if final_url and "vertexaisearch.cloud.google.com" not in final_url:
                    source_url = final_url
                    resolved_dom = urlparse(final_url).netloc.lower().removeprefix("www.")
                    if resolved_dom:
                        board_domain = resolved_dom
            else:
                st, _, html = await fast_http.fetch_page(source_url, timeout=5.0)
        if st in (403, 429):
            await SourceRepository.record_outcome(session, board_domain, sample_url=source_url, blocked=True)
            return 0
        if (st == 500 or FindLeadsHandler._looks_like_spa_or_empty(html)) and crawler:
            st, _, html = await crawler.fetch_page(source_url, timeout_ms=7000)
        if st != 200 or not html:
            await SourceRepository.record_outcome(session, board_domain, sample_url=source_url, valid_emails=0)
            return 0

        added = 0
        postings = JobBoardExtractor.extract_structured_postings(html, source_url)
        for jp in postings:
            ranked = JobBoardExtractor.extract_hr_emails_from_posting_page(
                "", board_domain, from_schema_emails=jp.get("emails", [])
            )
            for em, score in ranked[:1]:
                if await FindLeadsHandler._save_verified_candidate(
                    session, em, score, jp.get("company", ""), city,
                    jp.get("title", role), jp.get("source_url", source_url), "jsonld_jobposting", user_id
                ):
                    added += 1

            comp_url = jp.get("company_url", "")
            if not ranked and comp_url and not any(h in comp_url.lower() for h in ATS_HOSTS):
                comp_dom = urlparse(comp_url).netloc.lower().removeprefix("www.")
                if comp_dom and comp_dom != board_domain:
                    res_list = await asyncio.gather(
                        fast_http.fetch_page(f"https://{comp_dom}/careers", timeout=3.5),
                        fast_http.fetch_page(f"https://{comp_dom}/jobs", timeout=3.5),
                        return_exceptions=True,
                    )
                    for r in res_list:
                        if isinstance(r, tuple) and r[0] == 200 and r[2]:
                            c_ranked = EmailExtractor.filter_and_rank_hr_emails(
                                [e for e in EmailExtractor.extract_emails(r[2]) if comp_dom in e],
                                page_is_hiring=True,
                            )
                            if c_ranked:
                                em, sc = c_ranked[0]
                                if await FindLeadsHandler._save_verified_candidate(
                                    session, em, sc, jp.get("company", ""), city,
                                    jp.get("title", role), f"https://{comp_dom}/careers", "explicit_company_careers", user_id
                                ):
                                    added += 1
                                break

        direct_matches = JobBoardExtractor.extract_hr_emails_from_posting_page(html, board_domain)[:3]
        if not direct_matches and use_ai and ("@" in html or "[at]" in html.lower() or "(at)" in html.lower()):
            direct_matches = await EmailExtractor.extract_hr_emails_with_llm(html)
        for em, score in direct_matches:
            if await FindLeadsHandler._save_verified_candidate(
                session, em, score, "", city, role, source_url, "hiring_page_direct", user_id
            ):
                added += 1

        detail_links = JobBoardExtractor.extract_job_detail_links(html, source_url, limit=25)
        unvisited_details = await VisitedUrlRepository.filter_unvisited(session, detail_links)
        if unvisited_details:
            detail_results = await asyncio.gather(
                *(fast_http.fetch_page(u, timeout=4.0) for u in unvisited_details),
                return_exceptions=True,
            )
            for d_url, d_res in zip(unvisited_details, detail_results):
                await VisitedUrlRepository.mark_visited(session, d_url, board_domain, page_type="job_detail", http_status=200)
                if not isinstance(d_res, tuple) or d_res[0] != 200 or not d_res[2]:
                    continue
                d_html = d_res[2]
                d_postings = JobBoardExtractor.extract_structured_postings(d_html, d_url)
                schema_emails = [e for p in d_postings for e in p.get("emails", [])]
                comp_name = d_postings[0].get("company", "") if d_postings else ""
                job_title = d_postings[0].get("title", role) if d_postings else role

                for em, score in JobBoardExtractor.extract_hr_emails_from_posting_page(
                    d_html, board_domain, from_schema_emails=schema_emails
                )[:1]:
                    if await FindLeadsHandler._save_verified_candidate(
                        session, em, score, comp_name, city, job_title, d_url, "job_detail_page", user_id
                    ):
                        added += 1

        # 2-hop ATS company resolution or internal career/contact/team link crawl
        if added == 0:
            hop_urls: list[str] = []
            if any(h in board_domain for h in ("greenhouse.io", "lever.co", "ashbyhq.com")):
                ats_dom = await JobBoardExtractor.resolve_ats_company_domain(source_url, fast_http)
                if ats_dom and ats_dom != board_domain:
                    hop_urls = [f"https://{ats_dom}{p}" for p in ("/careers", "/jobs", "/contact", "/")]
            if not hop_urls:
                from bs4 import BeautifulSoup
                from urllib.parse import urljoin
                soup_hop = BeautifulSoup(html, "html.parser")
                seen_hop: set[str] = set()
                for a_tag in soup_hop.find_all("a", href=True):
                    href = str(a_tag["href"]).strip()
                    if not href or href.startswith(("#", "mailto:", "javascript:")):
                        continue
                    abs_u = urljoin(source_url, href)
                    p_u = urlparse(abs_u)
                    if p_u.netloc.lower().removeprefix("www.") != board_domain:
                        continue
                    if any(t in p_u.path.lower() for t in ("career", "job", "hiring", "join", "contact", "about", "team", "people", "recruit", "talent")):
                        if abs_u not in seen_hop:
                            seen_hop.add(abs_u)
                            hop_urls.append(abs_u)
                    if len(hop_urls) >= 5:
                        break
            unvisited_hops = await VisitedUrlRepository.filter_unvisited(session, hop_urls)
            if unvisited_hops:
                hop_results = await asyncio.gather(
                    *(fast_http.fetch_page(u, timeout=4.0) for u in unvisited_hops),
                    return_exceptions=True,
                )
                for h_url, h_res in zip(unvisited_hops, hop_results):
                    h_dom = urlparse(h_url).netloc.lower().removeprefix("www.") or board_domain
                    await VisitedUrlRepository.mark_visited(session, h_url, h_dom, page_type="career_hop", http_status=200)
                    if isinstance(h_res, tuple) and h_res[0] == 200 and h_res[2]:
                        for em, score in EmailExtractor.filter_and_rank_hr_emails(
                            EmailExtractor.extract_emails(h_res[2]), page_is_hiring=True
                        )[:2]:
                            if await FindLeadsHandler._save_verified_candidate(
                                session, em, score, "", city, role, h_url, "company_2hop_probe", user_id
                            ):
                                added += 1

        await SourceRepository.record_outcome(session, board_domain, sample_url=source_url, valid_emails=added)
        return added

    @staticmethod
    async def execute(
        session: AsyncSession,
        request: FindLeadsRequest,
        crawler: PlaywrightCrawler | None = None,
        user_id: uuid.UUID | None = None,
    ) -> FindLeadsResponse:
        lock = CrawlerState._get_lock()
        if CrawlerState.is_running:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A crawler is already active.")

        async with lock:
            if CrawlerState.is_running:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A crawler is already active.")
            CrawlerState.is_running = True
            CrawlerState.started_at = datetime.now(timezone.utc)
            CrawlerState.started_by_user_id = user_id

        fast_http = FastHttpClient()
        should_close = False
        if not crawler:
            crawler = PlaywrightCrawler(headless=True)
            await crawler.start()
            should_close = True

        new_leads_count = 0
        try:
            await publish_event(session, user_id, "discovery:started", {"is_running": True})
            preferred_portals = parse_portal_domains(None)
            if user_id:
                u_obj = await session.get(User, user_id)
                if u_obj and u_obj.job_portals:
                    preferred_portals = parse_portal_domains(u_obj.job_portals)

            total_current = await LeadRepository.count_leads(session)
            effective_target = (
                total_current + request.target_leads
                if request.target_leads <= total_current
                else request.target_leads
            )

            # Fast path: ingest structured public startup JSON/RSS job feeds in parallel
            feed_batches = await asyncio.gather(
                *(fast_http.search_startup_jobs_feed(role) for role in request.roles),
                return_exceptions=True,
            )
            feed_jobs_all: list[tuple[str, dict]] = []
            seen_feed_urls: set[str] = set()
            for role, batch in zip(request.roles, feed_batches):
                if isinstance(batch, list):
                    for job in batch:
                        j_url = job.get("url") or ""
                        if j_url and j_url not in seen_feed_urls:
                            seen_feed_urls.add(j_url)
                            feed_jobs_all.append((role, job))

            # Filter unvisited feed jobs in 1 batch DB query and pre-probe company careers pages concurrently
            unvisited_url_set = set(
                await VisitedUrlRepository.filter_unvisited(session, [job.get("url") or "" for _, job in feed_jobs_all])
            )
            unvisited_feed = [(role, job) for role, job in feed_jobs_all if (job.get("url") or "") in unvisited_url_set]

            probe_sem = asyncio.Semaphore(8)

            async def _probe_company_pages(company_url: str) -> list[tuple[str, tuple[int, str, str] | BaseException]]:
                if not company_url:
                    return []
                parsed_c = urlparse(company_url)
                if not parsed_c.netloc:
                    return []
                base_url = f"{parsed_c.scheme or 'https'}://{parsed_c.netloc}"
                probe_urls = [f"{base_url}{p}" for p in ("/careers", "/jobs", "/hiring", "/join-us", "/contact", "/about", "/")]
                async with probe_sem:
                    results = await asyncio.gather(
                        *(fast_http.fetch_page(u, timeout=4.5) for u in probe_urls),
                        return_exceptions=True,
                    )
                return list(zip(probe_urls, results))

            # Pre-probe only jobs whose description doesn't already contain an HR email
            jobs_needing_probe: list[tuple[int, str]] = []
            for idx, (_, job) in enumerate(unvisited_feed):
                desc_html = job.get("description") or ""
                desc_emails = EmailExtractor.extract_emails(desc_html)
                ranked_desc = EmailExtractor.filter_and_rank_hr_emails(desc_emails, page_is_hiring=True)
                if not ranked_desc:
                    c_url = job.get("company_url") or FindLeadsHandler._extract_company_url_from_description(desc_html)
                    if c_url:
                        jobs_needing_probe.append((idx, c_url))

            probed_by_idx: dict[int, list[tuple[str, tuple[int, str, str] | BaseException]]] = {}
            if jobs_needing_probe:
                probe_batches = await asyncio.gather(
                    *(_probe_company_pages(c_url) for _, c_url in jobs_needing_probe),
                    return_exceptions=True,
                )
                for (idx, _), p_res in zip(jobs_needing_probe, probe_batches):
                    if isinstance(p_res, list):
                        probed_by_idx[idx] = p_res

            for idx, (role, job) in enumerate(unvisited_feed):
                if CrawlerState.is_cancelled or (await LeadRepository.count_leads(session)) >= effective_target:
                    break
                job_url = job.get("url") or ""
                job_domain = urlparse(job_url).netloc or "startup-feed"
                await VisitedUrlRepository.mark_visited(
                    session, job_url, job_domain, page_type="job_detail", http_status=200
                )

                company_name = job.get("company") or "Hiring Company"
                job_city = job.get("city") or (request.cities[0] if request.cities else "Remote")
                description = job.get("description") or ""
                saved_for_job = False

                desc_emails = EmailExtractor.extract_emails(description)
                ranked_desc = EmailExtractor.filter_and_rank_hr_emails(desc_emails, page_is_hiring=True)
                for email, score in ranked_desc[:2]:
                    if await FindLeadsHandler._save_verified_candidate(
                        session,
                        email,
                        score,
                        company_name,
                        job_city,
                        job.get("title") or role,
                        job_url,
                        f"{job.get('source', 'feed')} Description",
                        user_id,
                    ):
                        saved_for_job = True
                        new_leads_count += 1
                        break

                if not saved_for_job:
                    for p_url, p_res in probed_by_idx.get(idx, []):
                        if isinstance(p_res, tuple) and len(p_res) == 3 and p_res[0] == 200 and p_res[2]:
                            p_emails = EmailExtractor.extract_emails(p_res[2])
                            p_ranked = EmailExtractor.filter_and_rank_hr_emails(p_emails, page_is_hiring=True)
                            if not p_ranked and request.use_ai and ("@" in p_res[2] or "[at]" in p_res[2].lower() or "(at)" in p_res[2].lower()):
                                p_ranked = await EmailExtractor.extract_hr_emails_with_llm(p_res[2])
                            for email, score in p_ranked[:2]:
                                if await FindLeadsHandler._save_verified_candidate(
                                    session,
                                    email,
                                    score,
                                    company_name,
                                    job_city,
                                    job.get("title") or role,
                                    p_url,
                                    f"{job.get('source', 'feed')} Careers Probe",
                                    user_id,
                                ):
                                    saved_for_job = True
                                    new_leads_count += 1
                                    break
                            if saved_for_job:
                                break

            for city in request.cities:
                if CrawlerState.is_cancelled or (await LeadRepository.count_leads(session)) >= effective_target:
                    break

                # Fast city-level Gemini Google Search Grounding (1 call per city covering all roles)
                if request.use_ai:
                    gemini_urls = await SourceDiscoverer.discover_city_with_gemini(
                        roles=request.roles, city=city, fast_http=fast_http, max_results=35
                    )
                    if gemini_urls:
                        g_prefetched = await asyncio.gather(
                            *(fast_http.fetch_page_final(item["url"], timeout=5.0) for item in gemini_urls),
                            return_exceptions=True,
                        )
                        primary_role = request.roles[0] if request.roles else "Software Engineer"
                        for item, pref in zip(gemini_urls, g_prefetched):
                            if CrawlerState.is_cancelled or (await LeadRepository.count_leads(session)) >= effective_target:
                                break
                            pre_tuple = pref if isinstance(pref, tuple) and len(pref) == 4 else None
                            new_leads_count += await FindLeadsHandler._process_discovered_source(
                                session=session,
                                source_url=item["url"],
                                board_domain=item["domain"],
                                role=primary_role,
                                city=city,
                                fast_http=fast_http,
                                crawler=crawler,
                                user_id=user_id,
                                prefetched=pre_tuple,
                                use_ai=request.use_ai,
                            )

                for role in request.roles:
                    if CrawlerState.is_cancelled or (await LeadRepository.count_leads(session)) >= effective_target:
                        break

                    discovered_urls = await SourceDiscoverer.discover_hiring_urls(
                        role=role, city=city, fast_http=fast_http, max_results=20,
                        preferred_portals=preferred_portals, use_ai=request.use_ai,
                    )
                    prefetched_pages = await asyncio.gather(
                        *(fast_http.fetch_page_final(item["url"], timeout=5.0) for item in discovered_urls),
                        return_exceptions=True,
                    )
                    for item, prefetched in zip(discovered_urls, prefetched_pages):
                        if CrawlerState.is_cancelled or (await LeadRepository.count_leads(session)) >= effective_target:
                            break
                        pre_tuple = prefetched if isinstance(prefetched, tuple) and len(prefetched) == 4 else None
                        new_leads_count += await FindLeadsHandler._process_discovered_source(
                            session=session,
                            source_url=item["url"],
                            board_domain=item["domain"],
                            role=role,
                            city=city,
                            fast_http=fast_http,
                            crawler=crawler,
                            user_id=user_id,
                            prefetched=pre_tuple,
                            use_ai=request.use_ai,
                        )

            total_verified = await LeadRepository.count_leads(session)
            if request.export_excel_after and total_verified > 0:
                await ExportExcelHandler.sync_master_excel(session, file_path="exports/leads_master.xlsx")

            return FindLeadsResponse(
                scraped_new_leads=new_leads_count,
                total_verified_leads=total_verified,
                visited_urls_count=0,
                message=f"Discovered {new_leads_count} verified HR leads from live hiring sites. Total leads: {total_verified}",
            )
        finally:
            await publish_event(
                session,
                user_id,
                "discovery:completed",
                {"is_running": False, "scraped_new_leads": new_leads_count},
            )
            await fast_http.close()
            if should_close and crawler:
                await crawler.close()
            CrawlerState.reset()
