import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from infrastructure.repository.outbox_repo import OutboxRepository
from workers.outreach_cron import _process_user_batch


@pytest.mark.asyncio
async def test_release_locked_items_executes_update_and_commits():
    session = AsyncMock()
    session.execute.return_value = MagicMock(rowcount=2)
    ids = [uuid.uuid4(), uuid.uuid4()]

    released = await OutboxRepository.release_locked_items(session, ids)
    assert released == 2
    session.execute.assert_awaited_once()
    session.commit.assert_awaited_once()

    assert await OutboxRepository.release_locked_items(session, []) == 0


@pytest.mark.asyncio
async def test_expired_cooldown_resets_consecutive_failures_and_skips_pre_send_trip():
    uid = uuid.uuid4()
    item1 = SimpleNamespace(
        id=uuid.uuid4(),
        contact_id=uuid.uuid4(),
        contact=None,
        recipient_email="bad@invalid.test",
        inbox=SimpleNamespace(payload={"daily_limit": 250, "custom_subject": "Hi", "custom_body_html": "<p>Hello</p>"}),
    )
    item2 = SimpleNamespace(
        id=uuid.uuid4(),
        contact_id=uuid.uuid4(),
        contact=None,
        recipient_email="good@valid.test",
        inbox=SimpleNamespace(payload={"daily_limit": 250, "custom_subject": "Hi", "custom_body_html": "<p>Hello</p>"}),
    )
    user = SimpleNamespace(
        id=uid,
        daily_limit=250,
        min_delay_seconds=35,
        max_delay_seconds=75,
        consecutive_failures=10,
        cooldown_until=datetime.now(timezone.utc) - timedelta(minutes=1),
        circuit_breaker_reason="3 consecutive send/bounce failures; paused 15 minutes",
        smtp_email="sender@gmail.com",
        smtp_password="enc",
        full_name="Sender",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        phone=None,
        portfolio_url=None,
        linkedin_url=None,
        github_url=None,
        resume_path=None,
        resume_filename=None,
    )

    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = user
    inbox_res = MagicMock()
    inbox_res.scalar_one_or_none.return_value = None
    contact_res = MagicMock()
    contact_res.scalar_one_or_none.return_value = None
    tmpl_res = MagicMock()
    tmpl_res.scalar_one_or_none.return_value = SimpleNamespace(
        subject_template="Hi {{ company_name }}",
        body_html="<p>Hello</p>",
    )

    session = AsyncMock()
    session.execute.side_effect = [user_res, inbox_res, contact_res, contact_res, tmpl_res]

    ctx = AsyncMock()
    ctx.__aenter__.return_value = session
    ctx.__aexit__.return_value = False

    with (
        patch("workers.outreach_cron.AsyncSessionLocal", return_value=ctx),
        patch("workers.outreach_cron.OutreachRepository.get_daily_sent_count", return_value=0),
        patch("workers.outreach_cron.OutreachRepository.get_last_sent_at", return_value=None),
        patch("workers.outreach_cron.OutboxRepository.claim_user_batch", return_value=[item1, item2]),
        patch("workers.outreach_cron.decrypt_secret", return_value="app-password"),
        patch("workers.outreach_cron.SuppressionRepository.is_suppressed", side_effect=[(True, "blacklisted"), (False, None)]),
        patch("workers.outreach_cron.EmailExtractor.validate_email_deliverability", return_value=(True, "ok", "VERIFIED")),
        patch("workers.outreach_cron.OutboxRepository.mark_outbox_retry_or_dead", new_callable=AsyncMock),
        patch("workers.outreach_cron.publish_event", new_callable=AsyncMock),
        patch("workers.outreach_cron.ExportExcelHandler.update_lead_email_status"),
        patch("workers.outreach_cron.EmailClient.send_email", side_effect=RuntimeError("unexpected eof")),
        patch("workers.outreach_cron.OutboxRepository.release_locked_items", new_callable=AsyncMock) as mock_release,
        patch("workers.outreach_cron.asyncio.sleep", new_callable=AsyncMock),
    ):
        # item1 is pre-send skipped (must not increment consecutive_failures),
        # item2 hits credential/connection error and breaks; expired cooldown reset consecutive_failures to 0.
        await _process_user_batch(uid, asyncio.Semaphore(1))
        assert user.consecutive_failures == 0
        assert user.cooldown_until is None
        assert user.circuit_breaker_reason is None
        mock_release.assert_not_awaited()

    # Verify early break on item1 releases item2
    session.execute.side_effect = [user_res, inbox_res, contact_res, tmpl_res]
    with (
        patch("workers.outreach_cron.AsyncSessionLocal", return_value=ctx),
        patch("workers.outreach_cron.OutreachRepository.get_daily_sent_count", return_value=0),
        patch("workers.outreach_cron.OutreachRepository.get_last_sent_at", return_value=None),
        patch("workers.outreach_cron.OutboxRepository.claim_user_batch", return_value=[item1, item2]),
        patch("workers.outreach_cron.decrypt_secret", return_value="app-password"),
        patch("workers.outreach_cron.SuppressionRepository.is_suppressed", return_value=(False, None)),
        patch("workers.outreach_cron.EmailExtractor.validate_email_deliverability", return_value=(True, "ok", "VERIFIED")),
        patch("workers.outreach_cron.OutboxRepository.mark_outbox_retry_or_dead", new_callable=AsyncMock),
        patch("workers.outreach_cron.publish_event", new_callable=AsyncMock),
        patch("workers.outreach_cron.ExportExcelHandler.update_lead_email_status"),
        patch("workers.outreach_cron.EmailClient.send_email", side_effect=RuntimeError("unexpected eof")),
        patch("workers.outreach_cron.OutboxRepository.release_locked_items", new_callable=AsyncMock, return_value=1) as mock_rel,
    ):
        await _process_user_batch(uid, asyncio.Semaphore(1))
        mock_rel.assert_awaited_once_with(session, [item2.id])
