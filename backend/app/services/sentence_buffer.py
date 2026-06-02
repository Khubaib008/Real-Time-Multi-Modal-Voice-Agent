"""SentenceBuffer: groups streaming LLM tokens into complete sentences for natural TTS."""

from __future__ import annotations

import re
from typing import Optional

# Abbreviations that should NOT trigger a sentence split when they end with a period.
ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st",
    "vs", "etc", "approx", "dept", "est", "vol", "inc", "ltd", "corp",
    "fig", "eq", "ref", "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "oct", "nov", "dec",
}


class SentenceBuffer:
    """Accumulates streaming tokens and yields complete sentences on boundaries."""

    def __init__(self) -> None:
        self._buffer = ""

    def add_token(self, token: str) -> Optional[str]:
        """Add a token; returns a complete sentence if a boundary is detected."""
        self._buffer += token
        stripped = self._buffer.strip()
        if not stripped:
            return None

        # Check for newlines first — force-split on any newline
        newline_pos = stripped.find("\n")
        if newline_pos >= 0:
            sentence = stripped[:newline_pos].strip()
            self._buffer = stripped[newline_pos + 1:]
            return sentence if sentence else None

        # Walk through the buffer looking for sentence-ending punctuation
        last_boundary = -1
        i = 0
        while i < len(stripped):
            if stripped[i] in ".!?":
                # Determine the word that this punctuation ends
                word_start = stripped.rfind(" ", 0, i) + 1
                word = stripped[word_start : i + 1].rstrip(".!?").lower()

                # Skip abbreviations (e.g., "Dr.", "Mr.", "etc.")
                is_abbrev = word in ABBREVIATIONS

                # Skip single-letter initials (e.g., "J.")
                is_initial = len(word) == 1 and word.isalpha()

                # Skip decimal numbers (e.g., "3.14")
                is_number = False
                if 0 < i < len(stripped) - 1:
                    is_number = stripped[i - 1].isdigit() and (
                        i + 1 >= len(stripped) or stripped[i + 1].isdigit() or stripped[i + 1] == " "
                    )

                if is_abbrev or is_initial or is_number:
                    i += 1
                    continue

                # Check what follows: space, quote, end-of-string, or newline
                if i + 1 >= len(stripped):
                    last_boundary = i + 1
                    break  # end of entire buffer — this is a final sentence
                elif stripped[i + 1] in " \t\"')":
                    last_boundary = i + 1
                    i = i + 2  # continue scanning for more sentences
                    continue
            i += 1

        if last_boundary > 0:
            sentence = stripped[:last_boundary].strip()
            self._buffer = stripped[last_boundary:]
            return sentence if sentence else None

        return None

    def flush(self) -> str:
        """Return and clear any remaining text."""
        buf = self._buffer.strip()
        self._buffer = ""
        return buf

    def has_content(self) -> bool:
        return len(self._buffer.strip()) > 0

    def reset(self) -> None:
        self._buffer = ""
