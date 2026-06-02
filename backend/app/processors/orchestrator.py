"""Orchestrator: the central brain of the voice assistant pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Optional

from starlette.websockets import WebSocket

from app.config import settings
from app.models.schemas import (
    ConnectionState,
    InteractionMetrics,
    MessageType,
    SessionAudioBuffer,
    SocketMessage,
)
from app.processors.audio_processor import AudioProcessor
from app.processors.connection_manager import ConnectionManager
from app.processors.telemetry import TelemetryCollector
from app.services.asr_service import ASRService
from app.services.llm_service import LLMService
from app.services.sentence_buffer import SentenceBuffer
from app.services.tts_service import TTSService

logger = logging.getLogger(__name__)


class Orchestrator:
    """Coordinates the full streaming pipeline: VAD → ASR → LLM → TTS."""

    def __init__(
        self,
        websocket: WebSocket,
        asr: ASRService,
        llm: LLMService,
        tts: TTSService,
        audio_proc: AudioProcessor,
        telemetry: TelemetryCollector,
        connection_mgr: ConnectionManager,
        session_id: str,
    ) -> None:
        self.ws = websocket
        self.asr = asr
        self.llm = llm
        self.tts = tts
        self.audio_proc = audio_proc
        self.telemetry = telemetry
        self.connection_mgr = connection_mgr
        self.session_id = session_id

        self.state: ConnectionState = ConnectionState.IDLE
        self.audio_buffer = SessionAudioBuffer()
        self.sentence_buffer = SentenceBuffer()
        self.interrupt_event = asyncio.Event()
        self._processing_task: Optional[asyncio.Task] = None
        self._conversation_history: list[dict] = []
        self._current_tts_tasks: list[asyncio.Task] = []
        self._first_audio_recorded = False
        self._turn_cooldown_until: float = 0.0  # monotonic timestamp

    # ------------------------------------------------------------------
    # Sending helpers
    # ------------------------------------------------------------------

    async def _send_message(self, msg_type: MessageType, payload: dict) -> None:
        msg = SocketMessage(type=msg_type, payload=payload)
        try:
            await self.ws.send_json(msg.to_json())
        except Exception as exc:
            logger.debug("Failed to send message: %s", exc)

    async def _send_audio(self, audio_data: bytes) -> None:
        try:
            # Frame format: 1-byte type prefix (0x01 = audio) + MP3 data
            await self.ws.send_bytes(b"\x01" + audio_data)
            if not self._first_audio_recorded:
                self.telemetry.record_first_audio_sent()
                self._first_audio_recorded = True
        except Exception as exc:
            logger.debug("Failed to send audio: %s", exc)

    # ------------------------------------------------------------------
    # Audio ingestion & VAD
    # ------------------------------------------------------------------

    async def handle_audio_chunk(self, data: bytes) -> None:
        """Ingest a raw PCM chunk from the client."""
        self.audio_buffer.add_chunk(data)
        rms = self.audio_proc.compute_rms(data)
        chunk_dur = (len(data) / 2) / 16000 * 1000

        if self.state in (
            ConnectionState.PROCESSING_ASR,
            ConnectionState.STREAMING_LLM,
            ConnectionState.STREAMING_TTS,
        ):
            print(f"  [CHUNK] state={self.state}, skipping (already processing)")
            return  # already processing this turn

        if self.state == ConnectionState.IDLE:
            self.state = ConnectionState.LISTENING
            print(f"  [CHUNK] IDLE → LISTENING")

        # Cooldown: after a turn finishes, wait 1s before allowing VAD to
        # re-trigger.  This prevents the silence that follows a response
        # from immediately starting a new turn.
        if time.monotonic() < self._turn_cooldown_until:
            print(f"  [CHUNK] cooldown active, skipping")
            return

        # Compute chunk duration (16-bit mono @ 16 kHz ⇒ 2 bytes/sample)
        silence_detected = self.audio_proc.update_vad_state(data, chunk_dur)
        n_chunks = len(self.audio_buffer.chunks)

        print(f"  [CHUNK] rms={rms:.0f} speech={rms>self.audio_proc.silence_threshold} "
              f"silence_acc={self.audio_proc._silence_accumulated_ms:.0f}ms "
              f"silence_detected={silence_detected} buffer_chunks={n_chunks}")

        if silence_detected and n_chunks > 5:
            if self._processing_task and not self._processing_task.done():
                print(f"  [CHUNK] Previous turn still processing — skipping")
                return
            print(f"  [CHUNK] >>> VAD TRIGGERED! Starting pipeline...")
            self._processing_task = asyncio.create_task(self._process_turn())

    # ------------------------------------------------------------------
    # Turn processing pipeline
    # ------------------------------------------------------------------

    async def _process_turn(self) -> None:
        """Run one full VAD → ASR → LLM → TTS turn."""
        if self.state in (
            ConnectionState.PROCESSING_ASR,
            ConnectionState.STREAMING_LLM,
            ConnectionState.STREAMING_TTS,
        ):
            return

        turn_id = str(uuid.uuid4())[:8]
        self._first_audio_recorded = False
        metrics = self.telemetry.start_turn()
        audio_data = self.audio_buffer.raw_audio
        transcript = ""
        print(f"\n{'='*50}")
        print(f"[TURN {turn_id}] START — {len(audio_data)} bytes audio (~{len(audio_data)/32:.0f}ms)")

        try:
            # === ASR ==============================================
            self.state = ConnectionState.PROCESSING_ASR
            self.audio_proc.reset_vad()
            self.telemetry.record_asr_start()
            print(f"[TURN {turn_id}] ASR started...")
            t0 = time.time()

            try:
                transcript = await asyncio.wait_for(
                    self.asr.transcribe(audio_data),
                    timeout=settings.asr_timeout,
                )
                print(f"[TURN {turn_id}] ASR done in {time.time()-t0:.1f}s: {transcript!r}")
            except asyncio.TimeoutError:
                print(f"[TURN {turn_id}] ASR TIMEOUT after {settings.asr_timeout}s")
                await self._send_message(
                    MessageType.ERROR,
                    {"message": "ASR timeout", "turn_id": turn_id},
                )
                self.audio_buffer.clear()
                self.state = ConnectionState.LISTENING
                return
            except Exception as exc:
                print(f"[TURN {turn_id}] ASR error: {exc}")
                self.audio_buffer.clear()
                self.state = ConnectionState.LISTENING
                return

            self.telemetry.record_asr_end(transcript)
            await self._send_message(
                MessageType.ASR_FINAL,
                {"text": transcript, "turn_id": turn_id},
            )
            print(f"[TURN {turn_id}] ASR_FINAL sent to client")

            if not transcript.strip():
                print(f"[TURN {turn_id}] Empty transcript, skipping LLM")
                self.audio_buffer.clear()
                self.state = ConnectionState.LISTENING
                return

            # === LLM streaming ====================================
            self.state = ConnectionState.STREAMING_LLM
            self.sentence_buffer.reset()
            self.interrupt_event.clear()
            full_response = ""
            llm_first = True
            print(f"[TURN {turn_id}] LLM started (model={self.llm.model})...")

            t_llm = time.time()
            try:
                async for token in self.llm.stream_tokens(
                    transcript, self._conversation_history
                ):
                    if self.interrupt_event.is_set():
                        break
                    if llm_first:
                        self.telemetry.record_llm_ttft()
                        ttft_ms = (time.time() - t_llm) * 1000
                        print(f"[TURN {turn_id}] LLM TTFT: {ttft_ms:.0f}ms")
                        llm_first = False

                    await self._send_message(
                        MessageType.LLM_TOKEN,
                        {"token": token, "turn_id": turn_id},
                    )
                    full_response += token

                    sentence = self.sentence_buffer.add_token(token)
                    if sentence and sentence.strip():
                        await self._send_message(
                            MessageType.LLM_SENTENCE,
                            {
                                "sentence": sentence.strip(),
                                "turn_id": turn_id,
                            },
                        )
                        tts_task = asyncio.create_task(
                            self._synthesize_and_send(
                                sentence.strip(), metrics, turn_id
                            )
                        )
                        self._current_tts_tasks.append(tts_task)

                if not self.interrupt_event.is_set():
                    remaining = self.sentence_buffer.flush()
                    if remaining.strip():
                        tts_task = asyncio.create_task(
                            self._synthesize_and_send(
                                remaining.strip(), metrics, turn_id
                            )
                        )
                        self._current_tts_tasks.append(tts_task)

                    if self._current_tts_tasks:
                        print(f"[TURN {turn_id}] TTS: {len(self._current_tts_tasks)} sentence(s)...")
                        await asyncio.gather(
                            *self._current_tts_tasks, return_exceptions=True
                        )
                        self._current_tts_tasks.clear()

                    self.telemetry.record_llm_end()
                    print(f"[TURN {turn_id}] LLM complete: {full_response!r}")

                if full_response.strip():
                    self._conversation_history.append(
                        {"role": "user", "text": transcript}
                    )
                    self._conversation_history.append(
                        {"role": "assistant", "text": full_response.strip()}
                    )

            except asyncio.TimeoutError:
                print(f"[TURN {turn_id}] LLM TIMEOUT")
                await self._send_message(
                    MessageType.ERROR,
                    {"message": "LLM timeout", "turn_id": turn_id},
                )
                fallback_task = asyncio.create_task(
                    self._synthesize_and_send(
                        "I'm experiencing a delay, one moment.",
                        metrics,
                        turn_id,
                    )
                )
                await fallback_task

            # === Telemetry ========================================
            payload = self.telemetry.finalize(turn_id, transcript, full_response)
            await self._send_message(
                MessageType.TELEMETRY, payload.to_dict()
            )
            print(f"[TURN {turn_id}] TELEMETRY sent, E2E={payload.metrics.total_e2e_latency_ms:.0f}ms")

        except Exception as exc:
            print(f"[TURN {turn_id}] Pipeline error: {exc}")
            await self._send_message(
                MessageType.ERROR,
                {"message": str(exc), "turn_id": turn_id},
            )
        finally:
            self.audio_buffer.clear()
            self.sentence_buffer.reset()
            self.audio_proc.reset_vad()
            self._turn_cooldown_until = time.monotonic() + 1.0  # 1 s cooldown
            self.state = ConnectionState.LISTENING

    async def _synthesize_and_send(
        self, text: str, metrics: InteractionMetrics, turn_id: str
    ) -> None:
        """Synthesize a sentence and stream audio chunks to the client."""
        first_chunk = True
        try:
            async for audio_chunk in self.tts.stream_synthesize(text):
                if self.interrupt_event.is_set():
                    break
                if first_chunk:
                    if not self._first_audio_recorded:
                        self.telemetry.record_tts_ttfb()
                    first_chunk = False
                await self._send_audio(audio_chunk)
        except Exception as exc:
            logger.error("TTS error for '%s…': %s", text[:50], exc)

    # ------------------------------------------------------------------
    # Interrupt (barge-in) handling
    # ------------------------------------------------------------------

    async def handle_interrupt(self) -> None:
        """Handle a user barge-in: cancel LLM + TTS and reset state."""
        logger.info("Interrupt received")
        self.interrupt_event.set()
        self.state = ConnectionState.INTERRUPTED
        self.audio_buffer.clear()
        self.sentence_buffer.reset()

        for task in self._current_tts_tasks:
            if not task.done():
                task.cancel()
        self._current_tts_tasks.clear()
        self.audio_proc.reset_vad()

        await self._send_message(
            MessageType.INTERRUPT_ACK, {"ts": time.time()}
        )
        self.state = ConnectionState.LISTENING
        self.interrupt_event.clear()

    # ------------------------------------------------------------------
    # Runtime config
    # ------------------------------------------------------------------

    async def handle_config(self, config: dict) -> None:
        if "voice" in config:
            self.tts.voice = config["voice"]
        if "rate" in config:
            self.tts.rate = config["rate"]
        logger.info(
            "Updated TTS config: voice=%s rate=%s",
            self.tts.voice,
            self.tts.rate,
        )

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    async def cleanup(self) -> None:
        self.interrupt_event.set()
        self.audio_buffer.clear()
        for task in self._current_tts_tasks:
            if not task.done():
                task.cancel()
        self._current_tts_tasks.clear()
