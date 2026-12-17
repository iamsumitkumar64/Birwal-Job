import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from feature.auth.dto import UpdateProfileRequest
from feature.outreach.send_emails.dto import SendEmailsRequest
from infrastructure.repository.outbox_repo import OutboxRepository


def test_send_emails_request_daily_limit_defaults_to_none_and_validates():
    req = SendEmailsRequest()
    assert req.daily_limit is None

    req_350 = SendEmailsRequest(daily_limit=350)
    assert req_350.daily_limit == 350

    with pytest.raises(ValidationError):
        SendEmailsRequest(daily_limit=0)
    with pytest.raises(ValidationError):
        SendEmailsRequest(daily_limit=1001)
    with pytest.raises(ValidationError):
        SendEmailsRequest(min_delay_seconds=60, max_delay_seconds=45)


def test_update_profile_request_validates_limits_and_delays():
    body = UpdateProfileRequest(daily_limit=350, min_delay_seconds=35, max_delay_seconds=75)
    assert body.daily_limit == 350

    with pytest.raises(ValidationError):
        UpdateProfileRequest(daily_limit=0)
    with pytest.raises(ValidationError):
        UpdateProfileRequest(daily_limit=1001)
    with pytest.raises(ValidationError):
        UpdateProfileRequest(min_delay_seconds=10)


@pytest.mark.asyncio
async def test_outbox_status_reads_daily_limit_from_db_user():
    uid = uuid.uuid4()
    session = AsyncMock()

    counts_res = MagicMock()
    counts_res.all.return_value = [("PENDING", 4)]
    inbox_res = MagicMock()
    inbox_res.scalar.return_value = 0
    daily_res = MagicMock()
    daily_res.scalar.return_value = 12
    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = SimpleNamespace(
        daily_limit=350,
        min_delay_seconds=40,
        max_delay_seconds=80,
        cooldown_until=None,
        circuit_breaker_reason=None,
    )
    retry_res = MagicMock()
    retry_res.scalar.return_value = None
    hb_res = MagicMock()
    hb_res.scalar_one_or_none.return_value = None

    session.execute.side_effect = [counts_res, inbox_res, daily_res, user_res, retry_res, hb_res]

    status = await OutboxRepository.get_user_outbox_status(session, user_id=uid, daily_limit=50)
    assert status["daily_limit"] == 350
    assert status["daily_sent"] == 12
    assert status["min_delay_seconds"] == 40
    assert status["max_delay_seconds"] == 80


@pytest.mark.asyncio
async def test_outbox_status_handles_null_db_daily_limit_safely():
    uid = uuid.uuid4()
    session = AsyncMock()

    counts_res = MagicMock()
    counts_res.all.return_value = []
    inbox_res = MagicMock()
    inbox_res.scalar.return_value = 0
    daily_res = MagicMock()
    daily_res.scalar.return_value = 0
    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = SimpleNamespace(
        daily_limit=None,
        min_delay_seconds=None,
        max_delay_seconds=None,
        cooldown_until=None,
        circuit_breaker_reason=None,
    )
    retry_res = MagicMock()
    retry_res.scalar.return_value = None
    hb_res = MagicMock()
    hb_res.scalar_one_or_none.return_value = None

    session.execute.side_effect = [counts_res, inbox_res, daily_res, user_res, retry_res, hb_res]

    status = await OutboxRepository.get_user_outbox_status(session, user_id=uid, daily_limit=None)
    assert status["daily_limit"] == 250
