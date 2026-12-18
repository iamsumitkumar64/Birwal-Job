from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from feature.scraper.find_leads.handler import FindLeadsHandler
from infrastructure.service.crawler_client.job_board_extractor import JobBoardExtractor
from infrastructure.service.crawler_client.source_discoverer import parse_duckduckgo_html


def test_parse_duckduckgo_html_unwraps_and_filters_noise():
    html = """
    <html><body>
      <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fwellfound.com%2Fjobs">Wellfound</a>
      <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3D123">YouTube</a>
      <a class="result__a" href="https://remoteok.com/remote-node-jobs">RemoteOK</a>
    </body></html>
    """
    with patch("infrastructure.service.crawler_client.source_discoverer.validate_external_url", return_value=(True, None)):
        res = parse_duckduckgo_html(html)
    domains = [r["domain"] for r in res]
    assert "wellfound.com" in domains
    assert "remoteok.com" in domains
    assert "youtube.com" not in domains


def test_job_board_extractor_parses_jsonld_and_skips_expired():
    html = """
    <html>
      <head>
        <script type="application/ld+json">
        [
          {
            "@type": "JobPosting",
            "title": "Node.js Backend Engineer",
            "validThrough": "2099-12-31T23:59:59Z",
            "hiringOrganization": {"name": "Acme Labs", "sameAs": "https://acmelabs.io"},
            "description": "Send resume to talent@acmelabs.io"
          },
          {
            "@type": "JobPosting",
            "title": "Expired Role",
            "validThrough": "2020-01-01T00:00:00Z",
            "hiringOrganization": {"name": "Old Corp"},
            "description": "hr@oldcorp.com"
          }
        ]
        </script>
      </head>
      <body>
        <footer><a href="mailto:support@jobboard.com">Support</a></footer>
      </body>
    </html>
    """
    postings = JobBoardExtractor.extract_structured_postings(html, "https://jobboard.com/jobs")
    assert len(postings) == 1
    assert postings[0]["company"] == "Acme Labs"
    assert "talent@acmelabs.io" in postings[0]["emails"]

    ranked = JobBoardExtractor.extract_hr_emails_from_posting_page(
        html, board_domain="jobboard.com", from_schema_emails=postings[0]["emails"]
    )
    assert ranked == [("talent@acmelabs.io", 100)]


@pytest.mark.asyncio
async def test_blocked_source_records_403_decay():
    session = AsyncMock()
    fast_http = AsyncMock()
    fast_http.fetch_page.return_value = (403, "", "")

    with (
        patch("feature.scraper.find_leads.handler.VisitedUrlRepository.is_visited", return_value=False),
        patch("feature.scraper.find_leads.handler.VisitedUrlRepository.mark_visited", return_value=None),
        patch("feature.scraper.find_leads.handler.SourceRepository.record_outcome", new_callable=AsyncMock) as mock_rec,
    ):
        added = await FindLeadsHandler._process_discovered_source(
            session=session,
            source_url="https://blockedboard.com/jobs",
            board_domain="blockedboard.com",
            role="Node.js Developer",
            city="Bengaluru",
            fast_http=fast_http,
            crawler=None,
            user_id=None,
        )
        assert added == 0
        mock_rec.assert_awaited_once()
        assert mock_rec.call_args.kwargs["blocked"] is True
