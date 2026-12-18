from unittest.mock import MagicMock, patch
import pytest

from infrastructure.service.crawler_client.email_extractor import EmailExtractor


def test_blocks_marketing_generic_and_system_emails():
    bad_emails = [
        "marketing@acme.com", "marketing.india@acme.com", "digital_marketing@acme.com",
        "growth@acme.com", "newsletter@acme.com", "sales@acme.com", "support@acme.com",
        "info@acme.com", "hello@acme.com", "contact@acme.com", "enquiries@acme.com",
        "admin@acme.com", "noreply@acme.com", "postmaster@acme.com", "alerts@sentry.io",
    ]
    for email in bad_emails:
        blocked, reason = EmailExtractor.is_non_hr_or_marketing(email)
        assert blocked is True, f"Expected {email} to be blocked"
        assert reason
        assert EmailExtractor.score_hr_email(email, page_is_hiring=True) == 0


def test_no_substring_trap_for_hr_or_work():
    assert EmailExtractor.score_hr_email("chris@acme.com", page_is_hiring=False) < 75
    assert EmailExtractor.score_hr_email("network@acme.com", page_is_hiring=False) < 75
    assert EmailExtractor.score_hr_email("hr@acme.com", page_is_hiring=True) == 100
    assert EmailExtractor.score_hr_email("careers@acme.com", page_is_hiring=True) == 100
    assert EmailExtractor.score_hr_email("talent.acquisition@acme.com", page_is_hiring=True) == 92


def test_extract_emails_strips_scripts_comments_and_mailto_queries():
    html = """
    <html>
      <head><script>var t = "error@sentry.io";</script><style>/* hidden@wixpress.com */</style></head>
      <body>
        <!-- dev@example.com -->
        <p>Reach us at <a href="mailto:careers@acme.io?subject=Full%20Stack">Careers</a></p>
        <footer><a href="mailto:marketing@acme.io">Marketing</a></footer>
      </body>
    </html>
    """
    extracted = EmailExtractor.extract_emails(html)
    assert "careers@acme.io" in extracted
    assert "error@sentry.io" not in extracted
    assert "hidden@wixpress.com" not in extracted
    assert "dev@example.com" not in extracted
    assert EmailExtractor.filter_and_rank_hr_emails(extracted, page_is_hiring=True) == [("careers@acme.io", 100)]


@pytest.mark.asyncio
async def test_null_mx_rejected():
    fake_record = MagicMock()
    fake_record.exchange = "."
    fake_record.preference = 0
    with patch("infrastructure.service.crawler_client.email_extractor._dns_resolver.resolve", return_value=[fake_record]):
        assert await EmailExtractor.resolve_mx_hosts("nullmx.example") == []


@pytest.mark.asyncio
async def test_smtp_probe_outcomes():
    smtp_ok = MagicMock()
    smtp_ok.__enter__.return_value = smtp_ok
    smtp_ok.rcpt.side_effect = [(550, b"No such user"), (250, b"OK")]
    with patch("smtplib.SMTP", return_value=smtp_ok):
        st, _ = await EmailExtractor.probe_smtp_mailbox("hr@acme.io", ["mx.acme.io"])
        assert st == "VERIFIED_MAILBOX"

    smtp_bad = MagicMock()
    smtp_bad.__enter__.return_value = smtp_bad
    smtp_bad.rcpt.side_effect = [(550, b"No such user"), (550, b"User unknown")]
    with patch("smtplib.SMTP", return_value=smtp_bad):
        st, _ = await EmailExtractor.probe_smtp_mailbox("fake@acme.io", ["mx.acme.io"])
        assert st == "INVALID_MAILBOX"

    with patch("smtplib.SMTP", side_effect=OSError("Port 25 blocked")):
        st, _ = await EmailExtractor.probe_smtp_mailbox("hr@acme.io", ["mx.acme.io"])
        assert st == "EXTRACTED_MX_ONLY"


def test_expanded_recruiting_tokens_score_high():
    high_value = [
        "founders@acme.io",
        "apply@acme.io",
        "resume@acme.io",
        "resumes@acme.io",
        "cv@acme.io",
        "cto@acme.io",
        "engineering@acme.io",
        "work@acme.io",
    ]
    for email in high_value:
        assert EmailExtractor.score_hr_email(email, page_is_hiring=True) >= 75, f"Expected {email} >= 75"

    for blocked in ["marketing@acme.io", "support@acme.io", "info@acme.io"]:
        assert EmailExtractor.score_hr_email(blocked, page_is_hiring=True) == 0


@pytest.mark.asyncio
async def test_port25_blocked_cache_skips_repeat_sockets():
    import infrastructure.service.crawler_client.email_extractor as ee_mod

    ee_mod._port25_blocked_until = 0.0
    smtp_mock = MagicMock(side_effect=OSError("Network is unreachable"))
    with patch("smtplib.SMTP", smtp_mock):
        st1, reason1 = await EmailExtractor.probe_smtp_mailbox("hr@acme.io", ["mx.acme.io"])
        assert st1 == "EXTRACTED_MX_ONLY"
        assert "blocked" in reason1.lower() or "mx" in reason1.lower()
        assert smtp_mock.call_count == 1

        # Second call within TTL must hit the cache without calling smtplib.SMTP again
        st2, reason2 = await EmailExtractor.probe_smtp_mailbox("careers@other.io", ["mx.other.io"])
        assert st2 == "EXTRACTED_MX_ONLY"
        assert "cached" in reason2.lower()
        assert smtp_mock.call_count == 1
    ee_mod._port25_blocked_until = 0.0


@pytest.mark.asyncio
async def test_extract_hr_emails_with_llm_obfuscated_and_no_fabrication():
    from pydantic import BaseModel

    class _FakeResp(BaseModel):
        emails: list[str] = ["hr@acme.io", "invented@fake.com", "marketing@acme.io"]

    html = "<html><body><p>Hiring engineers! Send CV to hr [at] acme [dot] io</p></body></html>"
    with patch("infrastructure.service.ai.is_ai_configured", return_value=True), \
         patch("infrastructure.service.ai.generate_structured", return_value=_FakeResp()):
        results = await EmailExtractor.extract_hr_emails_with_llm(html)
    assert results == [("hr@acme.io", 100)]


@pytest.mark.asyncio
async def test_smtp_probe_treats_spamhaus_policy_block_as_mx_only():
    import infrastructure.service.crawler_client.email_extractor as ee_mod

    ee_mod._port25_blocked_until = 0.0
    smtp_spamhaus = MagicMock()
    smtp_spamhaus.__enter__.return_value = smtp_spamhaus
    smtp_spamhaus.rcpt.side_effect = [
        (550, b"5.7.1 Service unavailable, Client host [182.68.167.192] blocked using Spamhaus"),
        (550, b"5.7.1 Service unavailable, Client host [182.68.167.192] blocked using Spamhaus"),
    ]
    with patch("smtplib.SMTP", return_value=smtp_spamhaus):
        st, reason = await EmailExtractor.probe_smtp_mailbox("hr@acme.io", ["mx.acme.io"])
        assert st == "EXTRACTED_MX_ONLY"
        assert "blocked" in reason.lower()
    ee_mod._port25_blocked_until = 0.0

