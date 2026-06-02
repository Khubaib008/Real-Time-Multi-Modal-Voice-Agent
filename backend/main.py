"""FastAPI entry point for the Voice Assistant Pipeline."""

from __future__ import annotations

import json
import time

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.replay.replay_engine import ReplayEngine
from app.routes.websocket import websocket_endpoint as ws_endpoint

app = FastAPI(title="Voice Assistant Pipeline", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

replay_engine = ReplayEngine()


@app.get("/")
async def health() -> dict:
    return {"status": "ok", "service": "voice-assistant"}

@app.get("/health")
async def health_check() -> dict:
    return {"status": "ok", "service": "voice-assistant"}


# WebSocket route
app.add_api_websocket_route("/ws", ws_endpoint)


# Replay API
@app.get("/api/sessions")
async def list_sessions() -> dict:
    sessions = await replay_engine.list_sessions()
    return {"sessions": sessions}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str) -> dict:
    meta = await replay_engine.load_meta(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    return meta


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    deleted = await replay_engine.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": True}


@app.post("/api/sessions/upload")
async def upload_session(
    audio: UploadFile = File(...),
    metadata: str = Form(...),
) -> dict:
    session_id = json.loads(metadata).get(
        "session_id", f"replay_{int(time.time())}"
    )
    audio_bytes = await audio.read()
    meta = json.loads(metadata)
    await replay_engine.save_session(
        session_id=session_id,
        audio_bytes=audio_bytes,
        telemetry_log=meta.get("telemetry", []),
        transcripts=meta.get("transcripts", []),
    )
    return {"session_id": session_id, "saved": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.ws_host,
        port=settings.ws_port,
        reload=False,
        log_level="info",
    )
