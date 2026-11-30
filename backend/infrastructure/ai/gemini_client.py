"""AI client utilities using Google Gemini for embeddings and structured generation."""

from __future__ import annotations

import asyncio
import logging
import time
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

    return genai.Client(
        api_key=settings.GEMINI_API_KEY.strip(),
        http_options={"api_version": "v1beta"},
    )


_gemini_lock = asyncio.Lock()
_last_gemini_call: float = 0.0
_MIN_GEMINI_INTERVAL = 4.0  # stay safely under 15 RPM free-tier limit


async def _wait_rate_limit() -> None:
    global _last_gemini_call
    async with _gemini_lock:
        now = time.monotonic()
        wait = _MIN_GEMINI_INTERVAL - (now - _last_gemini_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_gemini_call = time.monotonic()


def _candidate_models() -> list[str]:
    models = ["gemini-3.5-flash-lite", settings.GEMINI_MODEL]
    seen: list[str] = []
    for m in models:
        if m and m not in seen:
            seen.append(m)
    return seen


def _is_retryable_model_error(msg: str) -> bool:
    return any(code in msg for code in ("503", "429", "404", "UNAVAILABLE", "NOT_FOUND", "RESOURCE_EXHAUSTED"))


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
    from google.genai import types

    client = _get_genai_client()
    config = types.GenerateContentConfig(
        temperature=0.0,
        response_mime_type="application/json",
        response_schema=schema,
        system_instruction=system_instruction,
    )
    for model_name in _candidate_models():
        try:
            await _wait_rate_limit()
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=prompt,
                config=config,
            )
            if response.text:
                return schema.model_validate_json(response.text)
        except Exception as exc:
            msg = str(exc)
            if _is_retryable_model_error(msg):
                logger.warning(f"Gemini {model_name} unavailable/busy, trying fallback...")
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    await asyncio.sleep(1.0)
                continue
            logger.warning(f"Gemini generate_structured failed on {model_name}: {exc}")
            break
    return None


async def generate_text(prompt: str, system_instruction: str | None = None, temperature: float = 0.3) -> str | None:
    """Generate plain text or HTML response using Gemini."""
    if not is_ai_configured():
        return None
    from google.genai import types

    client = _get_genai_client()
    config = types.GenerateContentConfig(
        temperature=temperature,
        system_instruction=system_instruction,
    )
    for model_name in _candidate_models():
        try:
            await _wait_rate_limit()
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=prompt,
                config=config,
            )
            text = (response.text or "").strip()
            if text:
                return text
        except Exception as exc:
            msg = str(exc)
            if _is_retryable_model_error(msg):
                logger.warning(f"Gemini {model_name} unavailable/busy, trying fallback...")
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    await asyncio.sleep(1.0)
                continue
            logger.warning(f"Gemini generate_text failed on {model_name}: {exc}")
            break
    return None


async def search_with_grounding(prompt: str) -> list[dict]:
    """Use Gemini Google Search Grounding (v1beta) to discover live web URLs."""
    if not is_ai_configured():
        return []
    from google.genai import types

    client = _get_genai_client()
    config = types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.1,
    )
    for model_name in _candidate_models():
        try:
            await _wait_rate_limit()
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=prompt,
                config=config,
            )
            results: list[dict] = []
            seen: set[str] = set()
            candidates = response.candidates or []
            gm = candidates[0].grounding_metadata if candidates else None
            chunks = gm.grounding_chunks if gm and gm.grounding_chunks else []
            for chunk in chunks:
                web = getattr(chunk, "web", None)
                if not web or not getattr(web, "uri", None):
                    continue
                uri = str(web.uri).strip()
                title = str(getattr(web, "title", "") or "").strip().lower()
                if uri in seen:
                    continue
                seen.add(uri)
                domain = title.removeprefix("www.") if "." in title and " " not in title else ""
                results.append({"url": uri, "domain": domain, "source": "gemini_google_search"})
            return results
        except Exception as exc:
            msg = str(exc)
            if _is_retryable_model_error(msg):
                logger.warning(f"Gemini grounding {model_name} unavailable/busy, trying fallback...")
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    await asyncio.sleep(1.0)
                continue
            logger.warning(f"Gemini search_with_grounding failed on {model_name}: {exc}")
            break
    return []
