"""Replay engine for deterministic session debugging."""

from __future__ import annotations

import glob
import json
import logging
import os
import time
from typing import Optional

import aiofiles

logger = logging.getLogger(__name__)

REPLAY_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "replay_sessions"
)


class ReplayEngine:
    """Save, load, and replay recorded sessions for deterministic debugging."""

    def __init__(self) -> None:
        os.makedirs(REPLAY_DIR, exist_ok=True)

    def _wav_path(self, session_id: str) -> str:
        return os.path.join(REPLAY_DIR, f"{session_id}.wav")

    def _meta_path(self, session_id: str) -> str:
        return os.path.join(REPLAY_DIR, f"{session_id}.json")

    async def save_session(
        self,
        session_id: str,
        audio_bytes: bytes,
        telemetry_log: list,
        transcripts: list,
    ) -> str:
        """Persist audio + metadata to disk."""
        wav_path = self._wav_path(session_id)
        meta_path = self._meta_path(session_id)

        async with aiofiles.open(wav_path, "wb") as f:
            await f.write(audio_bytes)

        meta = {
            "session_id": session_id,
            "transcripts": transcripts,
            "telemetry": [
                t
                if isinstance(t, dict)
                else (
                    t.to_dict()
                    if hasattr(t, "to_dict")
                    else str(t)
                )
                for t in telemetry_log
            ],
            "created_at": time.time(),
        }
        async with aiofiles.open(meta_path, "w") as f:
            await f.write(json.dumps(meta, indent=2, default=str))

        logger.info("Saved session %s", session_id)
        return wav_path

    async def load_meta(self, session_id: str) -> Optional[dict]:
        meta_path = self._meta_path(session_id)
        if not os.path.exists(meta_path):
            return None
        async with aiofiles.open(meta_path, "r") as f:
            content = await f.read()
        return json.loads(content)

    async def load_audio(self, session_id: str) -> Optional[bytes]:
        wav_path = self._wav_path(session_id)
        if not os.path.exists(wav_path):
            return None
        async with aiofiles.open(wav_path, "rb") as f:
            return await f.read()

    async def list_sessions(self) -> list:
        sessions: list = []
        if not os.path.exists(REPLAY_DIR):
            return sessions
        for fn in os.listdir(REPLAY_DIR):
            if fn.endswith(".json"):
                session_id = fn[:-5]
                meta = await self.load_meta(session_id)
                if meta:
                    sessions.append(
                        {
                            "session_id": session_id,
                            "created_at": meta.get("created_at", 0),
                            "transcript_count": len(
                                meta.get("transcripts", [])
                            ),
                            "has_audio": os.path.exists(
                                self._wav_path(session_id)
                            ),
                        }
                    )
        return sorted(
            sessions, key=lambda s: s["created_at"], reverse=True
        )

    async def delete_session(self, session_id: str) -> bool:
        pattern = os.path.join(REPLAY_DIR, f"{session_id}.*")
        files = glob.glob(pattern)
        for f_path in files:
            os.remove(f_path)
        return len(files) > 0
