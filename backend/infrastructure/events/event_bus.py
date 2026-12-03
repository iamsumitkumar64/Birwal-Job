import asyncio
import json
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone
import asyncpg
from fastapi import WebSocket
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import _async_db_url

logger = logging.getLogger("event_bus")
CHANNEL_NAME = "app_events"


class WsConnectionManager:
    def __init__(self):
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections[user_id].add(ws)

    def disconnect(self, user_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(user_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self._connections.pop(user_id, None)

    async def send_to_user(self, user_id: str | None, event: dict) -> None:
        payload = json.dumps(event, default=str)
        targets = (
            list(self._connections.get(user_id, set()))
            if user_id
            else [ws for conns in self._connections.values() for ws in conns]
        )
        dead: list[tuple[str, WebSocket]] = []
        for ws in targets:
            try:
                await ws.send_text(payload)
            except Exception:
                uid = user_id or next((k for k, v in self._connections.items() if ws in v), "")
                if uid:
                    dead.append((uid, ws))
        for uid, ws in dead:
            self.disconnect(uid, ws)


ws_manager = WsConnectionManager()


async def publish_event(
    session: AsyncSession,
    user_id: uuid.UUID | None,
    event_type: str,
    data: dict,
) -> None:
    """Publish a real-time event via PostgreSQL NOTIFY (works across worker containers)."""
    payload = json.dumps({
        "user_id": str(user_id) if user_id else None,
        "type": event_type,
        "ts": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }, default=str)
    try:
        await session.execute(
            text("SELECT pg_notify(:channel, :payload)"),
            {"channel": CHANNEL_NAME, "payload": payload},
        )
        await session.commit()
    except Exception as exc:
        logger.debug(f"pg_notify skipped ({event_type}): {exc}")


async def listen_pg_events(stop_event: asyncio.Event) -> None:
    """Background task inside FastAPI that forwards PostgreSQL NOTIFY events to WebSockets."""
    raw_dsn = _async_db_url.replace("postgresql+asyncpg://", "postgresql://")
    while not stop_event.is_set():
        conn: asyncpg.Connection | None = None
        try:
            conn = await asyncpg.connect(raw_dsn)

            def _on_notify(_conn, _pid, _channel, payload: str):
                try:
                    evt = json.loads(payload)
                    uid = evt.get("user_id")
                    asyncio.create_task(ws_manager.send_to_user(uid, evt))
                except Exception as e:
                    logger.debug(f"Malformed pg_notify payload: {e}")

            await conn.add_listener(CHANNEL_NAME, _on_notify)
            while not stop_event.is_set():
                await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning(f"pg_listen reconnecting: {exc}")
            await asyncio.sleep(3.0)
        finally:
            if conn and not conn.is_closed():
                try:
                    await conn.close()
                except Exception:
                    pass
