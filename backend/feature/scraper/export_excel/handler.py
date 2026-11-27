import os
import logging
from datetime import datetime, timezone
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.lead_repo import LeadRepository

logger = logging.getLogger("export_excel")

# Clean styling constants
HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")  # Navy
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
SENT_FILL = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")    # Soft Green
SENT_FONT = Font(name="Calibri", size=10, bold=True, color="375623")
FAILED_FILL = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")  # Soft Red
FAILED_FONT = Font(name="Calibri", size=10, bold=True, color="C65911")
PENDING_FONT = Font(name="Calibri", size=10, color="595959")
REGULAR_FONT = Font(name="Calibri", size=10)

THIN_BORDER = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

class ExportExcelHandler:
    @staticmethod
    def _ensure_dir_writable(path: str) -> str:
        """Ensure destination directory exists and is writable."""
        try:
            os.makedirs(path, exist_ok=True)
            try:
                os.chmod(path, 0o777)
            except Exception:
                pass
        except Exception:
            alt = os.path.join("/tmp", os.path.basename(path))
            os.makedirs(alt, exist_ok=True)
            return alt
        return path

    @staticmethod
    async def sync_master_excel(
        session: AsyncSession,
        file_path: str = "exports/leads_master.xlsx",
        status_mode: str = "actual",
    ) -> tuple[str, int, int]:
        """
        Synchronize all verified leads from database into a SINGLE MASTER Excel file.
        - Ensures every contact from DB is present.
        - Tracks 'Mail Sent' status ('YES', 'NO', 'FAILED') and 'Sent At' timestamp.
        - Formats the worksheet with auto-adjusted columns and clear color highlights.
        Returns: (file_path, total_leads, total_sent)
        """
        output_dir = os.path.dirname(file_path) or "exports"
        output_dir = ExportExcelHandler._ensure_dir_writable(output_dir)
        final_path = os.path.join(output_dir, os.path.basename(file_path))

        leads = await LeadRepository.get_verified_leads(session, limit=20000)
        total_leads = len(leads)
        if total_leads == 0:
            columns = [
                "S.No.", "Sent? [☑/☐]", "Company Name", "Domain", "Career Page URL", "City",
                "HR / Recruiter Name", "HR Email", "Role / Department", "Mail Sent",
                "Sent At", "Retention Score (0-100)", "Source Type", "Source URL", "Discovered Date"
            ]
            empty_df = pd.DataFrame(columns=columns)
            with pd.ExcelWriter(final_path, engine="openpyxl") as writer:
                empty_df.to_excel(writer, index=False, sheet_name="Master Leads")
            return final_path, 0, 0

        data = []
        sent_count = 0

        for idx, lead in enumerate(leads, start=1):
            company_name = lead.company.name if lead.company else "Unknown"
            domain = lead.company.domain if lead.company else ""
            career_url = lead.company.career_page_url if lead.company else ""
            city = lead.company.city if lead.company else ""
            retention = lead.company.retention_score if lead.company else 70.0

            mail_sent = "NO"
            sent_checkbox = "☐ Pending"
            sent_at_str = ""
            if status_mode != "pending" and lead.send_log:
                if lead.send_log.status == "SENT":
                    mail_sent = "YES"
                    sent_checkbox = "☑ Sent"
                    sent_count += 1
                    sent_at_str = lead.send_log.sent_at.strftime("%Y-%m-%d %H:%M:%S") if lead.send_log.sent_at else ""
                elif lead.send_log.status == "FAILED":
                    mail_sent = "FAILED"
                    sent_checkbox = "☒ Failed"
                elif lead.send_log.status == "IN_PROGRESS":
                    mail_sent = "IN_PROGRESS"
                    sent_checkbox = "⏳ Sending"

            data.append({
                "S.No.": idx,
                "Sent? [☑/☐]": sent_checkbox,
                "Company Name": company_name,
                "Domain": domain,
                "Career Page URL": career_url,
                "City": city,
                "HR / Recruiter Name": lead.full_name or "Hiring Team",
                "HR Email": lead.email,
                "Role / Department": lead.role_title,
                "Mail Sent": mail_sent,
                "Sent At": sent_at_str,
                "Retention Score (0-100)": round(retention, 1),
                "Source Type": lead.source_type,
                "Source URL": lead.source_url or "",
                "Discovered Date": lead.discovered_at.strftime("%Y-%m-%d %H:%M:%S") if lead.discovered_at else "",
            })

        df = pd.DataFrame(data)

        # Write styled Excel file using openpyxl
        with pd.ExcelWriter(final_path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Master Leads")
            ws = writer.sheets["Master Leads"]

            # Format Header Row
            for col_idx in range(1, len(df.columns) + 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)

            ws.row_dimensions[1].height = 26

            # Format Data Rows
            sent_box_col = df.columns.get_loc("Sent? [☑/☐]") + 1
            mail_sent_col = df.columns.get_loc("Mail Sent") + 1
            sent_at_col = df.columns.get_loc("Sent At") + 1

            for row_idx in range(2, len(df) + 2):
                ws.row_dimensions[row_idx].height = 20
                for col_idx in range(1, len(df.columns) + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.font = REGULAR_FONT
                    cell.border = THIN_BORDER
                    cell.alignment = Alignment(vertical="center")

                # Highlight 'Sent? [☑/☐]' checkbox column
                box_cell = ws.cell(row=row_idx, column=sent_box_col)
                box_cell.alignment = Alignment(horizontal="center", vertical="center")
                if "☑" in str(box_cell.value):
                    box_cell.fill = SENT_FILL
                    box_cell.font = SENT_FONT
                elif "☒" in str(box_cell.value):
                    box_cell.fill = FAILED_FILL
                    box_cell.font = FAILED_FONT
                else:
                    box_cell.font = PENDING_FONT

                # Highlight 'Mail Sent' column
                status_cell = ws.cell(row=row_idx, column=mail_sent_col)
                status_cell.alignment = Alignment(horizontal="center", vertical="center")
                if status_cell.value == "YES":
                    status_cell.fill = SENT_FILL
                    status_cell.font = SENT_FONT
                elif status_cell.value == "FAILED":
                    status_cell.fill = FAILED_FILL
                    status_cell.font = FAILED_FONT
                else:
                    status_cell.font = PENDING_FONT

                ws.cell(row=row_idx, column=sent_at_col).alignment = Alignment(horizontal="center", vertical="center")

            # Auto-adjust column widths
            for col in ws.columns:
                max_len = 0
                col_letter = col[0].column_letter
                for cell in col:
                    val_str = str(cell.value or "")
                    if len(val_str) > max_len:
                        max_len = len(val_str)
                ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)

        # Ensure write permissions
        try:
            os.chmod(final_path, 0o666)
        except Exception:
            pass

        return final_path, total_leads, sent_count

    @staticmethod
    def update_lead_email_status(
        file_path: str = "exports/leads_master.xlsx",
        email: str = "",
        status: str = "YES",
        sent_at: datetime | None = None,
    ) -> bool:
        """
        Fast in-place update of a lead's 'Mail Sent' and 'Sent At' values in the single master Excel file.
        Called immediately after an email is dispatched so the master file is always in sync with DB.
        """
        if not email or not os.path.exists(file_path):
            return False

        try:
            wb = openpyxl.load_workbook(file_path)
            ws = wb.active

            # Find column indices
            header_cells = [cell.value for cell in ws[1]]
            try:
                email_col = header_cells.index("HR Email") + 1
                status_col = header_cells.index("Mail Sent") + 1
                sent_at_col = header_cells.index("Sent At") + 1
            except ValueError:
                wb.close()
                return False

            clean_email = email.strip().lower()
            updated = False

            for row_idx in range(2, ws.max_row + 1):
                cell_val = str(ws.cell(row=row_idx, column=email_col).value or "").strip().lower()
                if cell_val == clean_email:
                    # Update status
                    stat_cell = ws.cell(row=row_idx, column=status_col)
                    stat_cell.value = status
                    stat_cell.alignment = Alignment(horizontal="center", vertical="center")

                    if status == "YES":
                        stat_cell.fill = SENT_FILL
                        stat_cell.font = SENT_FONT
                        time_str = sent_at.strftime("%Y-%m-%d %H:%M:%S") if sent_at else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        ws.cell(row=row_idx, column=sent_at_col).value = time_str
                    elif status == "FAILED":
                        stat_cell.fill = FAILED_FILL
                        stat_cell.font = FAILED_FONT

                    updated = True
                    break

            if updated:
                wb.save(file_path)
            wb.close()
            return updated
        except Exception as e:
            logger.warning(f"Failed to update Excel status for {email}: {e}")
            return False

    @staticmethod
    async def export_batches(
        session: AsyncSession,
        output_dir: str = "exports",
        batch_size: int = 500,
        unique_each_time: bool = False,
        status_mode: str = "actual",
    ) -> tuple[int, list[str]]:
        """
        Backward-compatible batch exporter for partitioned files (500 leads per file).
        Also syncs the master leads file.
        """
        master_filename = "leads_master_pending.xlsx" if status_mode == "pending" else "leads_master.xlsx"
        # Always sync master file first
        master_path, total, _ = await ExportExcelHandler.sync_master_excel(
            session,
            file_path=os.path.join(output_dir, master_filename),
            status_mode=status_mode,
        )

        leads = await LeadRepository.get_verified_leads(session, limit=20000)
        total_leads = len(leads)
        if total_leads == 0:
            return 0, [master_path]

        created_files = [master_path]
        batch_num = 1
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        for i in range(0, total_leads, batch_size):
            chunk = leads[i : i + batch_size]
            data = []

            for idx, lead in enumerate(chunk, start=1):
                company_name = lead.company.name if lead.company else "Unknown"
                domain = lead.company.domain if lead.company else ""
                career_url = lead.company.career_page_url if lead.company else ""
                city = lead.company.city if lead.company else ""
                retention = lead.company.retention_score if lead.company else 70.0

                mail_sent = "NO"
                sent_at_str = ""
                if status_mode != "pending" and lead.send_log:
                    if lead.send_log.status == "SENT":
                        mail_sent = "YES"
                        sent_at_str = lead.send_log.sent_at.strftime("%Y-%m-%d %H:%M:%S") if lead.send_log.sent_at else ""
                    elif lead.send_log.status == "FAILED":
                        mail_sent = "FAILED"

                data.append({
                    "S.No.": idx,
                    "Company Name": company_name,
                    "Domain": domain,
                    "Career Page URL": career_url,
                    "City": city,
                    "HR / Recruiter Name": lead.full_name or "Hiring Team",
                    "HR Email": lead.email,
                    "Role / Department": lead.role_title,
                    "Mail Sent": mail_sent,
                    "Sent At": sent_at_str,
                    "Retention Score (0-100)": round(retention, 1),
                    "Source Type": lead.source_type,
                    "Source URL": lead.source_url or "",
                    "Discovered Date": lead.discovered_at.strftime("%Y-%m-%d %H:%M:%S") if lead.discovered_at else "",
                })

            df = pd.DataFrame(data)

            if unique_each_time:
                file_name = f"batch_{batch_num:02d}_leads_500_{timestamp}.xlsx"
            else:
                file_name = f"batch_{batch_num:02d}_leads_500.xlsx"

            file_path = os.path.join(output_dir, file_name)

            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                sheet_name = f"Batch {batch_num}"
                df.to_excel(writer, index=False, sheet_name=sheet_name)
                ws = writer.sheets[sheet_name]
                for col in ws.columns:
                    max_len = max(len(str(cell.value or "")) for cell in col)
                    col_letter = col[0].column_letter
                    ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)

            created_files.append(file_path)
            batch_num += 1

        return total_leads, created_files
