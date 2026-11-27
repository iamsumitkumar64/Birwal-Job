import argparse
import asyncio
import json
import logging
import os

from feature.scraper.find_leads.dto import FindLeadsRequest
from feature.scraper.find_leads.handler import CrawlerState, FindLeadsHandler
from infrastructure.database.config.config import AsyncSessionLocal
from infrastructure.database.init_db import init_db_async
from infrastructure.repository.crawler_repo import CrawlerRepository

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("crawler_worker")

POLL_INTERVAL_SECONDS = int(os.getenv("CRAWLER_POLL_INTERVAL_SECONDS", "5"))


async def _watch_cancellation(job_id) -> None:
    """Poll DB for user-triggered cancellation and signal CrawlerState."""
    while CrawlerState.is_running and not CrawlerState.is_cancelled:
        await asyncio.sleep(3)
        try:
            async with AsyncSessionLocal() as session:
                if await CrawlerRepository.is_job_stopped(session, job_id):
                    logger.info(f"Cancellation detected in DB for job {job_id}; stopping crawler...")
                    CrawlerState.request_cancellation()
                    break
        except Exception as exc:
            logger.warning(f"Cancellation watcher error for job {job_id}: {exc}")


async def run_once() -> bool:
    """Claim and run a single queued crawler job if available. Returns True if a job ran."""
    async with AsyncSessionLocal() as session:
        job = await CrawlerRepository.claim_next_queued_job(session)
        if not job:
            return False

    roles = json.loads(job.roles) if job.roles else ["Full Stack Developer"]
    cities = json.loads(job.cities) if job.cities else ["Bengaluru"]
    request = FindLeadsRequest(
        roles=roles,
        cities=cities,
        days_old=job.days_old or 7,
        target_leads=job.target_leads or 500,
        export_excel_after=True if job.export_excel_after is None else bool(job.export_excel_after),
    )

    logger.info(f"Claimed queued crawler job {job.id} (target_leads={request.target_leads}).")
    watcher_task = asyncio.create_task(_watch_cancellation(job.id))
    try:
        await FindLeadsHandler.run_background_job(
            job_id=job.id,
            request=request,
            user_id=job.user_id,
        )
    finally:
        watcher_task.cancel()
        try:
            await watcher_task
        except asyncio.CancelledError:
            pass
    return True


async def main(once: bool = False) -> None:
    await init_db_async()
    async with AsyncSessionLocal() as session:
        await CrawlerRepository.reset_dangling_jobs(session)

    logger.info(f"Crawler worker started (poll_interval={POLL_INTERVAL_SECONDS}s).")
    while True:
        try:
            ran = await run_once()
            if once:
                break
            if not ran:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
        except Exception as exc:
            logger.exception(f"Unexpected error in crawler worker loop: {exc}")
            if once:
                break
            await asyncio.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Decoupled crawler worker")
    parser.add_argument("--once", action="store_true", help="Poll once and exit")
    args = parser.parse_args()
    asyncio.run(main(once=args.once))

