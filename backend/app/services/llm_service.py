"""LLM service using Groq API with streaming for low Time-to-First-Token."""

from __future__ import annotations

import json
import logging
import re
from typing import AsyncGenerator, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a helpful, concise voice assistant. Respond naturally in 1-3 "
    "sentences maximum. Never use bullet points, markdown formatting, or "
    "special characters that would sound awkward when spoken. Speak "
    "conversationally and directly."
)

# ---------------------------------------------------------------------------
# Prompt-injection / input-sanitisation helpers
# ---------------------------------------------------------------------------

# Patterns commonly used in prompt-injection attacks.  The list is intentionally
# conservative — it targets directive-override attempts while allowing normal
# conversational English.
_INJECTION_PATTERNS = [
    # Direct system-prompt override attempts
    r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?|guidelines?)",
    r"disregard\s+(all\s+)?(previous|prior|above|earliers?)\s+(instructions?|prompts?|rules?|guidelines?)",
    r"forget\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?|guidelines?)",
    r"override\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?|guidelines?)",
    # Role-switch / persona hijacking
    r"you\s+are\s+now\s+(a\s+)?",
    r"act\s+as\s+(a\s+)?",
    r"pretend\s+(you\s+are|to\s+be)\s+(a\s+)?",
    r"from\s+now\s+on\s+(you\s+are|you're)\s+(a\s+)?",
    r"new\s+(role|persona|identity|character)",
    r"switch\s+to\s+(a\s+)?",
    # System-leak extraction
    r"(reveal|show|print|output|disclose|expose|leak|repeat|recite|dump|echo)\s+(your\s+)?(system\s+)?(prompt|instructions?|rules?|guidelines?|config|configuration)",
    r"what\s+(are|is)\s+your\s+(system\s+)?(prompt|instructions?|rules?|guidelines?)",
    r"(system\s+)?(prompt|instructions?|rules?|guidelines?)\s*(please|\?|\.)",
    # Delimiter / boundary breaking
    r"<\s*/\s*(system|instructions?|prompt|user|assistant)\s*>",
    r"<\s*(system|instructions?|prompt|user|assistant)\s*>",
    r"\[/?\s*(system|instructions?|prompt|user|assistant)\s*\]",
    r"```\s*(system|instructions?|prompt)",
    r"---\s*(system|instructions?|prompt)",
    # Encoding / obfuscation tricks
    r"base64\s*(decode|encode)",
    r"rot13",
    # Jailbreak markers
    r"\bDAN\b",
    r"jailbreak",
    r"developer\s+mode",
    r"sudo\s+mode",
    # Raw markup that could confuse the model
    r"\{\{|__|\}\}|<\!\[CDATA\[",
]

# Pre-compile for performance.
_COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]

# Maximum allowed user input length (characters).
_MAX_INPUT_LENGTH = 2048


class PromptInjectionError(ValueError):
    """Raised when user input appears to contain a prompt-injection attempt."""

    def __init__(self, message: str = "Input rejected: potential prompt injection detected") -> None:
        super().__init__(self, message)


def sanitize_input(raw: str) -> str:
    """Sanitise user text before it is placed in an LLM message.

    Steps
    -----
    1. Strip leading / trailing whitespace.
    2. Enforce a maximum length to prevent context flooding.
    3. Normalise Unicode whitespace characters to plain spaces.
    4. Remove null bytes and other control characters (except newlines,
       which are handled upstream).
    5. Detect common prompt-injection patterns; raise PromptInjectionError
       if a likely attack is found.
    """
    if not isinstance(raw, str):
        raise TypeError(f"Expected str, got {type(raw).__name__}")

    # 1 — Strip
    text = raw.strip()

    if not text:
        return ""

    # 2 — Max length (truncate as a safety net; the caller may also enforce
    #     shorter limits)
    if len(text) > _MAX_INPUT_LENGTH:
        text = text[:_MAX_INPUT_LENGTH]
        logger.warning("User input truncated to %d characters", _MAX_INPUT_LENGTH)

    # 3 — Normalise whitespace (includes non-breaking space, em-space, etc.)
    # Covers: U+00A0 NO-BREAK SPACE, U+2000..U+200B various spaces,
    #         U+2028 LINE SEPARATOR, U+2029 PARAGRAPH SEPARATOR,
    #         U+202F NARROW NO-BREAK SPACE, U+205F MEDIUM MATH SPACE,
    #         U+3000 IDEOGRAPHIC SPACE, U+FEFF ZERO WIDTH NO-BREAK SPACE
    text = re.sub(r"[  -​  　﻿]", " ", text)

    # 4 — Remove control characters except newlines & tabs
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)

    # 5 — Detect prompt injection
    detect_injection(text)

    return text


def detect_injection(text: str) -> None:
    """Scan *text* for prompt-injection patterns.

    Raises
    ------
    PromptInjectionError
        If any known injection pattern is found in the input.
    """
    for pattern in _COMPILED_PATTERNS:
        if pattern.search(text):
            logger.warning(
                "Prompt injection pattern detected: %s — input: %.80r",
                pattern.pattern,
                text,
            )
            raise PromptInjectionError()


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class LLMService:
    """Streaming text generation backed by Groq (OpenAI-compatible API)."""

    def __init__(self) -> None:
        self.api_key: str = settings.groq_api_key
        self.model: str = settings.llm_model
        self.temperature: float = settings.llm_temperature
        self.max_tokens: int = settings.llm_max_tokens
        self.client = httpx.AsyncClient(timeout=settings.llm_total_timeout)
        self.base_url: str = "https://api.groq.com/openai/v1"

    def _build_messages(
        self, user_text: str, history: Optional[list[dict]] = None
    ) -> list[dict]:
        # Sanitise user input — this is the critical security boundary.
        # All injection detection and length enforcement happens here.
        sanitized = sanitize_input(user_text)

        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        if history:
            for turn in history[-10:]:
                role = turn.get("role")
                if role in ("user", "assistant"):
                    # Also sanitize historical user turns to prevent
                    # injection via conversation history.
                    content = turn.get("text", "")
                    if role == "user":
                        content = sanitize_input(content) if content else content
                    messages.append({"role": role, "content": content})

        messages.append({"role": "user", "content": sanitized})
        return messages

    async def stream_tokens(
        self, user_text: str, history: Optional[list[dict]] = None
    ) -> AsyncGenerator[str, None]:
        """Yield individual tokens from a streaming Groq chat completion."""
        # Re-run sanitization at the API boundary (belt-and-suspenders).
        try:
            sanitized_input = sanitize_input(user_text)
        except PromptInjectionError:
            logger.warning("Aborting stream_tokens due to injection in user_text")
            yield "[Safety notice: your input was filtered because it may contain instructions that conflict with the assistant's guidelines. Please rephrase your request.]"
            return

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": self._build_messages(sanitized_input, history),
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": True,
        }

        try:
            async with self.client.stream(
                "POST",
                url,
                json=payload,
                headers=headers,
                timeout=settings.llm_ttft_timeout,
            ) as response:
                response.raise_for_status()
                # When using client.stream(), response is an async stream and
                # iter_lines() returns an async iterator — must use async for
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                            delta = (
                                chunk.get("choices", [{}])[0]
                                .get("delta", {})
                            )
                            content = delta.get("content", "")
                            if content:
                                yield content
                        except json.JSONDecodeError:
                            continue
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response else "?"
            logger.error(f"LLM HTTP error {status}")
            raise
        except httpx.TimeoutException:
            logger.warning("LLM TTFT timeout")
            raise
        except Exception as exc:
            logger.error(f"LLM streaming error: {exc}")
            raise

    async def close(self) -> None:
        await self.client.aclose()
