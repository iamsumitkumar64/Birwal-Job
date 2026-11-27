from fastapi import APIRouter
from feature.scraper.find_leads.controller import router as find_leads_router
from feature.scraper.export_excel.controller import router as export_excel_router
from feature.scraper.list_leads.controller import router as list_leads_router
from feature.scraper.import_excel.controller import router as import_excel_router

scraper_router = APIRouter(prefix="/scraper", tags=["Lead Scraper"])

scraper_router.include_router(find_leads_router)
scraper_router.include_router(export_excel_router)
scraper_router.include_router(list_leads_router)
scraper_router.include_router(import_excel_router)
