"""AI client utilities using Google Gemini for embeddings and structured generation."""

from __future__ import annotations

import asyncio
import logging
from typing import TypeVar

from pydantic import BaseModel
from infrastructure.database.config.config import settings

logger = logging.getLogger("ai_client")

T = TypeVar("T", bound=BaseModel)


def is_ai_configured() -> bool:
    """Return True if a non-empty GEMINI_API_KEY is configured."""
    return bool(settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip())


def _get_genai_client():
    from google import genai

    return genai.Client(api_key=settings.GEMINI_API_KEY.strip())


async def embed_text(text: str, dimensions: int = 768) -> list[float] | None:
    """Embed a single text string into a 768-dimensional vector using Gemini."""
    if not is_ai_configured() or not text.strip():
        return None
    try:
        from google.genai import types

        client = _get_genai_client()
        response = await asyncio.to_thread(
            client.models.embed_content,
            model=settings.GEMINI_EMBEDDING_MODEL,
            contents=text,
            config=types.EmbedContentConfig(output_dimensionality=dimensions),
        )
        if response.embeddings and response.embeddings[0].values:
            return list(response.embeddings[0].values)
    except Exception as exc:
        logger.warning(f"Gemini embed_text failed: {exc}")
    return None


async def embed_batch(texts: list[str], dimensions: int = 768) -> list[list[float] | None]:
    """Embed multiple chunks concurrently."""
    if not is_ai_configured() or not texts:
        return [None for _ in texts]
    return await asyncio.gather(*(embed_text(t, dimensions=dimensions) for t in texts))


async def generate_structured(prompt: str, schema: type[T], system_instruction: str | None = None) -> T | None:
    """Generate a validated Pydantic object using Gemini structured output."""
    if not is_ai_configured():
        return None
    try:
        from google.genai import types

        client = _get_genai_client()
        config = types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=schema,
            system_instruction=system_instruction,
        )
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=config,
        )
        if response.text:
            return schema.model_validate_json(response.text)
    except Exception as exc:
        logger.warning(f"Gemini generate_structured failed: {exc}")
    return None


async def generate_text(prompt: str, system_instruction: str | None = None, temperature: float = 0.3) -> str | None:
    """Generate plain text or HTML response using Gemini."""
    if not is_ai_configured():
        return None
    try:
        from google.genai import types

        client = _get_genai_client()
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
        )
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=config,
        )
        return (response.text or "").strip() or None
    except Exception as exc:
        logger.warning(f"Gemini generate_text failed: {exc}")
    return None
