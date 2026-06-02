"""TTS service using edge-tts (free Microsoft Edge text-to-speech)."""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncGenerator

import edge_tts

from app.config import settings

logger = logging.getLogger(__name__)


class TTSService:
    """Text-to-speech synthesis via Microsoft Edge TTS (free)."""

    def __init__(self, voice: str | None = None, rate: str | None = None) -> None:
        self.voice: str = voice or settings.tts_voice
        self.rate: str = rate or settings.tts_rate

    async def synthesize(self, text: str) -> bytes:
        """Full synthesis returning all MP3 audio bytes."""
        if not text.strip():
            return b""
        communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
        audio_data = b""
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data += chunk["data"]
        return audio_data

    async def stream_synthesize(
        self, text: str
    ) -> AsyncGenerator[bytes, None]:
        """Yield MP3 audio chunks as they arrive from the TTS engine."""
        if not text.strip():
            return
        communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                yield chunk["data"]
