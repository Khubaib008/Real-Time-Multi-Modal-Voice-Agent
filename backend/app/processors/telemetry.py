"""Telemetry collector for precise monotonic latency tracking."""

from __future__ import annotations

import time
import uuid
import logging
from typing import Optional

from app.models.schemas import InteractionMetrics, TelemetryPayload

logger = logging.getLogger(__name__)


class TelemetryCollector:
    """Tracks detailed latency metrics for every interaction turn."""

    def __init__(self) -> None:
        self._current_metrics: Optional[InteractionMetrics] = None
        self._history: list[TelemetryPayload] = []

    def start_turn(self) -> InteractionMetrics:
        """Begin tracking a new interaction turn.  t_vad_end is set now."""
        self._current_metrics = InteractionMetrics()
        self._current_metrics.t_vad_end = time.perf_counter()
        return self._current_metrics

    def record_asr_start(self) -> None:
        if self._current_metrics:
            self._current_metrics.t_asr_start = time.perf_counter()

    def record_asr_end(self, transcript: str = "") -> str:
        if self._current_metrics:
            self._current_metrics.t_asr_end = time.perf_counter()
        return transcript

    def record_llm_ttft(self) -> None:
        """Record when the first LLM token arrives."""
        if self._current_metrics:
            self._current_metrics.t_llm_ttft = time.perf_counter()

    def record_llm_end(self) -> None:
        if self._current_metrics:
            self._current_metrics.t_llm_end = time.perf_counter()

    def record_tts_ttfb(self) -> None:
        """Record when the first TTS audio chunk is generated."""
        if self._current_metrics:
            self._current_metrics.t_tts_ttfb = time.perf_counter()

    def record_first_audio_sent(self) -> None:
        """Record when the first audio chunk is sent to the client."""
        if self._current_metrics:
            self._current_metrics.t_first_audio_sent = time.perf_counter()

    def finalize(
        self, turn_id: str, transcript: str = "", response: str = ""
    ) -> TelemetryPayload:
        """Finalise the current turn and archive the metrics."""
        metrics = self._current_metrics or InteractionMetrics()
        payload = TelemetryPayload(
            metrics=metrics,
            turn_id=turn_id,
            transcript=transcript,
            response=response,
        )
        self._history.append(payload)
        self._current_metrics = None
        return payload

    def get_history(self) -> list[TelemetryPayload]:
        return list(self._history)

    def get_summary(self) -> dict:
        """Return aggregate statistics over all completed turns."""
        if not self._history:
            return {}
        all_metrics = [h.metrics for h in self._history]
        n = len(all_metrics)
        return {
            "total_turns": n,
            "avg_asr_ms": sum(m.asr_latency_ms for m in all_metrics) / n,
            "avg_llm_ttft_ms": sum(m.llm_ttft_ms for m in all_metrics) / n,
            "avg_tts_ttfb_ms": sum(m.tts_ttfb_ms for m in all_metrics) / n,
            "avg_e2e_ms": sum(m.total_e2e_latency_ms for m in all_metrics) / n,
        }
