"""PDF text extraction and overlapping chunking utilities (adapted from Nestjs-Vector-RAG-LLM-MCP)."""

from __future__ import annotations

import re
from pathlib import Path
from pypdf import PdfReader


def normalize_whitespace(text: str) -> str:
    """Collapse excessive whitespace while preserving readable structure."""
    return re.sub(r"\s+", " ", text or "").strip()


def extract_pdf_text(file_path: str | Path) -> str:
    """Extract and normalize text from a PDF file."""
    reader = PdfReader(str(file_path))
    pages = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        if raw.strip():
            pages.append(raw.strip())
    return normalize_whitespace("\n\n".join(pages))


def chunk_text(text: str, chunk_size: int = 700, overlap: int = 120) -> list[str]:
    """Split text into overlapping character chunks for vector indexing."""
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        segment = cleaned[start:end].strip()
        if segment:
            chunks.append(segment)
        if end >= len(cleaned):
            break
        start += step
    return chunks
