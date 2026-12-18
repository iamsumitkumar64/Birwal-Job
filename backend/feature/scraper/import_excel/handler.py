import io
import json
import re
import uuid
from typing import BinaryIO
import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from feature.scraper.import_excel.dto import ImportExcelResponse, SeedLeadItem
from infrastructure.service.crawler_client.email_extractor import EmailExtractor
from infrastructure.repository.company_repo import CompanyRepository
from infrastructure.repository.lead_repo import LeadRepository

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

class ImportExcelHandler:
    @staticmethod
    def _normalize_column_name(col: str) -> str:
        c = str(col).strip().lower().replace(" ", "_").replace("-", "_")
        return c

    @staticmethod
    def _extract_domain_from_email(email: str) -> str:
        parts = email.split("@")
        if len(parts) == 2:
            domain = parts[1].strip().lower()
            # If standard public webmail, use company placeholder or domain
            return domain
        return "unknown.com"

    @staticmethod
    def _load_json_dataframe(file_content: bytes) -> pd.DataFrame | None:
        """Parse a JSON upload (array of lead objects or {'leads': [...]}) into a DataFrame."""
        try:
            payload = json.loads(file_content.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise ValueError("Invalid UTF-8 encoding in JSON file.") from exc
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON file: {exc}") from exc

        if isinstance(payload, dict) and isinstance(payload.get("leads"), list):
            records = payload["leads"]
        elif isinstance(payload, list):
            records = payload
        else:
            raise ValueError("JSON file must contain an array of lead objects or a {'leads': [...]} object.")

        if not records:
            return None
        if not all(isinstance(item, dict) for item in records):
            raise ValueError("Each entry in the JSON array must be an object.")
        return pd.DataFrame(records)

    @classmethod
    async def process_file(
        cls,
        session: AsyncSession,
        file_content: bytes,
        filename: str,
        user_id: uuid.UUID | None = None,
    ) -> ImportExcelResponse:
        # Load file into Pandas DataFrame based on extension
        lower_name = filename.lower()

        if lower_name.endswith(".json"):
            df = cls._load_json_dataframe(file_content)
            if df is None:
                return await cls.seed_leads(session, [], total_rows=0, invalid_count=0, user_id=user_id)
        elif lower_name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(file_content))
        else:
            # .xlsx or .xls
            df = pd.read_excel(io.BytesIO(file_content))

        # Normalize column mappings
        col_map = {}
        for col in df.columns:
            norm = cls._normalize_column_name(col)
            col_map[col] = norm
        df.rename(columns=col_map, inplace=True)

        # Identify key columns
        email_col = next(
            (c for c in df.columns if c in ["email", "hr_email", "contact_email", "mail", "e_mail"]),
            None,
        )
        if not email_col:
            raise ValueError(
                "Could not find an 'email' or 'hr_email' column in the uploaded Excel file. "
                f"Found columns: {list(df.columns)}"
            )

        company_col = next(
            (c for c in df.columns if c in ["company", "company_name", "organization", "firm", "startup"]),
            None,
        )
        name_col = next(
            (c for c in df.columns if c in ["name", "full_name", "hr_name", "recruiter", "contact_name", "contact"]),
            None,
        )
        role_col = next(
            (c for c in df.columns if c in ["role", "role_title", "job_role", "position", "title"]),
            None,
        )
        city_col = next(
            (c for c in df.columns if c in ["city", "location", "hub", "place"]),
            None,
        )
        domain_col = next(
            (c for c in df.columns if c in ["domain", "website", "company_domain", "url"]),
            None,
        )
        retention_col = next(
            (c for c in df.columns if c in ["retention", "retention_score", "score", "stability_score"]),
            None,
        )
        size_col = next(
            (c for c in df.columns if c in ["size", "company_size", "size_range", "employees"]),
            None,
        )

        items: list[SeedLeadItem] = []
        invalid_count = 0

        for _, row in df.iterrows():
            raw_email = str(row.get(email_col, "")).strip().lower()
            if not raw_email or raw_email == "nan" or not EMAIL_REGEX.match(raw_email):
                invalid_count += 1
                continue

            raw_company = str(row.get(company_col, "")).strip() if company_col else ""
            if not raw_company or raw_company == "nan":
                # Derive company name from domain or email
                domain_part = raw_email.split("@")[1].split(".")[0]
                raw_company = domain_part.capitalize()

            raw_name = str(row.get(name_col, "")).strip() if name_col else None
            if raw_name == "nan" or not raw_name:
                raw_name = None

            raw_role = str(row.get(role_col, "")).strip() if role_col else "Full Stack Developer"
            if raw_role == "nan" or not raw_role:
                raw_role = "Full Stack Developer"

            raw_city = str(row.get(city_col, "")).strip() if city_col else "Remote / India"
            if raw_city == "nan" or not raw_city:
                raw_city = "Remote / India"

            raw_domain = str(row.get(domain_col, "")).strip().lower() if domain_col else None
            if not raw_domain or raw_domain == "nan":
                raw_domain = cls._extract_domain_from_email(raw_email)
            else:
                # Strip http / https / www
                raw_domain = raw_domain.replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]

            try:
                retention_val = float(row.get(retention_col, 75.0)) if retention_col else 75.0
            except (ValueError, TypeError):
                retention_val = 75.0

            raw_size = str(row.get(size_col, "1-50")).strip() if size_col else "1-50"
            if raw_size == "nan" or not raw_size:
                raw_size = "1-50"

            items.append(
                SeedLeadItem(
                    company_name=raw_company,
                    email=raw_email,
                    full_name=raw_name,
                    role_title=raw_role,
                    city=raw_city,
                    domain=raw_domain,
                    company_size=raw_size,
                    retention_score=retention_val,
                )
            )

        return await cls.seed_leads(session, items, total_rows=len(df), invalid_count=invalid_count, user_id=user_id)

    @classmethod
    async def seed_leads(
        cls,
        session: AsyncSession,
        leads: list[SeedLeadItem],
        total_rows: int | None = None,
        invalid_count: int = 0,
        user_id: uuid.UUID | None = None,
    ) -> ImportExcelResponse:
        total = total_rows if total_rows is not None else len(leads)
        imported_count = 0
        skipped_count = 0
        imported_emails = []
        skipped_emails = []

        for item in leads:
            clean_email = item.email.strip().lower()

            is_valid, _, _ = await EmailExtractor.validate_email_deliverability(clean_email)
            if not is_valid:
                invalid_count += 1
                continue

            # Check if email is already in the database
            existing_lead = await LeadRepository.get_by_email(session, clean_email)
            if existing_lead:
                skipped_count += 1
                skipped_emails.append(clean_email)
                continue

            # Email NOT in DB: Create/Get Company, then save Lead
            domain = item.domain or cls._extract_domain_from_email(clean_email)
            company = await CompanyRepository.get_or_create(
                session=session,
                domain=domain,
                name=item.company_name,
                career_page_url=item.career_page_url or f"https://{domain}/careers",
                city=item.city,
                size_range=item.company_size or "1-50",
                retention_score=item.retention_score or 75.0,
            )

            await LeadRepository.save_lead(
                session=session,
                company_id=company.id,
                email=clean_email,
                full_name=item.full_name,
                role_title=item.role_title or "Full Stack Developer",
                source_type="excel_seed",
                source_url=f"seed_excel:{domain}",
                is_verified=True,
                user_id=user_id,
            )

            imported_count += 1
            imported_emails.append(clean_email)

        message = (
            f"Successfully seeded {imported_count} new leads into database. "
            f"Skipped {skipped_count} existing leads (already in DB)."
        )
        if invalid_count > 0:
            message += f" ({invalid_count} invalid rows skipped)."

        return ImportExcelResponse(
            imported_count=imported_count,
            skipped_existing_count=skipped_count,
            invalid_count=invalid_count,
            total_rows=total,
            imported_emails=imported_emails,
            skipped_emails=skipped_emails,
            message=message,
        )
