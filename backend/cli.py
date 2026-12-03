import asyncio
import typer
from rich.console import Console
from rich.table import Table

from infrastructure.database.config.config import AsyncSessionLocal
from infrastructure.database.init_db import init_db_async
from feature.scraper.find_leads.dto import FindLeadsRequest
from feature.scraper.find_leads.handler import FindLeadsHandler
from feature.scraper.export_excel.handler import ExportExcelHandler
from feature.outreach.send_emails.dto import SendEmailsRequest
from feature.outreach.send_emails.handler import SendEmailsHandler
from infrastructure.repository.lead_repo import LeadRepository
from infrastructure.repository.outreach_repo import OutreachRepository

app = typer.Typer(
    name="job-mail-sender",
    help="CLI for automated HR lead discovery and sequential email outreach.",
    add_completion=False,
)
console = Console()

@app.command("find-leads")
def find_leads(
    roles: str = typer.Option(
        "Full Stack Developer, Node.js Developer, MERN Developer, Backend Developer, React Node Developer",
        "--roles",
        "-r",
        help="Comma-separated list of target job roles"
    ),
    cities: str = typer.Option(
        "Noida, Gurugram, Bengaluru, Delhi, Pune, Hyderabad, Remote, Ahmedabad, Chandigarh, Mumbai",
        "--cities",
        "-c",
        help="Comma-separated list of target cities"
    ),
    days_old: int = typer.Option(7, "--days-old", "-d", help="Only consider listings posted within N days"),
    target: int = typer.Option(5000, "--target", "-t", help="Target number of verified leads"),
    export_excel: bool = typer.Option(True, "--export-excel/--no-export-excel", help="Auto-export leads into 500-row Excel batches"),
    batch_size: int = typer.Option(500, "--batch-size", "-b", help="Number of leads per Excel file"),
):
    """
    [Command 1] Start finding and storing HR email leads from Noida, Gurugram, Bengaluru, Delhi, etc.
    """
    async def _runner():
        await init_db_async()
        role_list = [r.strip() for r in roles.split(",") if r.strip()]
        city_list = [c.strip() for c in cities.split(",") if c.strip()]

        request = FindLeadsRequest(
            roles=role_list,
            cities=city_list,
            days_old=days_old,
            target_leads=target,
            export_excel_after=export_excel,
        )

        async with AsyncSessionLocal() as session:
            response = await FindLeadsHandler.execute(session, request)
            console.print(f"[bold green]✔ {response.message}[/bold green]")

    asyncio.run(_runner())

@app.command("send-emails")
def send_emails(
    daily_limit: int = typer.Option(50, "--daily-limit", "-l", help="Maximum emails to send today"),
    min_delay: int = typer.Option(60, "--min-delay", help="Minimum randomized delay between emails (seconds)"),
    max_delay: int = typer.Option(120, "--max-delay", help="Maximum randomized delay between emails (seconds)"),
    resume: str = typer.Option("assets/resumes/resume.pdf", "--resume", help="Path to PDF resume attachment"),
):
    """
    [Command 2] Start sending personalized job application emails one-by-one with CV and resume attachment.
    """
    async def _runner():
        await init_db_async()
        request = SendEmailsRequest(
            daily_limit=daily_limit,
            min_delay_seconds=min_delay,
            max_delay_seconds=max_delay,
            resume_path=resume,
        )

        async with AsyncSessionLocal() as session:
            response = await SendEmailsHandler.execute(session, request)
            console.print(f"[bold green]✔ {response.message}[/bold green]")

    asyncio.run(_runner())

@app.command("export-excel")
def export_excel(
    master_file: str = typer.Option("exports/leads_master.xlsx", "--master-file", "-m", help="Path to single master Excel file"),
    output_dir: str = typer.Option("exports", "--output-dir", "-o", help="Directory for exported Excel files"),
    export_batches: bool = typer.Option(False, "--batches", help="Also export partitioned 500-lead batch files"),
    batch_size: int = typer.Option(500, "--batch-size", "-b", help="Leads per batch file if --batches is set"),
):
    """
    Export all verified database leads into a single master Excel file ('exports/leads_master.xlsx').
    Tracks 'Mail Sent' (YES/NO/FAILED) and 'Sent At' timestamp for every contact.
    """
    async def _runner():
        await init_db_async()
        async with AsyncSessionLocal() as session:
            file_path, total, sent = await ExportExcelHandler.sync_master_excel(
                session, file_path=master_file
            )
            console.print(f"[bold green]✔ Master Excel synced successfully:[/bold green] [cyan]{file_path}[/cyan]")
            console.print(f"   • Total verified leads: [bold cyan]{total}[/bold cyan]")
            console.print(f"   • Application emails sent: [bold green]{sent}[/bold green]")
            console.print(f"   • Pending outreach: [bold yellow]{total - sent}[/bold yellow]")

            if export_batches and total > 0:
                console.print(f"\n[cyan]Exporting partitioned batches of {batch_size}...[/cyan]")
                _, batch_files = await ExportExcelHandler.export_batches(
                    session, output_dir=output_dir, batch_size=batch_size
                )
                for f in batch_files:
                    console.print(f"   - [dim]{f}[/dim]")

    asyncio.run(_runner())

@app.command("stats")
def show_stats():
    """
    Display current lead counts, visited pages, and today's outreach metrics.
    """
    async def _runner():
        await init_db_async()
        async with AsyncSessionLocal() as session:
            total_leads = await LeadRepository.count_leads(session)
            sent_today = await OutreachRepository.get_daily_sent_count(session)

            table = Table(title="Job Mail Sender — System Telemetry")
            table.add_column("Metric", style="cyan")
            table.add_column("Value", style="green")

            table.add_row("Total Verified HR Leads", str(total_leads))
            table.add_row("Emails Dispatched Today", str(sent_today))
            table.add_row("Excel Batches Ready (500 leads/ea)", str(total_leads // 500))

            console.print(table)

    asyncio.run(_runner())

@app.command("import-excel")
def import_excel(
    file_path: str = typer.Argument(..., help="Path to Excel (.xlsx, .xls), CSV (.csv), or JSON (.json) file to import and seed leads"),
):
    """
    [Command 3] Seed company and HR email leads from an Excel, CSV, or JSON file.
    Only stores leads into database if the email is NOT already present.
    """
    from feature.scraper.import_excel.handler import ImportExcelHandler

    async def _runner():
        await init_db_async()
        with open(file_path, "rb") as f:
            content = f.read()

        async with AsyncSessionLocal() as session:
            res = await ImportExcelHandler.process_file(session, content, file_path)
            console.print(f"[bold green]✔ {res.message}[/bold green]")
            console.print(f"   • Total rows in file: [bold cyan]{res.total_rows}[/bold cyan]")
            console.print(f"   • Newly seeded leads: [bold green]{res.imported_count}[/bold green]")
            console.print(f"   • Skipped existing leads: [bold yellow]{res.skipped_existing_count}[/bold yellow]")
            if res.invalid_count > 0:
                console.print(f"   • Invalid rows skipped: [bold red]{res.invalid_count}[/bold red]")

    asyncio.run(_runner())

if __name__ == "__main__":
    app()

