"""Application configuration from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent.parent.parent / ".env"),
        env_file_encoding="utf-8",
    )

    # Groq
    groq_api_key: str = ""

    # Deepgram
    deepgram_api_key: str = ""

    # LLM settings
    llm_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.7
    llm_max_tokens: int = 512

    # TTS settings
    tts_voice: str = "en-US-AriaNeural"
    tts_rate: str = "+0%"

    # Server
    ws_host: str = "0.0.0.0"
    ws_port: int = 8000

    # Telemetry
    enable_telemetry: bool = True

    # Timeouts (seconds)
    asr_timeout: float = 15.0
    llm_ttft_timeout: float = 2.0
    llm_total_timeout: float = 30.0

    # VAD
    vad_silence_threshold: int = 500
    vad_min_silence_ms: int = 400
    vad_chunk_ms: int = 100


settings = Settings()
