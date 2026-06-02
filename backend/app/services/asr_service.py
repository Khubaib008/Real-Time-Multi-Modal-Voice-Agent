"""ASR service for speech-to-text using Deepgram (primary) and Groq/Whisper (fallback)."""

from __future__ import annotations

import io
import logging
import time
import wave
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class ASRService:
    """Speech-to-text via Deepgram Nova-2 (primary) or Groq Whisper (fallback)."""

    def __init__(self) -> None:
        self.deepgram_key: str = settings.deepgram_api_key
        self.groq_key: str = settings.groq_api_key
        self.client = httpx.AsyncClient(timeout=settings.asr_timeout)
        self.use_deepgram: bool = bool(self.deepgram_key)
        self.use_groq: bool = bool(self.groq_key)

    async def _pcm_to_wav(self, audio_bytes: bytes) -> bytes:
        """Wrap raw 16-bit mono PCM @ 16 kHz into a WAV container."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(audio_bytes)
        return buf.getvalue()

    async def _transcribe_deepgram(self, wav_bytes: bytes) -> str:
        url = (
            "https://api.deepgram.com/v1/listen"
            "?model=nova-2&language=en&punctuate=true&utterances=true"
        )
        headers = {
            "Authorization": f"Token {self.deepgram_key}",
            "Content-Type": "audio/wav",
        }
        try:
            response = await self.client.post(url, content=wav_bytes, headers=headers)
            response.raise_for_status()
            data = response.json()
            transcript = (
                data.get("results", {})
                .get("channels", [{}])[0]
                .get("alternatives", [{}])[0]
                .get("transcript", "")
            )
            return transcript
        except httpx.HTTPStatusError as exc:
            body = exc.response.text if exc.response else "no response"
            logger.warning(f"Deepgram HTTP {exc.response.status_code if exc.response else '?'}: {body[:500]}")
            raise
        except httpx.TimeoutException:
            logger.warning("Deepgram ASR timed out")
            raise
        except Exception as exc:
            logger.warning(f"Deepgram ASR error: {exc}")
            raise

    async def _transcribe_groq(self, wav_bytes: bytes) -> str:
        url = "https://api.groq.com/openai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self.groq_key}"}
        # httpx multipart: files for file upload, data for form fields
        files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
        data = {"model": "whisper-large-v3"}
        try:
            response = await self.client.post(
                url, headers=headers, files=files, data=data, timeout=10.0
            )
            response.raise_for_status()
            result = response.json()
            return result.get("text", "")
        except httpx.HTTPStatusError as exc:
            body = exc.response.text if exc.response else "no response"
            logger.warning(f"Groq ASR HTTP {exc.response.status_code if exc.response else '?'}: {body[:500]}")
            raise
        except httpx.TimeoutException:
            logger.warning("Groq ASR timed out after 10s")
            raise
        except Exception as exc:
            logger.warning(f"Groq ASR error: {exc}")
            raise

    async def transcribe(self, audio_bytes: bytes) -> str:
        """Transcribe raw PCM audio to text. Returns empty string on failure."""
        audio_duration_ms = len(audio_bytes) / 32.0  # 16kHz, 16-bit = 2 bytes/sample, /1000 for ms
        logger.info(f"Transcribing {len(audio_bytes)} bytes (~{audio_duration_ms:.0f}ms), deepgram={self.use_deepgram}, groq={self.use_groq}")

        if not audio_bytes or len(audio_bytes) < 3200:
            logger.warning("Audio too short (< 100ms), skipping")
            return ""

        try:
            wav_bytes = await self._pcm_to_wav(audio_bytes)
            logger.info(f"WAV size: {len(wav_bytes)} bytes")
        except Exception as exc:
            logger.error(f"WAV wrapping failed: {exc}")
            return ""

        if self.use_deepgram:
            logger.info("Attempting Deepgram transcription...")
            try:
                t0 = time.time()
                result = await self._transcribe_deepgram(wav_bytes)
                logger.info(f"Deepgram done in {time.time()-t0:.1f}s: '{result[:80]}...' " if len(result) > 80 else f"Deepgram result: '{result}'")
                if result.strip():
                    return result
            except Exception as exc:
                logger.warning(f"Deepgram ASR failed after {time.time()-t0:.1f}s: {exc}")

        if self.use_groq:
            logger.info("Attempting Groq Whisper transcription...")
            try:
                t0 = time.time()
                result = await self._transcribe_groq(wav_bytes)
                logger.info(f"Groq done in {time.time()-t0:.1f}s: '{result[:80]}...'" if len(result) > 80 else f"Groq result: '{result}'")
                if result.strip():
                    return result
            except Exception as exc:
                logger.warning(f"Groq ASR failed after {time.time()-t0:.1f}s: {exc}")

        logger.error("No ASR provider available or all providers failed")
        return ""

    async def close(self) -> None:
        await self.client.aclose()
