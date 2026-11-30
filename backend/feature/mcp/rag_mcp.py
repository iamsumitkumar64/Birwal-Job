"""MCP Server exposing Resume RAG chunks, HR Leads, and Outreach status over HTTP (/mcp/rag)."""

from __future__ import annotations

import uuid
try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]
from sqlalchemy import func, select

from infrastructure.database.config.config import AsyncSessionLocal
from infrastructure.repository.models import Company, EmailOutbox, HrContact
from infrastructure.repository.vector_repo import VectorRepository

mcp_server = MCPServer("ClearReach RAG & Outreach MCP")


@mcp_server.tool()
async def search_resume_chunks(query: str, user_id: str, top_k: int = 5) -> list[dict]:
    """Search indexed user resume PDF chunks in pgvector by semantic similarity."""
    parsed_uid = uuid.UUID(user_id)
    async with AsyncSessionLocal() as session:
        return await VectorRepository.search_chunks(
            session=session,
            user_id=parsed_uid,
            query=query,
            source_type="resume",
            top_k=max(1, min(20, top_k)),
        )


@mcp_server.tool()
async def search_leads(query: str = "", city: str = "", limit: int = 20) -> list[dict]:
    """Search discovered HR leads by company, email, role, or city."""
    async with AsyncSessionLocal() as session:
        stmt = (
            select(HrContact, Company)
            .join(Company, HrContact.company_id == Company.id)
            .order_by(HrContact.confidence_score.desc())
            .limit(max(1, min(50, limit)))
        )
        if query.strip():
            like = f"%{query.strip()}%"
            stmt = stmt.where(
                Company.name.ilike(like)
                | HrContact.email.ilike(like)
                | HrContact.role_title.ilike(like)
            )
        if city.strip():
            stmt = stmt.where(Company.city.ilike(f"%{city.strip()}%"))

        rows = (await session.execute(stmt)).all()
        return [
            {
                "id": str(r.HrContact.id),
                "company_name": r.Company.name,
                "city": r.Company.city,
                "email": r.HrContact.email,
                "role_title": r.HrContact.role_title,
                "verification_status": r.HrContact.verification_status,
                "confidence_score": r.HrContact.confidence_score,
            }
            for r in rows
        ]


@mcp_server.tool()
async def get_outreach_status() -> dict:
    """Get aggregate outreach queue and delivery counts."""
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(EmailOutbox.status, func.count(EmailOutbox.id)).group_by(EmailOutbox.status)
            )
        ).all()
        return {str(status): int(count) for status, count in rows}
