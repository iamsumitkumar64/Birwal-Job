import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from feature.scraper.import_excel.controller import import_excel_endpoint
from feature.scraper.import_excel.handler import ImportExcelHandler


@pytest.mark.asyncio
async def test_import_hr_emails_json_format():
    payload = [
        {
            "SNo": 1,
            "Name": "Akanksha Puri",
            "Email": "akanksha.puri@sourcefuse.com",
            "Title": "Associate Director HR",
            "Company": "SourceFuse Technologies",
        },
        {
            "SNo": 2,
            "Name": "Akanksha Sogani",
            "Email": "akanksha.sogani@perennialsys.com",
            "Title": "Head HR",
            "Company": "Perennial Systems",
        },
    ]
    raw_bytes = json.dumps(payload).encode("utf-8")
    fake_session = AsyncMock()

    with (
        patch(
            "feature.scraper.import_excel.handler.EmailExtractor.validate_email_deliverability",
            new=AsyncMock(return_value=(True, None, "DELIVERABLE")),
        ),
        patch(
            "feature.scraper.import_excel.handler.LeadRepository.get_by_email",
            new=AsyncMock(side_effect=[None, SimpleNamespace(id="existing-id")]),
        ),
        patch(
            "feature.scraper.import_excel.handler.CompanyRepository.get_or_create",
            new=AsyncMock(return_value=SimpleNamespace(id="company-1")),
        ) as mock_company,
        patch(
            "feature.scraper.import_excel.handler.LeadRepository.save_lead",
            new=AsyncMock(),
        ) as mock_save,
    ):
        res = await ImportExcelHandler.process_file(
            fake_session, raw_bytes, "HR_emails.json", user_id=None
        )

    assert res.total_rows == 2
    assert res.imported_count == 1
    assert res.skipped_existing_count == 1
    assert res.invalid_count == 0
    assert res.imported_emails == ["akanksha.puri@sourcefuse.com"]
    assert res.skipped_emails == ["akanksha.sogani@perennialsys.com"]

    mock_company.assert_awaited_once()
    assert mock_company.await_args.kwargs["name"] == "SourceFuse Technologies"
    assert mock_company.await_args.kwargs["domain"] == "sourcefuse.com"

    mock_save.assert_awaited_once()
    assert mock_save.await_args.kwargs["full_name"] == "Akanksha Puri"
    assert mock_save.await_args.kwargs["role_title"] == "Associate Director HR"
    assert mock_save.await_args.kwargs["email"] == "akanksha.puri@sourcefuse.com"


@pytest.mark.asyncio
async def test_import_empty_json_array():
    res = await ImportExcelHandler.process_file(AsyncMock(), b"[]", "empty.json")
    assert res.total_rows == 0
    assert res.imported_count == 0
    assert res.skipped_existing_count == 0
    assert res.invalid_count == 0


@pytest.mark.asyncio
async def test_import_invalid_json_raises_value_error():
    with pytest.raises(ValueError, match="Invalid JSON file"):
        await ImportExcelHandler.process_file(AsyncMock(), b"{bad json", "bad.json")


@pytest.mark.asyncio
async def test_controller_accepts_json_upload():
    class FakeUploadFile:
        filename = "HR_emails.json"

        async def read(self) -> bytes:
            return b"[]"

    res = await import_excel_endpoint(
        file=FakeUploadFile(),
        session=AsyncMock(),
        current_user=None,
    )
    assert res.total_rows == 0
    assert res.imported_count == 0


@pytest.mark.asyncio
async def test_controller_rejects_unsupported_extension():
    class FakeUploadFile:
        filename = "leads.txt"

        async def read(self) -> bytes:
            return b""

    with pytest.raises(HTTPException) as exc_info:
        await import_excel_endpoint(
            file=FakeUploadFile(),
            session=AsyncMock(),
            current_user=None,
        )
    assert exc_info.value.status_code == 400
