import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from jinja2.exceptions import SecurityError
from jinja2.sandbox import SandboxedEnvironment

from feature.auth.dto import UserResponse
from feature.outreach.sync_bounces.controller import parse_bounced_recipients_from_dsn
from feature.scraper.find_leads.handler import FindLeadsHandler
from infrastructure.service.crawler_client.fast_http_client import validate_external_url
from infrastructure.service.security.crypto import decrypt_secret, encrypt_secret


def test_smtp_password_encryption_and_redaction():
    cipher = encrypt_secret("my-gmail-app-password")
    assert cipher != "my-gmail-app-password"
    assert decrypt_secret(cipher) == "my-gmail-app-password"

    fake_user = MagicMock(
        id=uuid.uuid4(), email="user@example.com", full_name="Test User",
        resume_path=None, resume_filename=None, phone=None, portfolio_url=None,
        github_url=None, linkedin_url=None, smtp_host="smtp.gmail.com",
        smtp_port=587, smtp_email="user@gmail.com", smtp_password=cipher,
        daily_limit=50, min_delay_seconds=60, max_delay_seconds=120,
        job_portals=None,
        created_at=datetime.now(timezone.utc),
    )
    dumped = UserResponse.from_user(fake_user).model_dump()
    assert dumped["has_smtp_password"] is True
    assert "smtp_password" not in dumped


def test_jinja_sandbox_blocks_ssti():
    with pytest.raises(SecurityError):
        SandboxedEnvironment(autoescape=True).from_string("{{ ''.__class__.__mro__[1].__subclasses__() }}").render()


def test_ssrf_url_validation():
    for bad in ("http://127.0.0.1:8000", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/", "file:///etc/passwd", "http://localhost"):
        ok, _ = validate_external_url(bad)
        assert ok is False


def test_parse_bounced_recipients_from_dsn():
    raw_dsn = (
        b"From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>\r\n"
        b"X-Failed-Recipients: nonexistent@startup.in\r\n"
        b"Content-Type: text/plain\r\n\r\n"
        b"Final-Recipient: rfc822; nonexistent@startup.in\r\n"
    )
    assert parse_bounced_recipients_from_dsn(raw_dsn) == ["nonexistent@startup.in"]


@pytest.mark.asyncio
async def test_discovered_source_never_fabricates_when_no_email_found():
    session = AsyncMock()
    fast_http = AsyncMock()
    fast_http.fetch_page.return_value = (200, "Jobs", "<html><body><p>Apply via ATS form only</p></body></html>")

    with (
        patch("feature.scraper.find_leads.handler.VisitedUrlRepository.is_visited", return_value=False),
        patch("feature.scraper.find_leads.handler.VisitedUrlRepository.mark_visited", return_value=None),
        patch("feature.scraper.find_leads.handler.SourceRepository.record_outcome", new_callable=AsyncMock),
        patch("feature.scraper.find_leads.handler.LeadRepository.save_lead", new_callable=AsyncMock) as mock_save,
    ):
        added = await FindLeadsHandler._process_discovered_source(
            session=session,
            source_url="https://hiringboard.io/jobs",
            board_domain="hiringboard.io",
            role="Node.js Developer",
            city="Bengaluru",
            fast_http=fast_http,
            crawler=None,
            user_id=None,
        )
        assert added == 0
        mock_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_expand_inbox_requeues_cancelled_or_dead_outbox_rows():
    from infrastructure.repository.models import HrContact, OutreachInbox
    from infrastructure.repository.outbox_repo import OutboxRepository

    uid = uuid.uuid4()
    cid = uuid.uuid4()
    inbox = OutreachInbox(id=uuid.uuid4(), user_id=uid, idempotency_key="k1", payload={})
    fake_contact = HrContact(id=cid, company_id=uuid.uuid4(), email="hr@acme.io", role_title="Dev", is_verified=True)

    contacts_result = MagicMock()
    contacts_result.scalars.return_value.all.return_value = [fake_contact]
    upsert_result = MagicMock(rowcount=1)

    session = AsyncMock()
    session.execute.side_effect = [contacts_result, upsert_result]

    count = await OutboxRepository.expand_inbox_to_outbox(session, inbox)
    assert count == 1
    assert inbox.status == "EXPANDED"
    compiled_sql = str(session.execute.call_args_list[1].args[0])
    assert "ON CONFLICT" in compiled_sql.upper()
    assert "DO UPDATE" in compiled_sql.upper()
