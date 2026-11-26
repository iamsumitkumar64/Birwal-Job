from fastapi import APIRouter
from feature.auth.controller import router as auth_endpoints

auth_router = APIRouter()
auth_router.include_router(auth_endpoints)
