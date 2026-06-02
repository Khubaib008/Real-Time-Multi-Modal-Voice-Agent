"""WebSocket endpoint for the voice assistant pipeline."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketDisconnect as StarletteDisconnect

from app.models.schemas import MessageType
from app.processors.audio_processor import AudioProcessor
from app.processors.connection_manager import ConnectionManager
from app.processors.orchestrator import Orchestrator
from app.processors.telemetry import TelemetryCollector
from app.services.asr_service import ASRService
from app.services.llm_service import LLMService
from app.services.tts_service import TTSService
from app.config import settings

logger = logging.getLogger(__name__)

# Module-level singleton services (shared across connections)
asr_service = ASRService()
llm_service = LLMService()
tts_service = TTSService()
audio_processor = AudioProcessor(
    silence_threshold=settings.vad_silence_threshold,
    min_silence_duration_ms=settings.vad_min_silence_ms,
)
telemetry_collector = TelemetryCollector()
connection_manager = ConnectionManager()


async def websocket_endpoint(websocket: WebSocket) -> None:
    """Entry point for a new WebSocket streaming session."""
    await websocket.accept()
    session_id = connection_manager.generate_session_id()
    await connection_manager.connect(websocket, session_id)

    orchestrator = Orchestrator(
        websocket=websocket,
        asr=asr_service,
        llm=llm_service,
        tts=tts_service,
        audio_proc=audio_processor,
        telemetry=telemetry_collector,
        connection_mgr=connection_manager,
        session_id=session_id,
    )

    await orchestrator._send_message(
        MessageType.SESSION_READY, {"session_id": session_id}
    )

    try:
        while True:
            # receive() returns a dict with "bytes" and/or "text" keys.
            # This is the correct way to handle mixed binary + text messages.
            try:
                message = await websocket.receive()
            except WebSocketDisconnect:
                print(f"[WS] Client disconnected: {session_id}")
                break
            if message.get("type") == "websocket.disconnect":
                print(f"[WS] Disconnect message from {session_id}")
                break

            if "bytes" in message:
                raw = message["bytes"]
                print(f"[WS] <<< binary {len(raw)} bytes from {session_id}")
                await orchestrator.handle_audio_chunk(raw)
            elif "text" in message:
                text = message["text"]
                print(f"[WS] <<< text: {text[:100]!r}")
                try:
                    data = json.loads(text)
                    msg_type = data.get("type", "")
                    if msg_type == "end_of_speech":
                        print(f"[WS] <<< end_of_speech from {session_id}")
                        # User released mic — trigger pipeline immediately
                        print(f"  [CHUNK] >>> USER RELEASED MIC, triggering pipeline...")
                        if orchestrator._processing_task and not orchestrator._processing_task.done():
                            print(f"  [CHUNK] Previous turn still processing — skipping")
                        else:
                            orchestrator._processing_task = asyncio.create_task(
                                orchestrator._process_turn()
                            )
                    elif msg_type == "interrupt":
                        await orchestrator.handle_interrupt()
                    elif msg_type == "config":
                        await orchestrator.handle_config(data.get("payload", {}))
                    elif msg_type == "ping":
                        await orchestrator._send_message(
                            MessageType.PONG,
                            {"ts": data.get("payload", {}).get("ts", 0)},
                        )
                    else:
                        print(f"[WS] Unknown message type: {msg_type}")
                except json.JSONDecodeError:
                    print(f"[WS] Invalid JSON: {text[:100]}")
    except Exception as exc:
        print(f"[WS] Fatal error: {exc}")
        import traceback
        traceback.print_exc()
    finally:
        await orchestrator.cleanup()
        await connection_manager.disconnect(session_id)
        print(f"[WS] Session {session_id} cleaned up")
