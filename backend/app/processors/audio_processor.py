"""Audio processor for VAD, silence detection, and audio format utilities."""

from __future__ import annotations

import numpy as np

from app.models.schemas import SessionAudioBuffer


class AudioProcessor:
    """Handles voice activity detection and audio buffer management."""

    def __init__(
        self,
        silence_threshold: int = 500,
        min_silence_duration_ms: int = 800,
        sample_rate: int = 16000,
    ) -> None:
        self.silence_threshold = silence_threshold
        self.min_silence_duration_ms = min_silence_duration_ms
        self.sample_rate = sample_rate
        self._silence_accumulated_ms: float = 0.0

    def compute_rms(self, audio_bytes: bytes) -> float:
        """Compute RMS energy of raw 16-bit PCM audio bytes."""
        if not audio_bytes:
            return 0.0
        arr = np.frombuffer(audio_bytes, dtype=np.int16)
        if len(arr) == 0:
            return 0.0
        return float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))

    def is_speech(self, audio_bytes: bytes) -> bool:
        """Return True if the audio chunk contains speech above the threshold."""
        return self.compute_rms(audio_bytes) > self.silence_threshold

    def update_vad_state(
        self, audio_bytes: bytes, chunk_duration_ms: float
    ) -> bool:
        """
        Update VAD state with a new audio chunk.

        Returns True when accumulated silence exceeds the threshold,
        indicating the user has stopped speaking.
        """
        if self.is_speech(audio_bytes):
            self._silence_accumulated_ms = 0.0
            return False
        self._silence_accumulated_ms += chunk_duration_ms
        return self._silence_accumulated_ms >= self.min_silence_duration_ms

    def reset_vad(self) -> None:
        """Reset VAD state for a new listening session."""
        self._silence_accumulated_ms = 0.0

    def resample_audio(
        self, audio_bytes: bytes, src_rate: int, dst_rate: int = 16000
    ) -> bytes:
        """Resample raw PCM audio using linear interpolation."""
        if src_rate == dst_rate:
            return audio_bytes
        arr = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float64)
        ratio = dst_rate / src_rate
        new_length = int(len(arr) * ratio)
        indices = np.linspace(0, len(arr) - 1, new_length)
        resampled = np.interp(indices, np.arange(len(arr)), arr)
        return resampled.astype(np.int16).tobytes()

    def wav_bytes_from_buffer(self, audio_buffer: SessionAudioBuffer) -> bytes:
        """Convert a SessionAudioBuffer to WAV-formatted bytes."""
        return audio_buffer.to_wav_bytes()
