"""Core data models for the voice assistant pipeline."""

from __future__ import annotations

import io
import time
import wave
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import numpy as np


class MessageType(str, Enum):
    """WebSocket message types for client-server protocol."""

    # Client -> Server
    AUDIO_CHUNK = "audio.chunk"
    INTERRUPT = "interrupt"
    PING = "ping"
    CONFIG = "config"
    REPLAY_START = "replay.start"

    # Server -> Client
    ASR_PARTIAL = "asr.partial"
    ASR_FINAL = "asr.final"
    LLM_TOKEN = "llm.token"
    LLM_SENTENCE = "llm.sentence"
    AUDIO_RESPONSE = "audio.response"
    TELEMETRY = "telemetry"
    ERROR = "error"
    PONG = "pong"
    INTERRUPT_ACK = "interrupt.ack"
    SESSION_READY = "session.ready"
    REPLAY_COMPLETE = "replay.complete"


class ConnectionState(str, Enum):
    """Represents the current state of a streaming session."""

    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING_ASR = "processing_asr"
    STREAMING_LLM = "streaming_llm"
    STREAMING_TTS = "streaming_tts"
    PLAYING_AUDIO = "playing_audio"
    INTERRUPTED = "interrupted"


@dataclass
class SocketMessage:
    """Structured WebSocket message."""

    type: MessageType
    payload: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_json(self) -> dict:
        return {
            "type": self.type.value,
            "payload": self.payload,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_json(cls, data: dict) -> SocketMessage:
        return cls(
            type=MessageType(data["type"]),
            payload=data.get("payload", {}),
            timestamp=data.get("timestamp", time.time()),
        )


@dataclass
class InteractionMetrics:
    """Precise latency metrics for a single interaction turn."""

    t_vad_end: float = 0.0
    t_asr_start: float = 0.0
    t_asr_end: float = 0.0
    t_llm_ttft: float = 0.0
    t_llm_end: float = 0.0
    t_tts_ttfb: float = 0.0
    t_tts_end: float = 0.0
    t_first_audio_sent: float = 0.0

    @property
    def asr_latency_ms(self) -> float:
        if self.t_asr_end and self.t_asr_start:
            return (self.t_asr_end - self.t_asr_start) * 1000
        return 0.0

    @property
    def llm_ttft_ms(self) -> float:
        if self.t_llm_ttft and self.t_asr_end:
            return (self.t_llm_ttft - self.t_asr_end) * 1000
        return 0.0

    @property
    def llm_total_duration_ms(self) -> float:
        if self.t_llm_end and self.t_llm_ttft:
            return (self.t_llm_end - self.t_llm_ttft) * 1000
        return 0.0

    @property
    def tts_ttfb_ms(self) -> float:
        if self.t_tts_ttfb and self.t_llm_ttft:
            return (self.t_tts_ttfb - self.t_llm_ttft) * 1000
        return 0.0

    @property
    def total_e2e_latency_ms(self) -> float:
        if self.t_first_audio_sent and self.t_vad_end:
            return (self.t_first_audio_sent - self.t_vad_end) * 1000
        return 0.0

    @property
    def network_overhead_ms(self) -> float:
        components = (
            self.asr_latency_ms
            + self.llm_ttft_ms
            + self.llm_total_duration_ms * 0.1
            + self.tts_ttfb_ms
        )
        e2e = self.total_e2e_latency_ms
        return max(0.0, e2e - components)

    def to_dict(self) -> dict:
        return {
            "asr_latency_ms": round(self.asr_latency_ms, 1),
            "llm_ttft_ms": round(self.llm_ttft_ms, 1),
            "llm_total_duration_ms": round(self.llm_total_duration_ms, 1),
            "tts_ttfb_ms": round(self.tts_ttfb_ms, 1),
            "total_e2e_latency_ms": round(self.total_e2e_latency_ms, 1),
            "network_overhead_ms": round(self.network_overhead_ms, 1),
        }


@dataclass
class TelemetryPayload:
    """Complete telemetry packet sent to client per interaction."""

    metrics: InteractionMetrics
    turn_id: str = ""
    transcript: str = ""
    response: str = ""
    timestamp: float = field(default_factory=time.perf_counter)

    def to_dict(self) -> dict:
        return {
            "metrics": self.metrics.to_dict(),
            "turn_id": self.turn_id,
            "transcript": self.transcript,
            "response": self.response,
            "timestamp": self.timestamp,
        }


@dataclass
class SessionAudioBuffer:
    """Accumulated audio buffer for a session."""

    chunks: list[bytes] = field(default_factory=list)
    sample_rate: int = 16000
    channels: int = 1
    sample_width: int = 2  # 16-bit

    def add_chunk(self, data: bytes) -> None:
        self.chunks.append(data)

    @property
    def raw_audio(self) -> bytes:
        return b"".join(self.chunks)

    @property
    def numpy_audio(self) -> np.ndarray:
        return np.frombuffer(self.raw_audio, dtype=np.int16)

    @property
    def duration_s(self) -> float:
        num_samples = len(self.raw_audio) // self.sample_width
        return num_samples / self.sample_rate if self.sample_rate else 0.0

    def clear(self) -> None:
        self.chunks.clear()

    def to_wav_bytes(self) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sample_width)
            wf.setframerate(self.sample_rate)
            wf.writeframes(self.raw_audio)
        return buf.getvalue()
