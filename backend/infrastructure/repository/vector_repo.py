"""Repository for pgvector RAG chunks (resume + company context)."""

from __future__ import annotations

import logging
import uuid
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.service.ai import chunk_text, embed_batch, embed_text, extract_pdf_text
from infrastructure.repository.models import VectorChunk

logger = logging.getLogger("vector_repo")


class VectorRepository:
    @staticmethod
    async def index_resume_pdf(session: AsyncSession, user_id: uuid.UUID, pdf_path: str) -> int:
        """Extract text from resume PDF, chunk, embed via Gemini, and store in pgvector."""
        text_content = extract_pdf_text(pdf_path)
        chunks = chunk_text(text_content, chunk_size=700, overlap=120)

        await session.execute(
            delete(VectorChunk).where(
                VectorChunk.user_id == user_id,
                VectorChunk.source_type == "resume",
            )
        )

        if not chunks:
            await session.commit()
            return 0

        embeddings = await embed_batch(chunks)
        for idx, (content, vec) in enumerate(zip(chunks, embeddings)):
            session.add(
                VectorChunk(
                    user_id=user_id,
                    source_type="resume",
                    source_id=str(user_id),
                    chunk_index=idx,
                    content=content,
                    embedding=vec,
                )
            )
        await session.commit()
        return len(chunks)

    @staticmethod
    async def upsert_company_context(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        domain: str,
        raw_text: str,
    ) -> int:
        """Store crawled company/job text chunks for RAG outreach tailoring."""
        chunks = chunk_text(raw_text, chunk_size=700, overlap=100)[:4]
        if not chunks:
            return 0

        await session.execute(
            delete(VectorChunk).where(
                VectorChunk.user_id == user_id,
                VectorChunk.source_type == "company",
                VectorChunk.source_id == domain,
            )
        )

        embeddings = await embed_batch(chunks)
        for idx, (content, vec) in enumerate(zip(chunks, embeddings)):
            session.add(
                VectorChunk(
                    user_id=user_id,
                    source_type="company",
                    source_id=domain,
                    chunk_index=idx,
                    content=content,
                    embedding=vec,
                )
            )
        await session.commit()
        return len(chunks)

    @staticmethod
    async def count_chunks(session: AsyncSession, user_id: uuid.UUID, source_type: str = "resume") -> int:
        stmt = select(func.count(VectorChunk.id)).where(
            VectorChunk.user_id == user_id,
            VectorChunk.source_type == source_type,
        )
        res = await session.execute(stmt)
        return int(res.scalar_one() or 0)

    @staticmethod
    async def search_chunks(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        query: str,
        source_type: str = "resume",
        source_id: str | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        """Semantic cosine similarity search in pgvector, with keyword fallback."""
        query_vec = await embed_text(query)

        base_filters = [VectorChunk.source_type == source_type]
        if user_id is not None:
            base_filters.append(VectorChunk.user_id == user_id)
        if source_id is not None:
            base_filters.append(VectorChunk.source_id == source_id)

        if query_vec is not None:
            distance_expr = VectorChunk.embedding.cosine_distance(query_vec)
            stmt = (
                select(VectorChunk, distance_expr.label("distance"))
                .where(*base_filters, VectorChunk.embedding.is_not(None))
                .order_by(distance_expr.asc())
                .limit(top_k)
            )
            rows = (await session.execute(stmt)).all()
            if rows:
                return [
                    {
                        "id": str(row.VectorChunk.id),
                        "source_type": row.VectorChunk.source_type,
                        "source_id": row.VectorChunk.source_id,
                        "chunk_index": row.VectorChunk.chunk_index,
                        "content": row.VectorChunk.content,
                        "similarity": round(max(0.0, 1.0 - float(row.distance)), 4),
                    }
                    for row in rows
                ]

        # Fallback: return chunks ordered by chunk_index (filtered by keywords if possible)
        stmt = (
            select(VectorChunk)
            .where(*base_filters)
            .order_by(VectorChunk.chunk_index.asc())
            .limit(top_k)
        )
        chunks = (await session.execute(stmt)).scalars().all()
        return [
            {
                "id": str(c.id),
                "source_type": c.source_type,
                "source_id": c.source_id,
                "chunk_index": c.chunk_index,
                "content": c.content,
                "similarity": None,
            }
            for c in chunks
        ]
