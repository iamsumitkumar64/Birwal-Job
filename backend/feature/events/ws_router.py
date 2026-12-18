from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from infrastructure.service.events.event_bus import ws_manager
from infrastructure.service.security.jwt_token import decode_access_token

ws_router = APIRouter(tags=["WebSocket Events"])


@ws_router.websocket("/ws/events")
async def websocket_events(websocket: WebSocket, token: str = Query(...)):
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        await websocket.close(code=4401)
        return

    user_id = str(payload["sub"])
    await ws_manager.connect(user_id, websocket)
    try:
        while True:
            # Keep connection alive; ignore client pings/messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(user_id, websocket)
    except Exception:
        ws_manager.disconnect(user_id, websocket)
